"""Tests für das Kontaktformular (USxx): app/contact/service.py und POST /api/contact."""

import re

import pytest

from app.accounts.models import User
from app.contact import service


@pytest.fixture
def sent(monkeypatch):
    """Fängt alle E-Mails ab, statt sie zu verschicken."""
    mails = []
    monkeypatch.setattr(service.mail, "send_mail", lambda to, subject, body: mails.append((to, subject, body)) or False)
    return mails


@pytest.fixture(autouse=True)
def fresh_limiter(monkeypatch):
    """Jeder Test bekommt eine leere Bremse."""
    monkeypatch.setattr(service, "limiter", service.RateLimiter())


def form(**changes) -> dict:
    data = {"name": "Ben Holz", "email": "ben@example.de", "subject": "Frage zum Motiv",
            "message": "Kann ich auch ein Foto im Hochformat nehmen?", "consent": True, "website": ""}
    data.update(changes)
    return data


def anna() -> User:
    return User(id=7, email="anna@example.de", password_hash="x", first_name="Anna", last_name="Muster")


# --------------------------------------------------------------------------- Normalfall


def test_guest_message_is_mailed_to_the_team(sent):
    text = service.send_contact_message(None, form(), "1.2.3.4")
    assert text == service.MSG_SENT
    [(to, subject, body)] = sent
    assert to == service.CONTACT_RECIPIENT == "laserflow.67@gmail.com"
    assert subject == "Kontaktanfrage: Frage zum Motiv"
    for part in ["Ben Holz", "ben@example.de", "Hochformat", "Antworten bitte direkt an ben@example.de"]:
        assert part in body


def test_logged_in_user_data_comes_from_the_account(sent):
    """Angemeldet: Name und E-Mail aus dem Konto, Formularwerte werden ignoriert."""
    service.send_contact_message(anna(), form(name="", email="falsch"), "1.2.3.4")
    body = sent[0][2]
    assert "Anna Muster" in body
    assert "anna@example.de (angemeldeter Kunde)" in body
    assert "falsch" not in body


def test_subject_is_optional(sent):
    service.send_contact_message(None, form(subject=""), "1.2.3.4")
    assert sent[0][1] == "Kontaktanfrage von Ben Holz"


# --------------------------------------------------------------------------- Prüfungen


def test_guest_needs_name_and_email(sent):
    with pytest.raises(service.ContactFieldError) as caught:
        service.send_contact_message(None, form(name="", email=""), "1.2.3.4")
    assert caught.value.errors == {"name": service.MSG_REQUIRED, "email": service.MSG_REQUIRED}
    assert sent == []


def test_invalid_email_and_name(sent):
    with pytest.raises(service.ContactFieldError) as caught:
        service.send_contact_message(None, form(name="B4", email="ben@"), "1.2.3.4")
    assert set(caught.value.errors) == {"name", "email"}


@pytest.mark.parametrize("text", ["", "kurz", "x" * (service.MESSAGE_MAX + 1)])
def test_message_length(sent, text):
    with pytest.raises(service.ContactFieldError) as caught:
        service.send_contact_message(None, form(message=text), "1.2.3.4")
    assert "message" in caught.value.errors


def test_consent_is_required(sent):
    with pytest.raises(service.ContactFieldError) as caught:
        service.send_contact_message(anna(), form(consent=False), "1.2.3.4")
    assert caught.value.errors == {"consent": service.MSG_CONSENT}


def test_subject_too_long(sent):
    with pytest.raises(service.ContactFieldError) as caught:
        service.send_contact_message(None, form(subject="x" * 121), "1.2.3.4")
    assert caught.value.errors == {"subject": service.MSG_SUBJECT_LENGTH}


def test_field_errors_have_the_frontend_format():
    error = service.ContactFieldError({"email": "falsch"})
    assert error.detail == [{"loc": ["body", "email"], "msg": "falsch"}]
    assert error.status_code == 422


# --------------------------------------------------------------------------- Missbrauch


def test_honeypot_is_silently_dropped(sent):
    assert service.send_contact_message(None, form(website="http://spam"), "1.2.3.4") == service.MSG_SENT
    assert sent == []


def test_at_most_five_messages_per_sender(sent):
    for _ in range(service.MAX_MESSAGES):
        service.send_contact_message(None, form(), "1.2.3.4")
    with pytest.raises(service.TooManyMessagesError) as caught:
        service.send_contact_message(None, form(), "1.2.3.4")
    assert caught.value.status_code == 429
    service.send_contact_message(None, form(), "5.6.7.8")  # andere IP darf weiter
    assert len(sent) == service.MAX_MESSAGES + 1


def test_limit_is_per_account_when_logged_in(sent):
    for _ in range(service.MAX_MESSAGES):
        service.send_contact_message(anna(), form(), "1.2.3.4")
    with pytest.raises(service.TooManyMessagesError):
        service.send_contact_message(anna(), form(), "9.9.9.9")  # neue IP hilft nicht


def test_limit_window_expires():
    now = [0.0]
    limiter = service.RateLimiter(limit=2, window=600, clock=lambda: now[0])
    assert limiter.allow("a") and limiter.allow("a")
    assert not limiter.allow("a")
    now[0] = 601
    assert limiter.allow("a")


# --------------------------------------------------------------------------- HTTP


httpx = pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")


@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.accounts import service as accounts_service
    from app.accounts.router import router as auth_router
    from app.contact.router import router as contact_router
    from app.database import get_db, init_db

    auth_mails = []
    monkeypatch.setattr(accounts_service, "send_mail", lambda to, subject, body: auth_mails.append(body))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    testing_session = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(contact_router)
    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    test_client.auth_mails = auth_mails
    yield test_client
    engine.dispose()


def test_post_contact_without_login(client, sent):
    response = client.post("/api/contact", json=form())
    assert response.status_code == 200
    assert response.json() == {"message": service.MSG_SENT}
    assert len(sent) == 1


def test_post_contact_422_per_field(client, sent):
    response = client.post("/api/contact", json={})
    assert response.status_code == 422
    fields = {item["loc"][-1] for item in response.json()["detail"]}
    assert fields == {"name", "email", "message", "consent"}


def test_post_contact_logged_in_uses_account(client, sent):
    client.post("/api/auth/register", json={
        "email": "anna@example.de", "password": "geheim123", "first_name": "Anna", "last_name": "Muster",
        "street": "Musterstraße", "house_number": "12", "postal_code": "12345", "city": "Musterstadt"})
    code = re.search(r"Bestätigungscode lautet: (\d{4})", client.auth_mails[-1]).group(1)
    client.post("/api/auth/verify", json={"email": "anna@example.de", "code": code})
    response = client.post("/api/contact", json=form(name="", email=""))
    assert response.status_code == 200
    assert "anna@example.de (angemeldeter Kunde)" in sent[0][2]
