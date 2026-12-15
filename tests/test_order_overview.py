"""Tests für die Bestellübersicht der Mitarbeiter (US11): overview_service.py und overview_router.py.

Akzeptanzkriterien:
    1. Eingegangene Bestellungen werden chronologisch angezeigt.
    2. Bestellungen desselben Kunden werden unter dessen Namen gruppiert (mit Anzahl).
    3. Bestellungen sind für Details auffächerbar (u. a. Artikel und Versandadresse).
    4. Produktionsdatei und Produktionspaket können heruntergeladen werden (Dateien erzeugt US08).
    5. Bestellungen von Kunden mit gelöschtem Konto sind als "Konto gelöscht" gekennzeichnet.
    (+ nur für Mitarbeiter und Admins)
"""

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config, storage
from app.accounts.models import User
from app.accounts.service import hash_password
from app.catalog.models import Product
from app.database import init_db
from app.images.models import CustomerImage
from app.orders import overview_service
from app.orders.models import Order, OrderItem
from app.production.models import ProductionFile, ProductionJob

PASSWORD = "geheim123"


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Dateien landen im lokalen Testordner, nie im Bildspeicher."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(config, "STORAGE_BUCKET", "")
    return tmp_path


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


def add_user(db, email, role="customer", first="Anna", last="Muster", active=True, anonymized=False):
    user = User(email=email, password_hash=hash_password(PASSWORD), role=role, first_name=first, last_name=last,
                is_verified=True, is_active=active, anonymized_at=datetime(2026, 12, 1) if anonymized else None)
    db.add(user)
    db.commit()
    return user


def add_order(db, user, product, day, status="paid", ship_last="Muster", image=None):
    order = Order(user_id=user.id, status=status, total_cent=2990, payment_method="paypal",
                  ordered_at=datetime(2026, 12, day, 10, 0),
                  ship_salutation="frau", ship_first_name="Anna", ship_last_name=ship_last,
                  ship_street="Musterstraße 12a", ship_postal_code="90402", ship_city="Nürnberg",
                  bill_salutation="frau", bill_first_name="Anna", bill_last_name=ship_last,
                  bill_street="Musterstraße 12a", bill_postal_code="90402", bill_city="Nürnberg")
    order.items.append(OrderItem(product_id=product.id, quantity=1, unit_price_cent=2990,
                                 customer_image_id=image.id if image else None))
    db.add(order)
    db.commit()
    return order


@pytest.fixture
def data(session_factory):
    """Anna (2 offene + 1 versendete), Ben (1 offene, älteste), gelöschte Konten mit offener und versendeter Bestellung."""
    db = session_factory()
    board = Product(name="Holzbrett mit deinem Foto", width_mm=200, height_mm=160, price_cent=2990)
    db.add(board)
    db.commit()
    users = {
        "admin": add_user(db, "admin@example.de", role="admin", first="Ada", last="Admin"),
        "mia": add_user(db, "mia@example.de", role="employee", first="Mia", last="Mitarbeiter"),
        "anna": add_user(db, "anna@example.de"),
        "ben": add_user(db, "ben@example.de", first="Ben", last="Holz"),
        # gelöscht, Anonymisierung wartet noch auf den Versand
        "carla": add_user(db, "carla@example.de", first="Carla", last="Geheim", active=False),
        "gone": add_user(db, "geloescht-6@anonymisiert.invalid", first=None, last=None, active=False, anonymized=True),
    }
    image = CustomerImage(user_id=users["anna"].id, product_id=board.id, original_path="customer-images/a.png",
                          background_removed_path="customer-images/a-frei.png", chosen_variant="background_removed")
    db.add(image)
    db.commit()
    orders = {
        "ben1": add_order(db, users["ben"], board, 2, status="ordered", ship_last="Holz"),
        "anna1": add_order(db, users["anna"], board, 3, image=image),
        "carla1": add_order(db, users["carla"], board, 4, ship_last="Geheim"),
        "anna2": add_order(db, users["anna"], board, 5, status="in_production"),
        "anna_old": add_order(db, users["anna"], board, 1, status="shipped"),
        "gone1": add_order(db, users["gone"], board, 1, status="shipped", ship_last="Alt"),
        "storno": add_order(db, users["ben"], board, 6, status="cancelled", ship_last="Holz"),
    }
    job = ProductionJob(order_id=orders["anna1"].id, status="ready", package_path="production/LF-anna1.zip")
    job.files.append(ProductionFile(file_path="production/anna1-1.svg", file_format="svg", sheet_number=1))
    db.add(job)
    db.add(ProductionJob(order_id=orders["anna2"].id, status="pending"))
    db.commit()
    ids = {"users": {k: u.id for k, u in users.items()}, "orders": {k: o.id for k, o in orders.items()},
           "image": image.id, "file": job.files[0].id}
    db.close()
    return ids


