"""Tests für app/orders/invoice_service.py (US09 Task 3): Rechnung erstellen, speichern, abrufen.

Datenbank im Arbeitsspeicher (Fixture ``db`` aus conftest.py). Dateien landen in einem
temporären Ordner statt in uploads/ (Fixture ``upload_dir``), nie im Neon-Bildspeicher.
"""

from datetime import date, datetime
from pathlib import Path

import pytest

from app import config, storage
from app.accounts.models import Address, User
from app.catalog.models import Product
from app.orders import cart_service, invoice_service, order_service
from app.orders.invoice_pdf import DEMO_NOTICE

TUESDAY = date(2026, 12, 1)


def pdf_text(value: str) -> bytes:
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def address(**changes) -> dict:
    data = {"salutation": "frau", "first_name": "Anna", "last_name": "Muster", "street": "Musterstraße", "house_number": "12a",
            "postal_code": "90402", "city": "Nürnberg"}
    data.update(changes)
    return data


def order_data(**changes) -> dict:
    data = {"shipping": address(), "billing_same_as_shipping": True, "billing": None, "payment_method": "paypal"}
    data.update(changes)
    return data


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Rechnungen in einen Wegwerf-Ordner schreiben, nicht nach uploads/."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def user(db):
    account = User(email="anna@example.de", password_hash="x", is_verified=True, first_name="Anna", last_name="Muster")
    account.addresses.append(Address(type="shipping", street="Musterstraße 12a", postal_code="90402", city="Nürnberg"))
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def other_user(db):
    account = User(email="ben@example.de", password_hash="x", is_verified=True)
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def xwing(db, user):
    product = Product(name="X-Wing", width_mm=200, height_mm=150, price_cent=2490, product_type="finished")
    db.add(product)
    db.commit()
    cart_service.add_item(db, user, product.id, 2)
    return product


def fail(*args, **kwargs):
    """Ersatz für storage.save_file: Speicher nicht erreichbar."""
    raise RuntimeError("Speicher nicht erreichbar")


def place(db, user, **changes):
    return order_service.place_order(db, user, order_data(**changes), today=TUESDAY)


# --------------------------------------------------------------------------- Normalfall


def test_invoice_is_created_after_order(db, user, xwing, upload_dir):
    order = place(db, user)
    assert order.invoice_path == f"invoices/RE-{order.id:06d}.pdf"
    assert isinstance(order.invoice_created_at, datetime)
    stored = (upload_dir / order.invoice_path).read_bytes()
    assert stored.startswith(b"%PDF")


def test_invoice_content(db, user, xwing):
    order = place(db, user)
    pdf, filename = invoice_service.get_invoice_pdf(db, user, order.id)
    assert filename == f"Rechnung-RE-{order.id:06d}.pdf"
    for text in [order_service.order_number(order), f"RE-{order.id:06d}", "X-Wing", "24,90 €", "49,80 €",
                 "Anna Muster", "Musterstraße 12a", "90402 Nürnberg", DEMO_NOTICE, "PayPal"]:
        assert pdf_text(text) in pdf, text


def test_invoice_uses_billing_address_and_bank_transfer_note(db, user, xwing):
    billing = address(salutation="herr", first_name="Ben", last_name="Holz", street="Am Ring", house_number="3", city="Fürth",
                      postal_code="90762")
    order = place(db, user, billing_same_as_shipping=False, billing=billing, payment_method="bank_transfer")
    pdf, _ = invoice_service.get_invoice_pdf(db, user, order.id)
    assert pdf_text("Herr Ben Holz") in pdf  # Anrede vor dem Namen (US07)
    assert pdf_text("Am Ring 3") in pdf
    assert pdf_text("Banküberweisung") in pdf
    assert pdf_text("LIEFERADRESSE") in pdf  # Lieferadresse weicht ab und steht zusätzlich drauf
    assert b"Verwendungszweck" in pdf


def test_invoice_url():
    class FakeOrder:
        id = 42

    assert invoice_service.invoice_url(FakeOrder()) == "/api/orders/42/invoice"


# --------------------------------------------------------------------------- Festgeschrieben


def test_invoice_keeps_prices_and_address_after_changes(db, user, xwing, upload_dir):
    order = place(db, user)
    xwing.price_cent = 9999
    user.addresses[0].city = "Berlin"
    db.commit()

    # Auch neu erzeugt (Datei weg) bleibt alles wie bei der Bestellung
    (upload_dir / order.invoice_path).unlink()
    pdf, _ = invoice_service.get_invoice_pdf(db, user, order.id)
    assert pdf_text("24,90 €") in pdf
    assert pdf_text("99,99 €") not in pdf
    assert pdf_text("90402 Nürnberg") in pdf
    assert pdf_text("Berlin") not in pdf


def test_regenerated_invoice_keeps_its_date(db, user, xwing, upload_dir):
    order = place(db, user)
    order.invoice_created_at = datetime(2026, 12, 1, 10, 0)
    db.commit()
    (upload_dir / order.invoice_path).unlink()
    pdf, _ = invoice_service.get_invoice_pdf(db, user, order.id)
    assert pdf_text("1. Dezember 2026") in pdf
    assert order.invoice_created_at == datetime(2026, 12, 1, 10, 0)


# --------------------------------------------------------------------------- Fehler und Grenzfälle


def test_storage_error_does_not_break_the_order(db, user, xwing, monkeypatch):
    monkeypatch.setattr(storage, "save_file", fail)
    order = place(db, user)
    assert order.id is not None
    assert order.status == "ordered"
    assert order.invoice_path is None
    assert cart_service.get_cart(db, user).item_count == 0  # Bestellung ist trotzdem abgeschlossen


def test_missing_invoice_is_created_on_first_request(db, user, xwing, monkeypatch, upload_dir):
    original = storage.save_file
    monkeypatch.setattr(storage, "save_file", fail)
    order = place(db, user)
    assert order.invoice_path is None

    monkeypatch.setattr(storage, "save_file", original)
    pdf, _ = invoice_service.get_invoice_pdf(db, user, order.id)
    assert pdf.startswith(b"%PDF")
    db.refresh(order)
    assert order.invoice_path is not None
    assert Path(upload_dir / order.invoice_path).is_file()


def test_invoice_is_shown_even_if_storage_stays_broken(db, user, xwing, monkeypatch):
    monkeypatch.setattr(storage, "save_file", fail)
    order = place(db, user)
    pdf, _ = invoice_service.get_invoice_pdf(db, user, order.id)
    assert pdf.startswith(b"%PDF")
    assert order.invoice_path is None


def test_customer_image_item_is_marked(db, user):
    product = Product(name="Gravurplatte", width_mm=100, height_mm=100, price_cent=1990, product_type="finished")
    db.add(product)
    db.commit()
    cart_service.add_item(db, user, product.id, 1)
    order = place(db, user)
    order.items[0].customer_image_id = 7  # wie bei US07 Task 3; nur im Speicher, ohne echtes Bild
    data = invoice_service.build_invoice_data(db, order, TUESDAY)
    assert data.lines[0].name == "Gravurplatte (mit deinem Motiv)"


# --------------------------------------------------------------------------- Rechte


def test_other_customer_gets_not_found(db, user, other_user, xwing):
    order = place(db, user)
    with pytest.raises(order_service.OrderNotFoundError):
        invoice_service.get_invoice_pdf(db, other_user, order.id)


def test_unknown_order_gets_not_found(db, user):
    with pytest.raises(order_service.OrderNotFoundError):
        invoice_service.get_invoice_pdf(db, user, 999)
