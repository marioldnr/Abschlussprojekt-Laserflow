"""Tests für "Bestellstatus ändern" (US12): status_service.py und PUT /api/employee/orders/{id}/status.

Akzeptanzkriterien:
    1. Status eingegangen → in Bearbeitung → Fertig → versendet; "eingegangen" setzt der Bestellabschluss.
    2. "in Bearbeitung": E-Mail an den Kunden.
    3. "versendet": E-Mail an den Kunden.
    4. "eingegangen" und "Fertig": keine E-Mail.
    5. Der Status steht in der Bestellhistorie des Kunden.
    Zusatz: Mitarbeiter und Admins können stornieren, solange nicht versendet (mit E-Mail).
            Kunden können die eigene Bestellung stornieren, solange sie "eingegangen" ist.
            Status ändern dürfen nur Mitarbeiter und Admins.
"""

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.accounts.models import User
from app.accounts.service import hash_password
from app.catalog.models import Product
from app.database import init_db
from app.orders import history_service, order_service, overview_service, status_service
from app.orders.models import Order, OrderItem

PASSWORD = "geheim123"


class MailList(list):
    """Liste der abgefangenen E-Mails; ``sender`` ist die Ersatzfunktion."""


@pytest.fixture
def mails(monkeypatch):
    """Fängt E-Mails ab. ``mails.ok = False`` simuliert einen fehlgeschlagenen Versand."""
    sent = MailList()

    def fake_send(to, subject, body):
        sent.append({"to": to, "subject": subject, "body": body})
        return fake_send.ok

    fake_send.ok = True
    monkeypatch.setattr(status_service, "send_mail", fake_send)
    sent.sender = fake_send
    return sent


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


def add_user(db, email, role="customer", first="Anna", active=True):
    user = User(email=email, password_hash=hash_password(PASSWORD), role=role, first_name=first, last_name="Muster",
                is_verified=True, is_active=active)
    db.add(user)
    db.commit()
    return user


def add_order(db, user, product, status="ordered"):
    order = Order(user_id=user.id, status=status, total_cent=2990, payment_method="paypal",
                  ordered_at=datetime(2026, 12, 3, 10, 0),
                  ship_first_name="Anna", ship_last_name="Muster", ship_street="Musterstraße 12a",
                  ship_postal_code="90402", ship_city="Nürnberg",
                  bill_first_name="Anna", bill_last_name="Muster", bill_street="Musterstraße 12a",
                  bill_postal_code="90402", bill_city="Nürnberg")
    order.items.append(OrderItem(product_id=product.id, quantity=1, unit_price_cent=2990))
    db.add(order)
    db.commit()
    return order


@pytest.fixture
def data(session_factory):
    db = session_factory()
    board = Product(name="Holzbrett mit deinem Foto", width_mm=200, height_mm=160, price_cent=2990)
    db.add(board)
    db.commit()
    anna = add_user(db, "anna@example.de")
    add_user(db, "mia@example.de", role="employee", first="Mia")
    carla = add_user(db, "carla@example.de", first="Carla", active=False)  # Konto gelöscht, Bestellung läuft
    ids = {
        "anna": anna.id,
        "carla": carla.id,
        "order": add_order(db, anna, board).id,
        "carla_order": add_order(db, carla, board, status="finished").id,
        "cancelled": add_order(db, anna, board, status="cancelled").id,
        "legacy_paid": add_order(db, anna, board, status="paid").id,
    }
    db.close()
    return ids


def status_of(session_factory, order_id):
    db = session_factory()
    try:
        return db.get(Order, order_id).status
    finally:
        db.close()


# --------------------------------------------------------------------------- Kriterium 1: Ablauf


def test_next_statuses_only_forward():
    assert status_service.next_statuses("ordered") == ["in_production", "finished", "shipped", "cancelled"]
    assert status_service.next_statuses("paid") == ["in_production", "finished", "shipped", "cancelled"]  # alte Daten
    assert status_service.next_statuses("in_production") == ["finished", "shipped", "cancelled"]
    assert status_service.next_statuses("finished") == ["shipped", "cancelled"]
    assert status_service.next_statuses("shipped") == []
    assert status_service.next_statuses("cancelled") == []


def test_full_flow(session_factory, data, mails):
    db = session_factory()
    for status in ("in_production", "finished", "shipped"):
        status_service.change_status(db, data["order"], status)
        assert status_of(session_factory, data["order"]) == status


def test_backwards_and_invalid_are_refused(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "finished")
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["order"], "in_production")
    assert error.value.detail == status_service.MSG_NOT_FORWARD
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["order"], "ordered")  # "eingegangen" setzt nur der Bestellabschluss
    assert error.value.detail == status_service.MSG_INVALID_STATUS
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["cancelled"], "shipped")
    assert error.value.detail == status_service.MSG_CLOSED
    with pytest.raises(order_service.OrderNotFoundError):
        status_service.change_status(db, 9999, "shipped")


