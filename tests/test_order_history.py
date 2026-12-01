"""Tests für die Bestellhistorie (US09 Task 1): history_service.py und history_router.py.

Bestellungen werden hier direkt angelegt, weil der Bestellabschluss (#87) getrennt entsteht.
"""

import re
from datetime import date, datetime

import pytest

pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.accounts import service as accounts_service  # noqa: E402
from app.accounts.models import User  # noqa: E402
from app.accounts.router import router as auth_router  # noqa: E402
from app.catalog.models import Product, ProductImage  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.orders import history_service  # noqa: E402
from app.orders.history_router import router as history_router  # noqa: E402
from app.orders.models import Order, OrderItem  # noqa: E402

ADDRESS = dict(
    ship_first_name="Anna", ship_last_name="Muster", ship_street="Musterstraße 12", ship_postal_code="12345",
    ship_city="Musterstadt", bill_first_name="Anna", bill_last_name="Muster", bill_street="Musterstraße 12",
    bill_postal_code="12345", bill_city="Musterstadt",
)


def make_user(db, email):
    user = User(email=email, password_hash="x", is_verified=True)
    db.add(user)
    db.commit()
    return user


def make_product(db, name="X-Wing", price_cent=2490):
    product = Product(name=name, width_mm=200, height_mm=150, price_cent=price_cent, product_type="finished")
    db.add(product)
    db.commit()
    return product


def make_order(db, user, product, *, quantity=1, unit_price_cent=2490, status="ordered",
               ordered_at=datetime(2026, 12, 1, 10, 0), expected=date(2026, 12, 8), image_id=None):
    order = Order(user_id=user.id, status=status, ordered_at=ordered_at, expected_delivery=expected,
                  payment_method="paypal", total_cent=unit_price_cent * quantity, **ADDRESS)
    order.items.append(OrderItem(product_id=product.id, quantity=quantity, unit_price_cent=unit_price_cent,
                                 customer_image_id=image_id))
    db.add(order)
    db.commit()
    return order


@pytest.fixture
def user(db):
    return make_user(db, "anna@example.de")


@pytest.fixture
def product(db):
    return make_product(db)


# --------------------------------------------------------------------------- Service


def test_no_orders(db, user):
    assert history_service.list_orders(db, user) == []


def test_orders_newest_first_with_details(db, user, product):
    product.images.append(ProductImage(file_path="img/produkte/x-wing-1.jpg", sort_order=0))
    db.commit()
    old = make_order(db, user, product, ordered_at=datetime(2026, 11, 20, 9, 0), expected=date(2026, 11, 27))
    new = make_order(db, user, product, quantity=3, ordered_at=datetime(2026, 12, 1, 10, 0))

    orders = history_service.list_orders(db, user)
    assert [o.id for o in orders] == [new.id, old.id]
    first = orders[0]
    assert first.total_cent == 3 * 2490
    assert first.expected_delivery == date(2026, 12, 8)
    assert first.status == "ordered"
    assert first.status_label == "eingegangen"
    assert first.items[0].name == "X-Wing"
    assert first.items[0].quantity == 3
    assert first.items[0].line_total_cent == 3 * 2490
    assert first.items[0].image == "img/produkte/x-wing-1.jpg"


def test_same_time_sorted_by_number(db, user, product):
    same = datetime(2026, 12, 1, 10, 0)
    a = make_order(db, user, product, ordered_at=same)
    b = make_order(db, user, product, ordered_at=same)
    assert [o.id for o in history_service.list_orders(db, user)] == [b.id, a.id]


def test_price_at_order_time_is_kept(db, user, product):
    """Ändert sich der Produktpreis später, zeigt die Historie den damaligen Preis."""
    make_order(db, user, product, unit_price_cent=2490)
    product.price_cent = 9990
    db.commit()
    order = history_service.list_orders(db, user)[0]
    assert order.items[0].unit_price_cent == 2490
    assert order.total_cent == 2490


def test_customer_image_is_shown(db, user, product):
    make_order(db, user, product, image_id=7)
    item = history_service.list_orders(db, user)[0].items[0]
    assert item.customer_image_id == 7
    assert item.image == "/api/images/7/original"


@pytest.mark.parametrize(
    ("status", "label", "step"),
    [("ordered", "eingegangen", 1), ("paid", "eingegangen", 1), ("in_production", "in Bearbeitung", 2),
     ("shipped", "versendet", 3), ("cancelled", "storniert", 0), ("unbekannt", "eingegangen", 1)],
)
def test_status_display(status, label, step):
    assert history_service.status_display(status) == (label, step)


def test_only_own_orders(db, user, product):
    other = make_user(db, "ben@example.de")
    mine = make_order(db, user, product)
    foreign = make_order(db, other, product)
    assert [o.id for o in history_service.list_orders(db, user)] == [mine.id]
    assert history_service.get_order(db, user, mine.id).id == mine.id
    with pytest.raises(history_service.OrderNotFoundError):
        history_service.get_order(db, user, foreign.id)
    with pytest.raises(history_service.OrderNotFoundError):
        history_service.get_order(db, user, 12345)


# --------------------------------------------------------------------------- Endpunkte


@pytest.fixture
def app_db(monkeypatch):
    mails = []
    monkeypatch.setattr(accounts_service, "send_mail", lambda to, subject, body: mails.append(body))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(history_router)
    app.dependency_overrides[get_db] = override_get_db
    yield app, session, mails
    engine.dispose()


def login_as(app, mails, email):
    client = TestClient(app)
    client.post("/api/auth/register", json={
        "email": email, "password": "geheim123", "first_name": "Anna", "last_name": "Muster",
        "street": "Musterstraße", "house_number": "12", "postal_code": "12345", "city": "Musterstadt"})
    code = re.search(r"Bestätigungscode lautet: (\d{4})", mails[-1]).group(1)
    client.post("/api/auth/verify", json={"email": email, "code": code})
    return client


@pytest.mark.parametrize("path", ["/api/orders", "/api/orders/1"])
def test_without_login_gives_401(app_db, path):
    assert TestClient(app_db[0]).get(path).status_code == 401


def test_endpoints_show_only_own_orders(app_db):
    app, session, mails = app_db
    anna = login_as(app, mails, "anna@example.de")
    ben = login_as(app, mails, "ben@example.de")
    with session() as db:
        product = make_product(db)
        anna_user = db.query(User).filter_by(email="anna@example.de").one()
        order_id = make_order(db, anna_user, product, quantity=2).id

    orders = anna.get("/api/orders").json()
    assert len(orders) == 1
    assert orders[0]["status_label"] == "eingegangen"
    assert orders[0]["status_step"] == 1
    assert orders[0]["expected_delivery"] == "2026-12-08"
    assert orders[0]["items"][0]["quantity"] == 2
    assert anna.get(f"/api/orders/{order_id}").status_code == 200

    assert ben.get("/api/orders").json() == []
    assert ben.get(f"/api/orders/{order_id}").status_code == 404
