"""Bestellstatus ändern (US12): Mitarbeiter setzen den Status, Kunden werden per E-Mail informiert.

Akzeptanzkriterien und Umsetzung:
    1. Status "eingegangen" → "in Bearbeitung" → "Fertig" → "versendet".
       "eingegangen" (``ordered``) setzt der Bestellabschluss (order_service.create_order),
       die weiteren setzt der Mitarbeiter hier.
    2. "in Bearbeitung" (``in_production``): E-Mail "deine Bestellung wird bearbeitet".
    3. "versendet" (``shipped``): E-Mail "deine Bestellung wurde versendet".
    4. "eingegangen" und "Fertig" (``finished``): keine E-Mail.
    5. Der Status steht in der Bestellhistorie des Kunden (history_service.STATUS_DISPLAY).
    Zusatz (Wunsch Sita, 15.12.2026): Stornieren.
        - Mitarbeiter und Admins: solange die Bestellung nicht versendet ist (change_status).
        - Kunden: nur die eigene und nur solange sie "eingegangen" ist, also bevor die Gravur
          begonnen hat (cancel_by_customer). Danach über das Kontaktformular.
        - Status ändern (alles außer Stornieren) dürfen nur Mitarbeiter und Admins.
        In beiden Fällen bekommt der Kunde eine E-Mail.
        Mitarbeiter können einen Grund eintippen (optional, höchstens 500 Zeichen). Er steht in
        der E-Mail, wird aber nicht gespeichert (keine Migration).

Entscheidungen (Sita, 15.12.2026):
    - Der Status geht nur vorwärts. Ein Schritt darf übersprungen werden (z. B. direkt
      "versendet"); dann geht nur die E-Mail des neuen Status raus.
    - E-Mails knapp, ohne Adresse und Preise (Entscheidung vom 20.10.2026), Du-Form.
    - Schlägt der Mailversand fehl, bleibt der neue Status trotzdem gespeichert. Der
      Mitarbeiter sieht in der Antwort, ob die E-Mail wirklich rausging.
    - Konto anonymisiert (gelöscht und abgeschlossen): keine E-Mail, die Adresse gibt es nicht mehr.
    - Nach "versendet" oder "storniert" wird ein gelöschtes Konto anonymisiert, sobald nichts
      mehr offen ist (account_service.anonymize_if_possible, US10).
    - Stornieren ist endgültig. Die Bezahlung ist nur simuliert, eine Erstattung gibt es deshalb nicht.
"""

from sqlalchemy.orm import Session

from app.accounts import account_service
from app.accounts.models import User
from app.mail import send_mail
from app.orders import order_service
from app.orders.models import Order

STATUS_ORDERED = "ordered"
STATUS_IN_PROGRESS = "in_production"
STATUS_FINISHED = "finished"
STATUS_SHIPPED = "shipped"
STATUS_CANCELLED = "cancelled"

# Reihenfolge der Status. "paid" stammt aus älteren Daten und zählt wie "eingegangen".
FLOW = (STATUS_ORDERED, STATUS_IN_PROGRESS, STATUS_FINISHED, STATUS_SHIPPED)
LEGACY_RANK = {"paid": 0}
# Status, die ein Mitarbeiter setzen darf
SETTABLE = (STATUS_IN_PROGRESS, STATUS_FINISHED, STATUS_SHIPPED, STATUS_CANCELLED)
# Status mit E-Mail an den Kunden
MAIL_STATUSES = (STATUS_IN_PROGRESS, STATUS_SHIPPED, STATUS_CANCELLED)
# Danach ist die Bestellung abgeschlossen; ein gelöschtes Konto kann anonymisiert werden
CLOSING_STATUSES = (STATUS_SHIPPED, STATUS_CANCELLED)

MSG_INVALID_STATUS = "Diesen Status gibt es nicht."
MSG_NOT_FORWARD = "Der Status kann nur vorwärts geändert werden."
MSG_CLOSED = "Diese Bestellung ist abgeschlossen. Ihr Status lässt sich nicht mehr ändern."
MSG_CUSTOMER_TOO_LATE = (
    "Diese Bestellung wird schon bearbeitet und lässt sich nicht mehr stornieren. "
    "Schreib uns bitte über das Kontaktformular im Impressum."
)
MSG_REASON_TOO_LONG = "Der Grund darf höchstens 500 Zeichen lang sein."
MAX_REASON_LENGTH = 500
# Bis hierhin darf der Kunde selbst stornieren ("paid" = alte Daten, zählt wie "eingegangen")
CUSTOMER_CANCELLABLE = (STATUS_ORDERED, "paid")