def test_new_orders_start_as_eingegangen():
    assert order_service.STATUS_ORDERED == "ordered"
    assert order_service.STATUS_LABELS["ordered"] == "eingegangen"
    assert order_service.STATUS_LABELS["in_production"] == "in Bearbeitung"
    assert order_service.STATUS_LABELS["finished"] == "Fertig"


# --------------------------------------------------------------------------- Kriterien 2–4: E-Mails


def test_in_progress_sends_mail(session_factory, data, mails):
    db = session_factory()
    result = status_service.change_status(db, data["order"], "in_production")
    assert result["mail"] == "sent"
    assert len(mails) == 1
    number = f"LF-{data['order']:06d}"
    assert mails[0]["to"] == "anna@example.de"
    assert number in mails[0]["subject"] and "bearbeitet" in mails[0]["subject"]
    assert "Hallo Anna" in mails[0]["body"]
    assert "29,90" not in mails[0]["body"] and "Musterstraße" not in mails[0]["body"]  # knapp: ohne Preis und Adresse


def test_shipped_sends_mail(session_factory, data, mails):
    db = session_factory()
    result = status_service.change_status(db, data["order"], "shipped")
    assert result["mail"] == "sent"
    assert [mail["subject"] for mail in mails] == [f"Deine LaserFlow-Bestellung LF-{data['order']:06d} ist unterwegs"]
    assert "versendet" in mails[0]["body"]


def test_finished_sends_no_mail(session_factory, data, mails):
    db = session_factory()
    result = status_service.change_status(db, data["order"], "finished")
    assert (result["mail"], mails) == ("none", [])


def test_failed_mail_keeps_the_status(session_factory, data, mails):
    mails.sender.ok = False
    db = session_factory()
    result = status_service.change_status(db, data["order"], "in_production")
    assert result["mail"] == "not_sent"
    assert status_of(session_factory, data["order"]) == "in_production"


# --------------------------------------------------------------------------- Stornieren


def test_cancel_sends_mail_and_closes_the_order(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "in_production")
    result = status_service.change_status(db, data["order"], "cancelled")
    assert result["mail"] == "sent"
    assert mails[-1]["subject"] == f"Deine LaserFlow-Bestellung LF-{data['order']:06d} wurde storniert"
    assert status_of(session_factory, data["order"]) == "cancelled"
    assert status_service.next_statuses("cancelled") == []
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["order"], "shipped")
    assert error.value.detail == status_service.MSG_CLOSED


def test_cancel_reason_goes_into_the_mail(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "cancelled", "  Das Holz ist   leider ausverkauft. ")
    assert "Grund: Das Holz ist leider ausverkauft.\n" in mails[0]["body"]


def test_cancel_without_reason_has_no_reason_line(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "cancelled", "")
    assert "Grund:" not in mails[0]["body"]


def test_cancel_reason_too_long(session_factory, data, mails):
    db = session_factory()
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["order"], "cancelled", "x" * 501)
    assert error.value.detail == status_service.MSG_REASON_TOO_LONG
    assert status_of(session_factory, data["order"]) == "ordered" and mails == []


def test_reason_is_ignored_for_other_statuses(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "in_production", "egal")
    assert "Grund:" not in mails[0]["body"]


def test_shipped_orders_cannot_be_cancelled(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["order"], "shipped")
    with pytest.raises(status_service.StatusError) as error:
        status_service.change_status(db, data["order"], "cancelled")
    assert error.value.detail == status_service.MSG_CLOSED


def test_cancelling_last_order_anonymizes_deleted_account(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["carla_order"], "cancelled")
    db.close()
    db = session_factory()
    assert db.get(User, data["carla"]).anonymized_at is not None


def test_customer_cancels_own_new_order(session_factory, data, mails):
    db = session_factory()
    anna = db.get(User, data["anna"])
    result = status_service.cancel_by_customer(db, anna, data["order"])
    assert result["mail"] == "sent" and "storniert" in mails[0]["subject"]
    assert status_of(session_factory, data["order"]) == "cancelled"
    with pytest.raises(status_service.StatusError) as error:  # zweimal geht nicht
        status_service.cancel_by_customer(db, anna, data["order"])
    assert error.value.detail == status_service.MSG_CLOSED


@pytest.mark.parametrize("status", ["in_production", "finished", "shipped"])
def test_customer_cannot_cancel_once_work_started(session_factory, data, mails, status):
    db = session_factory()
    status_service.change_status(db, data["order"], status)
    with pytest.raises(status_service.StatusError) as error:
        status_service.cancel_by_customer(db, db.get(User, data["anna"]), data["order"])
    assert error.value.detail == status_service.MSG_CUSTOMER_TOO_LATE


