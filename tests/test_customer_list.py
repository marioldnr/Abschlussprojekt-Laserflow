"""Tests für die Kundenliste der Mitarbeiter (USxx): customer_service.py und customer_router.py.

Akzeptanzkriterien:
    1. Alle registrierten Kunden, Suche und Filter, Stammdaten per Klick.
    2. Gelöschte Konten bleiben anonymisiert in der Liste, markiert als "Konto gelöscht".
    3. Nur für Mitarbeiter und Admins.
"""

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.accounts import customer_service
from app.accounts.models import Address, User
from app.accounts.service import hash_password
from app.database import init_db
from app.orders.models import Order

PASSWORD = "geheim123"


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


def add_user(db, email, role="customer", first="Anna", last="Muster", city="Nürnberg", postal="90402",
             verified=True, active=True, anonymized=False, created=None):
    user = User(email=email, password_hash=hash_password(PASSWORD), role=role, first_name=first, last_name=last,
                salutation="frau", is_verified=verified, is_active=active,
                anonymized_at=datetime(2026, 12, 1) if anonymized else None,
                created_at=created or datetime(2026, 11, 1))
    if city:
        user.addresses.append(Address(type="shipping", street="Musterstraße 12a", postal_code=postal, city=city))
    db.add(user)
    db.commit()
    return user


def add_order(db, user, status="ordered", total=4980):
    order = Order(user_id=user.id, status=status, total_cent=total, payment_method="paypal",
                  ship_first_name="Anna", ship_last_name="Muster", ship_street="Musterstraße 12a",
                  ship_postal_code="90402", ship_city="Nürnberg",
                  bill_first_name="Anna", bill_last_name="Muster", bill_street="Musterstraße 12a",
                  bill_postal_code="90402", bill_city="Nürnberg")
    db.add(order)
    db.commit()
    return order


@pytest.fixture
def people(session_factory):
    """Zwei Mitarbeiter, vier Kunden (aktiv, unbestätigt, gelöscht, gelöscht mit laufender Bestellung)."""
    db = session_factory()
    data = {
        "admin": add_user(db, "admin@example.de", role="admin", first="Ada", last="Admin", city=None),
        "mia": add_user(db, "mia@example.de", role="employee", first="Mia", last="Mitarbeiter", city=None),
        "anna": add_user(db, "anna@example.de", created=datetime(2026, 11, 3)),
        "ben": add_user(db, "ben@example.de", first="Ben", last="Holz", city="Fürth", postal="90762",
                        verified=False, created=datetime(2026, 11, 4)),
        "gone": add_user(db, "geloescht-5@anonymisiert.invalid", first=None, last=None, city=None, active=False,
                         anonymized=True, created=datetime(2026, 11, 2)),
        # Konto gelöscht, Anonymisierung steht wegen laufender Bestellung noch aus: Daten noch in der DB
        "carla": add_user(db, "carla@example.de", first="Carla", last="Geheim", city="Erlangen", postal="91052",
                          active=False, created=datetime(2026, 11, 5)),
    }
    add_order(db, data["anna"])
    add_order(db, data["anna"], status="shipped", total=1490)
    add_order(db, data["carla"])
    ids = {key: user.id for key, user in data.items()}
    db.close()
    return ids


# --------------------------------------------------------------------------- Service: Liste


def test_list_contains_all_customers_but_no_staff(session_factory, people):
    db = session_factory()
    result = customer_service.list_customers(db)
    emails = [row["email"] for row in result["customers"]]
    assert "admin@example.de" not in emails and "mia@example.de" not in emails
    assert len(result["customers"]) == 4
    assert result["counts"] == {"all": 4, "active": 1, "unverified": 1, "deleted": 2}


def test_newest_customer_first_and_order_count(session_factory, people):
    db = session_factory()
    rows = customer_service.list_customers(db)["customers"]
    assert [row["id"] for row in rows] == [people["carla"], people["ben"], people["anna"], people["gone"]]
    anna = next(row for row in rows if row["id"] == people["anna"])
    assert anna["order_count"] == 2
    assert anna["customer_number"] == f"K-{people['anna']:06d}"
    assert (anna["name"], anna["city"], anna["status_label"]) == ("Anna Muster", "Nürnberg", "Aktiv")


@pytest.mark.parametrize(("search", "expected"), [
    ("anna", ["anna"]),            # Vorname
    ("HOLZ", ["ben"]),             # Nachname, Groß/klein egal
    ("ben@example", ["ben"]),      # E-Mail
    ("90762", ["ben"]),            # PLZ
    ("nürnberg", ["anna"]),        # Ort
    ("Anna Muster", ["anna"]),     # ganzer Name
    ("xyz", []),
])
def test_search(session_factory, people, search, expected):
    db = session_factory()
    rows = customer_service.list_customers(db, search=search)["customers"]
    assert [row["id"] for row in rows] == [people[key] for key in expected]


