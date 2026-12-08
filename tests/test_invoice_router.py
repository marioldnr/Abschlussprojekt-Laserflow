"""Tests für GET /api/orders/{id}/invoice (US09 Task 3) und die Rechnung in der Historie, über HTTP.

Eigene kleine App mit Anmelden, Warenkorb, Bestellabschluss, Historie und Rechnung.
Datenbank im Arbeitsspeicher, Dateien in einem temporären Ordner. Aufbau wie test_order_router.py.
"""

import re

import pytest

pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import config  # noqa: E402
from app.accounts import service as accounts_service  # noqa: E402
from app.accounts.router import router as auth_router  # noqa: E402
from app.catalog.models import Product  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.orders.cart_router import router as cart_router  # noqa: E402
from app.orders.history_router import router as history_router  # noqa: E402
from app.orders.invoice_router import router as invoice_router  # noqa: E402
from app.orders.order_router import router as order_router  # noqa: E402

PASSWORD = "geheim123"
ADDRESS = {
    "first_name": "Anna", "last_name": "Muster", "street": "Musterstraße",
    "house_number": "12", "postal_code": "12345", "city": "Musterstadt",
}


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def sent_mails(monkeypatch):
    mails = []
    monkeypatch.setattr(accounts_service, "send_mail", lambda to, subject, body: mails.append(body))
    return mails


@pytest.fixture
def setup(sent_mails):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    testing_session = sessionmaker(bind=engine, autoflush=False)
    with testing_session() as db:
        product = Product(name="X-Wing", width_mm=200, height_mm=150, price_cent=2490, product_type="finished")
        db.add(product)
        db.commit()
        product_id = product.id

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    for router in (auth_router, cart_router, history_router, order_router, invoice_router):
        app.include_router(router)
    app.dependency_overrides[get_db] = override_get_db
    yield app, product_id
    engine.dispose()


def login_as(app, sent_mails, email: str) -> TestClient:
    client = TestClient(app)
    client.post("/api/auth/register", json={"email": email, "password": PASSWORD, **ADDRESS})
    code = re.search(r"Bestätigungscode lautet: (\d{4})", sent_mails[-1]).group(1)
    client.post("/api/auth/verify", json={"email": email, "code": code})
    return client


@pytest.fixture
def anna(setup, sent_mails):
    return login_as(setup[0], sent_mails, "anna@example.de")


@pytest.fixture
def order(anna, setup):
    anna.post("/api/cart", json={"product_id": setup[1], "quantity": 2})
    body = {"shipping": dict(ADDRESS, salutation="frau"), "billing_same_as_shipping": True, "payment_method": "paypal"}
    response = anna.post("/api/orders", json=body)
    assert response.status_code == 201
    return response.json()


# --------------------------------------------------------------------------- Normalfall


def test_view_invoice_inline(anna, order):
    response = anna.get(f"/api/orders/{order['id']}/invoice")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline;")
    assert f"Rechnung-RE-{order['id']:06d}.pdf" in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]
    assert response.content.startswith(b"%PDF")
    assert order["order_number"].encode() in response.content


def test_download_invoice(anna, order):
    response = anna.get(f"/api/orders/{order['id']}/invoice?download=true")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")


def test_order_response_links_invoice(order):
    assert order["invoice_url"] == f"/api/orders/{order['id']}/invoice"


def test_history_shows_order_number_and_invoice(anna, order):
    orders = anna.get("/api/orders").json()
    assert orders[0]["order_number"] == order["order_number"]
    assert orders[0]["invoice_url"] == order["invoice_url"]


def test_invoice_is_stored_with_the_order(order, upload_dir):
    assert (upload_dir / "invoices" / f"RE-{order['id']:06d}.pdf").is_file()


# --------------------------------------------------------------------------- Rechte und Fehler


def test_without_login_gives_401(setup):
    assert TestClient(setup[0]).get("/api/orders/1/invoice").status_code == 401


def test_foreign_invoice_gives_404(setup, sent_mails, order):
    ben = login_as(setup[0], sent_mails, "ben@example.de")
    response = ben.get(f"/api/orders/{order['id']}/invoice")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_unknown_order_gives_404(anna):
    assert anna.get("/api/orders/999/invoice").status_code == 404


def test_invalid_id_gives_422(anna):
    assert anna.get("/api/orders/abc/invoice").status_code == 422