def test_customer_cannot_cancel_foreign_order(session_factory, data, mails):
    db = session_factory()
    carla = db.get(User, data["carla"])
    with pytest.raises(order_service.OrderNotFoundError):
        status_service.cancel_by_customer(db, carla, data["order"])
    assert status_of(session_factory, data["order"]) == "ordered"


def test_legacy_paid_counts_as_new(session_factory, data, mails):
    db = session_factory()
    status_service.cancel_by_customer(db, db.get(User, data["anna"]), data["legacy_paid"])
    assert status_of(session_factory, data["legacy_paid"]) == "cancelled"


def test_history_shows_cancelled():
    assert history_service.status_display("cancelled") == ("storniert", 0)


# --------------------------------------------------------------------------- Gelöschtes Konto (US10)


def test_shipping_last_order_anonymizes_deleted_account(session_factory, data, mails):
    db = session_factory()
    status_service.change_status(db, data["carla_order"], "shipped")
    assert mails[0]["to"] == "carla@example.de"  # Versandmitteilung gehört noch zur Bestellung
    db.close()
    db = session_factory()
    carla = db.get(User, data["carla"])
    assert carla.anonymized_at is not None
    assert carla.email.endswith("@anonymisiert.invalid")


def test_finished_counts_as_open_for_deleted_accounts(session_factory, data, mails):
    """Sonst würde ein gelöschtes Konto schon bei "Fertig" anonymisiert – vor dem Versand."""
    from app.accounts import account_service
    db = session_factory()
    carla = db.get(User, data["carla"])
    assert account_service.has_open_orders(db, carla)


# --------------------------------------------------------------------------- Kriterium 5: Bestellhistorie


def test_history_shows_every_status():
    assert history_service.status_display("ordered") == ("eingegangen", 1)
    assert history_service.status_display("in_production") == ("in Bearbeitung", 2)
    assert history_service.status_display("finished") == ("Fertig", 3)
    assert history_service.status_display("shipped") == ("versendet", 4)


def test_overview_offers_next_statuses(session_factory, data, mails):
    db = session_factory()
    order = overview_service.order_view(db, db.get(Order, data["order"]))
    assert order["next_statuses"] == [
        {"value": "in_production", "label": "in Bearbeitung", "sends_mail": True},
        {"value": "finished", "label": "Fertig", "sends_mail": False},
        {"value": "shipped", "label": "versendet", "sends_mail": True},
        {"value": "cancelled", "label": "storniert", "sends_mail": True},
    ]
    counts = overview_service.list_orders(db)["counts"]
    assert counts["open"] == 3  # eingegangen, Fertig (Carla) und alter Status "bezahlt"


# --------------------------------------------------------------------------- HTTP


httpx = pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")


@pytest.fixture
def client(session_factory, data):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.accounts.router import router as accounts_router
    from app.database import get_db
    from app.orders.cancel_router import router as cancel_router
    from app.orders.overview_router import router as overview_router

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    app.include_router(accounts_router)
    app.include_router(overview_router)
    app.include_router(cancel_router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_status_endpoint_needs_employee(client, data, mails):
    url = f"/api/employee/orders/{data['order']}/status"
    assert client.put(url, json={"status": "shipped"}).status_code == 401
    login(client, "anna@example.de")
    assert client.put(url, json={"status": "shipped"}).status_code == 403
    assert mails == []


def test_status_endpoint(client, data, mails):
    login(client, "mia@example.de")
    url = f"/api/employee/orders/{data['order']}/status"
    response = client.put(url, json={"status": "in_production"})
    assert response.status_code == 200
    body = response.json()
    assert body["mail"] == "sent"
    assert body["message"].startswith("Status gespeichert. Der Kunde hat eine E-Mail bekommen")
    assert (body["order"]["status"], body["order"]["status_label"]) == ("in_production", "in Bearbeitung")
    assert [option["value"] for option in body["order"]["next_statuses"]] == ["finished", "shipped", "cancelled"]
    back = client.put(url, json={"status": "in_production"})
    assert back.status_code == 400
    assert back.json()["detail"] == status_service.MSG_NOT_FORWARD
    assert client.put("/api/employee/orders/9999/status", json={"status": "shipped"}).status_code == 404


def test_customer_cancel_endpoint(client, data, mails):
    url = f"/api/orders/{data['order']}/cancel"
    assert client.post(url).status_code == 401
    login(client, "anna@example.de")
    # Status ändern darf ein Kunde nicht, stornieren schon
    assert client.put(f"/api/employee/orders/{data['order']}/status", json={"status": "cancelled"}).status_code == 403
    response = client.post(url)
    assert response.status_code == 200
    assert response.json()["status_label"] == "storniert"
    assert response.json()["message"].startswith("Deine Bestellung ist storniert")
    again = client.post(url)
    assert again.status_code == 400
    assert client.post(f"/api/orders/{data['carla_order']}/cancel").status_code == 404  # fremde Bestellung