def test_search_by_customer_number(session_factory, people):
    db = session_factory()
    # mit "K" davor: genau dieser Kunde
    for text in (f"K-{people['ben']:06d}", f"k{people['ben']}"):
        assert [row["id"] for row in customer_service.list_customers(db, search=text)["customers"]] == [people["ben"]]
    # nur die Zahl: Ben ist dabei, dazu ggf. Kunden, deren PLZ die Ziffer enthält (z. B. 90402)
    ids = [row["id"] for row in customer_service.list_customers(db, search=str(people["ben"]))["customers"]]
    assert people["ben"] in ids


@pytest.mark.parametrize(("status", "expected"), [
    ("active", ["anna"]), ("unverified", ["ben"]), ("deleted", ["carla", "gone"]), ("", ["carla", "ben", "anna", "gone"]),
])
def test_status_filter(session_factory, people, status, expected):
    db = session_factory()
    rows = customer_service.list_customers(db, status=status)["customers"]
    assert [row["id"] for row in rows] == [people[key] for key in expected]


# --------------------------------------------------------------------------- Gelöschte Konten


def test_deleted_accounts_show_no_personal_data(session_factory, people):
    """Auch Carla (gelöscht, Anonymisierung steht noch aus) erscheint ohne Name, E-Mail und Ort."""
    db = session_factory()
    rows = {row["id"]: row for row in customer_service.list_customers(db)["customers"]}
    for key in ("gone", "carla"):
        row = rows[people[key]]
        assert row["status"] == "deleted"
        assert row["status_label"] == "Konto gelöscht"
        assert row["name"] == "Gelöschter Kunde"
        assert (row["email"], row["city"], row["postal_code"]) == (None, None, None)


def test_deleted_accounts_are_not_found_by_old_name(session_factory, people):
    """Sonst ließe sich über die Suche herausfinden, wer ein gelöschtes Konto hatte."""
    db = session_factory()
    for text in ("Carla", "Geheim", "carla@example.de", "Erlangen"):
        assert customer_service.list_customers(db, search=text)["customers"] == []
    rows = customer_service.list_customers(db, search=f"K-{people['carla']:06d}")["customers"]
    assert [row["id"] for row in rows] == [people["carla"]]


def test_deleted_detail_has_orders_but_no_personal_data(session_factory, people):
    db = session_factory()
    detail = customer_service.get_customer(db, people["carla"])
    assert detail["status_label"] == "Konto gelöscht"
    for field in ("salutation", "first_name", "last_name", "email", "street", "postal_code", "city"):
        assert detail[field] is None
    assert len(detail["orders"]) == 1  # Bestellung bleibt zuordenbar


# --------------------------------------------------------------------------- Service: Detail


def test_detail_has_master_data_and_orders_newest_first(session_factory, people):
    db = session_factory()
    detail = customer_service.get_customer(db, people["anna"])
    assert (detail["salutation"], detail["first_name"], detail["last_name"]) == ("Frau", "Anna", "Muster")
    assert (detail["email"], detail["street"], detail["postal_code"], detail["city"]) == (
        "anna@example.de", "Musterstraße 12a", "90402", "Nürnberg")
    assert [order["total_cent"] for order in detail["orders"]] in ([1490, 4980], [4980, 1490])
    assert all(order["order_number"].startswith("LF-") for order in detail["orders"])


@pytest.mark.parametrize("key", ["admin", "mia"])
def test_detail_of_staff_is_404(session_factory, people, key):
    db = session_factory()
    with pytest.raises(customer_service.CustomerNotFoundError):
        customer_service.get_customer(db, people[key])
    with pytest.raises(customer_service.CustomerNotFoundError):
        customer_service.get_customer(db, 9999)


def test_parse_customer_number():
    assert customer_service.parse_customer_number("K-000042") == 42
    assert customer_service.parse_customer_number(" k42 ") == 42
    assert customer_service.parse_customer_number("42") == 42
    assert customer_service.parse_customer_number("Anna") is None


# --------------------------------------------------------------------------- HTTP: Zugriff


httpx = pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")


@pytest.fixture
def client(session_factory, people):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.accounts.customer_router import router as customer_router
    from app.accounts.router import router as accounts_router
    from app.database import get_db

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    app.include_router(accounts_router)
    app.include_router(customer_router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_without_login_401(client):
    assert client.get("/api/employee/customers").status_code == 401


def test_customer_gets_403(client):
    login(client, "anna@example.de")
    assert client.get("/api/employee/customers").status_code == 403
    assert client.get("/api/employee/customers/1").status_code == 403


@pytest.mark.parametrize("email", ["mia@example.de", "admin@example.de"])
def test_employee_and_admin_see_the_list(client, people, email):
    login(client, email)
    response = client.get("/api/employee/customers", params={"suche": "holz", "status": "unverified"})
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["customers"]] == [people["ben"]]
    detail = client.get(f"/api/employee/customers/{people['anna']}")
    assert detail.status_code == 200
    assert detail.json()["email"] == "anna@example.de"
    assert "password_hash" not in detail.json()


def test_unknown_customer_404(client):
    login(client, "mia@example.de")
    response = client.get("/api/employee/customers/9999")
    assert response.status_code == 404
    assert response.json()["detail"] == customer_service.MSG_CUSTOMER_NOT_FOUND
