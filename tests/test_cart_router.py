"""Tests für die Endpunkte unter /api/cart (US07 Task 1) über HTTP.

Eigene kleine App mit /api/auth (zum Anmelden) und /api/cart, Datenbank im
Arbeitsspeicher. Aufbau wie in test_images_router.py.
"""

import re

import pytest

pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.accounts import service as accounts_service  # noqa: E402
from app.accounts.router import router as auth_router  # noqa: E402
from app.catalog.models import Product  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.images.models import CustomerImage  # noqa: E402
from app.orders import cart_service  # noqa: E402
from app.orders.cart_router import router as cart_router  # noqa: E402

PASSWORD = "geheim123"


def register_body(email: str) -> dict:
    return {
        "email": email, "password": PASSWORD, "first_name": "Anna", "last_name": "Muster",
        "street": "Musterstraße", "house_number": "12", "postal_code": "12345", "city": "Musterstadt",
    }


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
    app.dependency_overrides[get_db] = override_get_db
    yield app, product_id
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
def product_id(setup):
    return setup[1]


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/api/cart"), ("post", "/api/cart"), ("patch", "/api/cart/1"), ("delete", "/api/cart/1")],
)
def test_without_login_gives_401(setup, method, path):
    assert getattr(TestClient(setup[0]), method)(path).status_code == 401


def test_add_change_remove(anna, product_id):
    response = anna.post("/api/cart", json={"product_id": product_id, "quantity": 2})
    assert response.status_code == 200
    cart = response.json()
    assert cart["item_count"] == 2
    assert cart["total_cent"] == 4980
    item_id = cart["items"][0]["id"]

    cart = anna.patch(f"/api/cart/{item_id}", json={"quantity": 5}).json()
    assert cart["items"][0]["quantity"] == 5
    assert anna.get("/api/cart").json()["total_cent"] == 5 * 2490

    assert anna.delete(f"/api/cart/{item_id}").status_code == 204
    assert anna.get("/api/cart").json()["items"] == []


def test_default_quantity_is_1(anna, product_id):
    assert anna.post("/api/cart", json={"product_id": product_id}).json()["item_count"] == 1


@pytest.mark.parametrize("quantity", [0, -1, 21])
def test_invalid_quantity_gives_422(anna, product_id, quantity):
    assert anna.post("/api/cart", json={"product_id": product_id, "quantity": quantity}).status_code == 422
    item_id = anna.post("/api/cart", json={"product_id": product_id}).json()["items"][0]["id"]
    assert anna.patch(f"/api/cart/{item_id}", json={"quantity": quantity}).status_code == 422


def test_unknown_product_gives_404(anna):
    response = anna.post("/api/cart", json={"product_id": 999})
    assert response.status_code == 404
    assert response.json()["detail"] == cart_service.MSG_PRODUCT_NOT_FOUND


def test_foreign_item_gives_404(setup, sent_mails, anna, product_id):
    item_id = anna.post("/api/cart", json={"product_id": product_id}).json()["items"][0]["id"]
    ben = login_as(setup[0], sent_mails, "ben@example.de")
    assert ben.get("/api/cart").json()["items"] == []
    assert ben.patch(f"/api/cart/{item_id}", json={"quantity": 3}).status_code == 404
    assert ben.delete(f"/api/cart/{item_id}").status_code == 404
    assert anna.get("/api/cart").json()["item_count"] == 1


def test_product_with_own_image(setup, anna):
    """Gravurplatte mit eigenem Bild: ohne Bild 422, Bild noch nicht aufbereitet 409, danach in den Warenkorb."""
    app, _ = setup
    db = next(app.dependency_overrides[get_db]())
    plate = Product(name="Gravurplatte", width_mm=100, height_mm=80, price_cent=1290, product_type="customer_image",
                    engraving_width_mm=80, engraving_height_mm=60)
    db.add(plate)
    db.commit()
    user_id = anna.get("/api/auth/me").json()["id"]
    image = CustomerImage(user_id=user_id, product_id=plate.id, original_path="customer-images/1-x.png")
    db.add(image)
    db.commit()

    assert anna.post("/api/cart", json={"product_id": plate.id}).status_code == 422
    # Nur hochgeladen, noch nicht freigestellt (US05): Der Kunde hat die Vorschau nicht gesehen (US07)
    not_prepared = anna.post("/api/cart", json={"product_id": plate.id, "customer_image_id": image.id})
    assert not_prepared.status_code == 409
    assert not_prepared.json()["detail"] == cart_service.MSG_IMAGE_NOT_PREPARED

    image.status = "ready"
    image.chosen_variant = "background_removed"
    db.commit()
    cart = anna.post("/api/cart", json={"product_id": plate.id, "customer_image_id": image.id}).json()
    assert cart["items"][0]["customer_image_id"] == image.id
    assert cart["items"][0]["image"] == f"/api/images/{image.id}/original"
