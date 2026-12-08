"""Logik des Kontaktformulars (USxx).

Ablauf von send_contact_message():
    1. Absender bestimmen: angemeldet → Name und E-Mail aus dem Konto, sonst aus dem Formular.
    2. Eingaben prüfen (gleiche Regeln wie bei der Registrierung für Name und E-Mail).
    3. Missbrauch bremsen: höchstens MAX_MESSAGES Nachrichten in WINDOW pro Absender
       (Konto, sonst IP-Adresse). Ein ausgefülltes Honeypot-Feld wird still verworfen.
    4. E-Mail über app/mail.py an CONTACT_RECIPIENT schicken. Ohne Zugangsdaten in der .env
       erscheint sie im Terminal (wie alle anderen E-Mails).

Gespeichert wird nichts in der Datenbank: Die Nachricht steht nur in der E-Mail.
"""

import threading
import time
from collections import defaultdict, deque

from app import mail
from app.accounts.models import User
from app.accounts.validation import check_email, check_name

# Postfach des Teams (dasselbe Konto, über das der Mailserver sendet, siehe CLAUDE.md)
CONTACT_RECIPIENT = "laserflow.67@gmail.com"

MESSAGE_MIN = 10
MESSAGE_MAX = 2000
SUBJECT_MAX = 120

# Höchstens 5 Nachrichten in 10 Minuten pro Absender (Akzeptanzkriterium 8)
MAX_MESSAGES = 5
WINDOW_SECONDS = 10 * 60

MSG_REQUIRED = "Bitte fülle dieses Feld aus."
MSG_MESSAGE_LENGTH = f"Bitte schreib zwischen {MESSAGE_MIN} und {MESSAGE_MAX} Zeichen."
MSG_SUBJECT_LENGTH = f"Der Betreff darf höchstens {SUBJECT_MAX} Zeichen lang sein."
MSG_CONSENT = "Bitte bestätige den Hinweis zur Datenverarbeitung."
MSG_TOO_MANY = "Du hast gerade viele Nachrichten geschickt. Bitte versuch es in ein paar Minuten noch einmal."
MSG_SENT = "Danke, deine Nachricht ist angekommen. Wir melden uns so bald wie möglich."


# --------------------------------------------------------------------------- Fehler


class ContactError(Exception):
    """Basis für erwartete Fehler. ``status_code`` gibt der Router weiter."""

    status_code = 400

    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


class ContactFieldError(ContactError):
    """Eingaben ungültig (422), Format wie bei Kasse und "Mein Konto": [{"loc": [...], "msg": ...}]."""

    status_code = 422

    def __init__(self, errors: dict[str, str]):
        super().__init__([{"loc": ["body", field], "msg": message} for field, message in errors.items()])
        self.errors = errors


class TooManyMessagesError(ContactError):
    """Zu viele Nachrichten in kurzer Zeit (429)."""

    status_code = 429

    def __init__(self):
        super().__init__(MSG_TOO_MANY)


# --------------------------------------------------------------------------- Bremse


class RateLimiter:
    """Merkt sich pro Absender die Zeitpunkte der letzten Nachrichten (nur im Arbeitsspeicher).

    Nach einem Neustart des Servers ist die Liste leer. Für ein Schulprojekt reicht das.
    """

    def __init__(self, limit: int = MAX_MESSAGES, window: float = WINDOW_SECONDS, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._sent: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """True und Zeitpunkt merken, wenn der Absender noch senden darf."""
        now = self.clock()
        with self._lock:
            times = self._sent[key]
            while times and now - times[0] >= self.window:
                times.popleft()
            if len(times) >= self.limit:
                return False
            times.append(now)
            return True


limiter = RateLimiter()


# --------------------------------------------------------------------------- Prüfen und senden


def sender_of(user: User | None, data: dict) -> tuple[str, str]:
    """Name und E-Mail des Absenders: aus dem Konto, wenn angemeldet, sonst aus dem Formular."""
    if user is not None:
        name = " ".join(part for part in (user.first_name, user.last_name) if part) or user.email
        return name, user.email
    return (data.get("name") or "").strip(), (data.get("email") or "").strip()


def validate_contact(data: dict, logged_in: bool) -> dict[str, str]:
    """Prüft das Formular.

    Returns:
        Feldname → Meldung, leer wenn alles gültig ist. Name und E-Mail nur ohne Anmeldung.
    """
    errors = {}
    if not logged_in:
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip()
        if not name:
            errors["name"] = MSG_REQUIRED
        elif message := check_name(name):
            errors["name"] = message
        if not email:
            errors["email"] = MSG_REQUIRED
        elif message := check_email(email):
            errors["email"] = message
    if len((data.get("subject") or "").strip()) > SUBJECT_MAX:
        errors["subject"] = MSG_SUBJECT_LENGTH
    text = (data.get("message") or "").strip()
    if not text:
        errors["message"] = MSG_REQUIRED
    elif not MESSAGE_MIN <= len(text) <= MESSAGE_MAX:
        errors["message"] = MSG_MESSAGE_LENGTH
    if not data.get("consent"):
        errors["consent"] = MSG_CONSENT
    return errors


def build_mail(name: str, email: str, subject: str, message: str, logged_in: bool) -> tuple[str, str]:
    """Betreff und Text der E-Mail an das Team."""
    title = f"Kontaktanfrage: {subject}" if subject else f"Kontaktanfrage von {name}"
    body = (
        "Neue Nachricht über das Kontaktformular auf LaserFlow\n"
        "----------------------------------------------------\n"
        f"Name:    {name}\n"
        f"E-Mail:  {email}{' (angemeldeter Kunde)' if logged_in else ''}\n"
        f"Betreff: {subject or '–'}\n\n"
        f"{message}\n\n"
        "----------------------------------------------------\n"
        f"Antworten bitte direkt an {email}.\n"
    )
    return title, body


def send_contact_message(user: User | None, data: dict, client_key: str) -> str:
    """Prüft und verschickt eine Kontaktnachricht.

    Args:
        user: angemeldetes Konto oder None.
        data: Eingaben wie ContactRequest.model_dump().
        client_key: Kennung für die Bremse ohne Anmeldung (IP-Adresse).

    Returns:
        Bestätigungstext für das Formular.

    Raises:
        ContactFieldError: Eingaben ungültig (422).
        TooManyMessagesError: zu viele Nachrichten in kurzer Zeit (429).
    """
    logged_in = user is not None
    errors = validate_contact(data, logged_in)
    if errors:
        raise ContactFieldError(errors)

    # Honeypot ausgefüllt: so tun, als wäre alles gut, aber nichts senden
    if (data.get("website") or "").strip():
        return MSG_SENT

    key = f"user:{user.id}" if logged_in else f"ip:{client_key}"
    if not limiter.allow(key):
        raise TooManyMessagesError()

    name, email = sender_of(user, data)
    title, body = build_mail(name, email, (data.get("subject") or "").strip(), data["message"].strip(), logged_in)
    mail.send_mail(CONTACT_RECIPIENT, title, body)
    return MSG_SENT