SUBJECTS = {
    STATUS_IN_PROGRESS: "Deine LaserFlow-Bestellung {number} wird bearbeitet",
    STATUS_SHIPPED: "Deine LaserFlow-Bestellung {number} ist unterwegs",
    STATUS_CANCELLED: "Deine LaserFlow-Bestellung {number} wurde storniert",
}
BODIES = {
    STATUS_IN_PROGRESS: (
        "Hallo{name},\n\n"
        "gute Nachrichten: Wir haben mit deiner Bestellung {number} begonnen und bereiten jetzt "
        "deine Gravur vor.\n\n"
        "Den aktuellen Stand siehst du jederzeit in deinem Konto unter „Meine Bestellungen“.\n\n"
        "Viele Grüße\nDein LaserFlow-Team"
    ),
    STATUS_SHIPPED: (
        "Hallo{name},\n\n"
        "deine Bestellung {number} ist fertig und wurde heute versendet.\n\n"
        "Den aktuellen Stand siehst du jederzeit in deinem Konto unter „Meine Bestellungen“.\n\n"
        "Viele Grüße\nDein LaserFlow-Team"
    ),
    STATUS_CANCELLED: (
        "Hallo{name},\n\n"
        "deine Bestellung {number} wurde storniert und wird nicht ausgeliefert.\n\n"
        "{reason}"
        "Wenn du Fragen dazu hast, schreib uns einfach über das Kontaktformular im Impressum.\n\n"
        "Viele Grüße\nDein LaserFlow-Team"
    ),
}


class StatusError(order_service.OrderError):
    """Status ungültig oder nicht erlaubt (400)."""


def rank(status: str) -> int:
    """Position in FLOW; -1 für "storniert" und unbekannte Werte."""
    if status in LEGACY_RANK:
        return LEGACY_RANK[status]
    return FLOW.index(status) if status in FLOW else -1


def next_statuses(status: str) -> list[str]:
    """Status, auf die ein Mitarbeiter von hier aus wechseln darf (leer = abgeschlossen).

    Vorwärts im Ablauf, dazu "storniert", solange die Bestellung nicht versendet ist.
    """
    current = rank(status)
    if current < 0 or status == STATUS_SHIPPED:
        return []
    return [value for value in FLOW if rank(value) > current and value in SETTABLE] + [STATUS_CANCELLED]


def mail_text(order: Order, user: User, status: str, reason: str = "") -> tuple[str, str]:
    """Betreff und Text der E-Mail zu einem neuen Status. ``reason`` nur bei der Stornierung."""
    number = order_service.order_number(order)
    name = f" {user.first_name}" if user.first_name else ""
    reason_text = f"Grund: {reason}\n\n" if reason else ""
    body = BODIES[status].format(number=number, name=name, reason=reason_text)
    return SUBJECTS[status].format(number=number), body


def clean_reason(reason: str | None) -> str:
    """Grund ohne überflüssige Leerzeichen; zu lang → StatusError."""
    text = " ".join((reason or "").split())
    if len(text) > MAX_REASON_LENGTH:
        raise StatusError(MSG_REASON_TOO_LONG)
    return text


def _can_mail(user: User | None) -> bool:
    return user is not None and user.anonymized_at is None and bool(user.email)


def change_status(db: Session, order_id: int, new_status: str, reason: str | None = None) -> dict:
    """Setzt den Status einer Bestellung und informiert den Kunden, wo vorgesehen.

    ``reason``: Grund der Stornierung (nur bei "cancelled", optional), kommt in die E-Mail.

    Returns:
        {"order": Order, "mail": "sent" | "not_sent" | "none"}
        "none" = für diesen Status ist keine E-Mail vorgesehen (oder das Konto ist anonymisiert).
        "not_sent" = E-Mail vorgesehen, aber nur im Terminal (kein Mailversand eingerichtet oder Fehler).

    Raises:
        OrderNotFoundError (404), StatusError (400).
    """
    if new_status not in SETTABLE:
        raise StatusError(MSG_INVALID_STATUS)
    order = db.get(Order, order_id)
    if order is None:
        raise order_service.OrderNotFoundError()
    allowed = next_statuses(order.status)
    if not allowed:
        raise StatusError(MSG_CLOSED)
    if new_status not in allowed:
        raise StatusError(MSG_NOT_FORWARD)
    text = clean_reason(reason) if new_status == STATUS_CANCELLED else ""
    return _apply(db, order, new_status, text)


def customer_can_cancel(order: Order) -> bool:
    """Darf der Kunde diese Bestellung selbst stornieren?"""
    return order.status in CUSTOMER_CANCELLABLE


def cancel_by_customer(db: Session, user: User, order_id: int) -> dict:
    """Der Kunde storniert seine eigene Bestellung, solange sie "eingegangen" ist.

    Raises:
        OrderNotFoundError (404, auch bei fremden Bestellungen), StatusError (400).
    """
    order = order_service.get_order(db, user, order_id)
    if order.status == STATUS_CANCELLED:
        raise StatusError(MSG_CLOSED)
    if not customer_can_cancel(order):
        raise StatusError(MSG_CUSTOMER_TOO_LATE)
    return _apply(db, order, STATUS_CANCELLED)


def _apply(db: Session, order: Order, new_status: str, reason: str = "") -> dict:
    """Speichert den Status, verschickt die E-Mail und anonymisiert bei Bedarf (US10)."""
    order.status = new_status
    db.commit()

    user = db.get(User, order.user_id)
    mail = "none"
    if new_status in MAIL_STATUSES and _can_mail(user):
        subject, body = mail_text(order, user, new_status, reason)
        mail = "sent" if send_mail(user.email, subject, body) else "not_sent"

    if new_status in CLOSING_STATUSES and user is not None:
        account_service.anonymize_if_possible(db, user)
        db.commit()
    return {"order": order, "mail": mail}