def group_of(result, user_id):
    return next(group for group in result["groups"] if group["customer_id"] == user_id)


# --------------------------------------------------------------------------- Kriterium 1 + 2


def test_open_orders_grouped_and_chronological(session_factory, data):
    db = session_factory()
    result = overview_service.list_orders(db)
    u, o = data["users"], data["orders"]
    # Gruppen in der Reihenfolge ihrer ältesten offenen Bestellung: Ben (2.12.), Anna (3.12.), Carla (4.12.)
    assert [g["customer_id"] for g in result["groups"]] == [u["ben"], u["anna"], u["carla"]]
    anna = group_of(result, u["anna"])
    assert anna["name"] == "Anna Muster"
    assert anna["customer_number"] == f"K-{u['anna']:06d}"
    assert anna["order_count"] == 2
    assert [order["id"] for order in anna["orders"]] == [o["anna1"], o["anna2"]]  # älteste zuerst


def test_counts_and_filters(session_factory, data):
    db = session_factory()
    assert overview_service.list_orders(db)["counts"] == {"open": 4, "shipped": 2, "cancelled": 1, "all": 7}
    shipped = overview_service.list_orders(db, "shipped")
    assert sorted(o["id"] for g in shipped["groups"] for o in g["orders"]) == sorted(
        [data["orders"]["anna_old"], data["orders"]["gone1"]])
    everything = overview_service.list_orders(db, "all")
    assert sum(g["order_count"] for g in everything["groups"]) == 7
    assert group_of(everything, data["users"]["anna"])["order_count"] == 3


# --------------------------------------------------------------------------- Kriterium 3


def test_details_have_items_and_shipping_address(session_factory, data):
    db = session_factory()
    anna = group_of(overview_service.list_orders(db), data["users"]["anna"])
    order = anna["orders"][0]
    assert order["order_number"] == f"LF-{data['orders']['anna1']:06d}"
    assert (order["status_label"], order["payment_label"], order["item_count"]) == ("bezahlt", "PayPal", 1)
    item = order["items"][0]
    assert (item["name"], item["quantity"], item["line_total_cent"]) == ("Holzbrett mit deinem Foto", 1, 2990)
    assert item["image_url"] == f"/api/employee/orders/{order['id']}/items/{item['id']}/image"
    assert order["shipping"].street == "Musterstraße 12a" and order["shipping"].salutation == "Frau"
    assert order["billing_same_as_shipping"] is True
    assert anna["orders"][1]["items"][0]["image_url"] is None  # ohne Kundenbild


# --------------------------------------------------------------------------- Kriterium 4


def test_production_links(session_factory, data):
    db = session_factory()
    anna = group_of(overview_service.list_orders(db), data["users"]["anna"])
    ready, pending = anna["orders"][0]["production"], anna["orders"][1]["production"]
    assert ready["status_label"] == "Dateien bereit"
    assert ready["files"] == [{"id": data["file"], "label": "SVG · Platte 1",
                               "url": f"/api/employee/orders/{data['orders']['anna1']}/production-files/{data['file']}"}]
    assert ready["package_url"] == f"/api/employee/orders/{data['orders']['anna1']}/production-package"
    assert (pending["files"], pending["package_url"]) == ([], None)
    ben = group_of(overview_service.list_orders(db), data["users"]["ben"])
    assert ben["orders"][0]["production"] is None  # noch nicht bezahlt: kein Auftrag


