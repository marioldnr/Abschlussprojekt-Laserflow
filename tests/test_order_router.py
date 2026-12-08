"""Tests für die Endpunkte unter /api/orders (US07 Task 4 und 5) über HTTP.

Eigene kleine App mit /api/auth (Anmelden), /api/cart und /api/orders, Datenbank im
Arbeitsspeicher. Aufbau wie in test_cart_router.py.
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
from app.orders import order_service  # noqa: E402
from app.orders.cart_router import router as cart_router  # noqa: E402
from app.orders.order_router import router as order_router  # noqa: E402

PASSWORD = "geheim123"

ADDRESS = {
    "first_name": "Anna", "last_name": "Muster", "street": "Musterstraße",
    "house_number": "12", "postal_code": "12345", "city": "Musterstadt",
}


def register_body(email: str) -> dict:
    return {"email": email, "password": PASSWORD, **ADDRESS}


def order_body(**changes) -> dict:
    body = {"shipping": dict(ADDRESS, salutation="frau"), "billing_same_as_shipping": True, "payment_method": "paypal"}
    body.update(changes)
    return body


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Seit US09 erstellt jede Bestellung eine Rechnung: in einen Wegwerf-Ordner statt nach uploads/."""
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
    app.include_router(auth_router)
    app.include_router(cart_router)
    app.include_router(order_router)
    app.dependency_overrides[get_db] = override_get_db
    yield app, product_id, testing_session
    engine.dispose()


def login_as(app, sent_mails, email: str) -> TestClient:
    client = TestClient(app)
    client.post("/api/auth/register", json=register_body(email))
    code = re.search(r"Bestätigungscode lautet: (\d{4})", sent_mails[-1]).group(1)
    client.post("/api/auth/verify", json={"email": email, "code": code})
    return client


@pytest.fixture
def anna(setup, sent_mails):
    return login_as(setup[0], sent_mails, "anna@example.de")


@pytest.fixture
def anna_with_cart(anna, setup):
    anna.post("/api/cart", json={"product_id": setup[1], "quantity": 2})
    return anna


# --------------------------------------------------------------------------- Rechte


@pytest.mark.parametrize(("method", "path"), [("post", "/api/orders"), ("get", "/api/orders/1")])
def test_without_login_gives_401(setup, method, path):
    assert getattr(TestClient(setup[0]), method)(path).status_code == 401


def test_foreign_order_gives_404(setup, sent_mails, anna_with_cart):
    order_id = anna_with_cart.post("/api/orders", json=order_body()).json()["id"]
    ben = login_as(setup[0], sent_mails, "ben@example.de")
    response = ben.get(f"/api/orders/{order_id}")
    assert response.status_code == 404
    assert response.json()["detail"] == order_service.MSG_ORDER_NOT_FOUND


# --------------------------------------------------------------------------- Normalfall


def test_place_order_and_confirmation(anna_with_cart):
    response = anna_with_cart.post("/api/orders", json=order_body())
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "ordered"
    assert order["status_label"] == "eingegangen"
    assert order["total_cent"] == 4980
    assert order["payment_label"] == "PayPal"
    assert order["expected_delivery"]  # Datum im Format JJJJ-MM-TT
    assert order["shipping"]["street"] == "Musterstraße 12"
    assert order["billing_same_as_shipping"] is True
    assert order["items"][0]["unit_price_cent"] == 2490

    # Warenkorb ist leer, Bestätigung lässt sich erneut laden
    assert anna_with_cart.get("/api/cart").json()["item_count"] == 0
    again = anna_with_cart.get(f"/api/orders/{order['id']}")
    assert again.status_code == 200
    assert again.json()["order_number"] == order["order_number"]


def test_bank_transfer_with_other_billing_address(anna_with_cart):
    billing = dict(ADDRESS, salutation="herr", first_name="Ben", street="Am Ring", house_number="3")
    response = anna_with_cart.post(
        "/api/orders",
        json=order_body(billing_same_as_shipping=False, billing=billing, payment_method="bank_transfer"),
    )
    assert response.status_code == 201
    order = response.json()
    assert order["payment_method"] == "bank_transfer"
    assert order["billing"]["first_name"] == "Ben"
    assert (order["shipping"]["salutation"], order["billing"]["salutation"]) == ("Frau", "Herr")
    assert order["billing_same_as_shipping"] is False


def test_price_is_frozen_in_order(setup, anna_with_cart):
    order_id = anna_with_cart.post("/api/orders", json=order_body()).json()["id"]
    with setup[2]() as db:
        db.get(Product, setup[1]).price_cent = 100
        db.commit()
    assert anna_with_cart.get(f"/api/orders/{order_id}").json()["total_cent"] == 4980


# --------------------------------------------------------------------------- Ungültige Eingaben


def test_invalid_fields_give_422_per_field(anna_with_cart):
    body = order_body(shipping=dict(ADDRESS, salutation="frau", postal_code="12"), payment_method="")
    response = anna_with_cart.post("/api/orders", json=body)
    assert response.status_code == 422
    fields = {item["loc"][-1] for item in response.json()["detail"]}
    assert fields == {"ship_postal_code", "payment_method"}
    assert anna_with_cart.get("/api/cart").json()["item_count"] == 2  # nichts verloren


def test_empty_body_gives_german_messages(anna_with_cart):
    response = anna_with_cart.post("/api/orders", json={})
    assert response.status_code == 422
    messages = {item["loc"][-1]: item["msg"] for item in response.json()["detail"]}
    assert messages["ship_first_name"] == "Bitte fülle dieses Feld aus."
    assert messages["payment_method"] == order_service.MSG_PAYMENT_MISSING
    assert messages["ship_salutation"] == order_service.MSG_SALUTATION_MISSING


# --------------------------------------------------------------------------- Grenzfälle


def test_empty_cart_gives_409(anna):
    response = anna.post("/api/orders", json=order_body())
    assert response.status_code == 409
    assert response.json()["detail"] == order_service.MSG_CART_EMPTY


def test_sold_out_gives_409(setup, anna_with_cart):
    with setup[2]() as db:
        db.get(Product, setup[1]).is_sold_out = True
        db.commit()
    response = anna_with_cart.post("/api/orders", json=order_body())
    assert response.status_code == 409
    assert "X-Wing" in response.json()["detail"]


def test_double_submit_creates_only_one_order(anna_with_cart):
    assert anna_with_cart.post("/api/orders", json=order_body()).status_code == 201
    assert anna_with_cart.post("/api/orders", json=order_body()).status_code == 409