def test_production_downloads(session_factory, data):
    db = session_factory()
    storage.save_file("production/anna1-1.svg", b"<svg/>")
    storage.save_file("production/LF-anna1.zip", b"PK-zip")
    order_id = data["orders"]["anna1"]
    content, content_type, name = overview_service.production_file(db, order_id, data["file"])
    assert (content, content_type, name) == (b"<svg/>", "image/svg+xml", f"LF-{order_id:06d}-platte-1.svg")
    content, _, name = overview_service.production_package(db, order_id)
    assert (content, name) == (b"PK-zip", f"LF-{order_id:06d}-produktionspaket.zip")


def test_missing_production_files_are_404(session_factory, data):
    db = session_factory()
    with pytest.raises(overview_service.FileNotFoundForOrderError):  # Datei noch nicht im Speicher
        overview_service.production_file(db, data["orders"]["anna1"], data["file"])
    with pytest.raises(overview_service.FileNotFoundForOrderError):  # Datei gehört zu anderer Bestellung
        overview_service.production_file(db, data["orders"]["anna2"], data["file"])
    with pytest.raises(overview_service.FileNotFoundForOrderError):  # Auftrag ohne Paket
        overview_service.production_package(db, data["orders"]["anna2"])


def test_item_image_uses_chosen_variant(session_factory, data):
    db = session_factory()
    storage.save_file("customer-images/a-frei.png", b"frei")
    anna = group_of(overview_service.list_orders(db), data["users"]["anna"])
    order = anna["orders"][0]
    content, content_type = overview_service.item_image(db, order["id"], order["items"][0]["id"])
    assert (content, content_type) == (b"frei", "image/png")
    with pytest.raises(overview_service.FileNotFoundForOrderError):
        overview_service.item_image(db, anna["orders"][1]["id"], anna["orders"][1]["items"][0]["id"])


# --------------------------------------------------------------------------- Kriterium 5


def test_deleted_accounts_are_marked_without_account_name(session_factory, data):
    db = session_factory()
    carla = group_of(overview_service.list_orders(db), data["users"]["carla"])
    assert (carla["name"], carla["account_deleted"]) == ("Gelöschter Kunde", True)
    # offene Bestellung: Lieferadresse aus der Bestellung wird für den Versand noch gebraucht
    assert carla["orders"][0]["shipping"].last_name == "Geheim"
    assert carla["orders"][0]["address_hidden"] is False
    anna = group_of(overview_service.list_orders(db), data["users"]["anna"])
    assert anna["account_deleted"] is False


def test_finished_orders_of_deleted_accounts_hide_the_address(session_factory, data):
    db = session_factory()
    gone = group_of(overview_service.list_orders(db, "shipped"), data["users"]["gone"])
    assert (gone["name"], gone["account_deleted"]) == ("Gelöschter Kunde", True)
    order = gone["orders"][0]
    assert (order["shipping"], order["billing"], order["address_hidden"]) == (None, None, True)
    assert order["items"][0]["name"] == "Holzbrett mit deinem Foto"  # Artikel bleiben sichtbar


# --------------------------------------------------------------------------- HTTP


httpx = pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")


@pytest.fixture
def client(session_factory, data):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.accounts.router import router as accounts_router
    from app.database import get_db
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
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_without_login_401(client):
    assert client.get("/api/employee/orders").status_code == 401


def test_customer_gets_403(client, data):
    login(client, "anna@example.de")
    assert client.get("/api/employee/orders").status_code == 403
    order_id = data["orders"]["anna1"]
    assert client.get(f"/api/employee/orders/{order_id}/production-package").status_code == 403


@pytest.mark.parametrize("email", ["mia@example.de", "admin@example.de"])
def test_employee_and_admin_see_the_overview(client, data, email):
    login(client, email)
    response = client.get("/api/employee/orders", params={"status": "all"})
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["all"] == 7
    assert any(group["account_deleted"] for group in body["groups"])


def test_download_endpoints(client, data):
    storage.save_file("production/anna1-1.svg", b"<svg/>")
    login(client, "mia@example.de")
    order_id = data["orders"]["anna1"]
    response = client.get(f"/api/employee/orders/{order_id}/production-files/{data['file']}")
    assert response.status_code == 200
    assert response.content == b"<svg/>"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "private, no-store"
    missing = client.get(f"/api/employee/orders/{order_id}/production-package")
    assert missing.status_code == 404
    assert missing.json()["detail"] == overview_service.MSG_FILE_NOT_FOUND
    assert client.get("/api/employee/orders/9999/production-package").status_code == 404
