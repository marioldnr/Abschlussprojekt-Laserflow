"""Logik der Kundenliste für Mitarbeiter (USxx: "Kundenliste ansehen").

Akzeptanzkriterien:
    - Die Liste zeigt alle registrierten Kunden (role "customer"); Suche und Filter helfen
      beim Finden, die Stammdaten sind per Klick einsehbar (get_customer).
    - Gelöschte Konten bleiben in der Liste, anonymisiert und als "Konto gelöscht" markiert.
    - Nur Mitarbeiter und Admins: das prüft der Router (require_employee).

Bewusste Entscheidungen:
    - "Gelöscht" = Konto deaktiviert (is_active False, US10) oder schon anonymisiert.
      Persönliche Daten zeigen wir dann NIE, auch wenn die Anonymisierung noch aussteht,
      weil Bestellungen laufen. Was für den Versand nötig ist, steht in der Bestellung.
    - Gelöschte Konten findet man nur über die Kundennummer, nicht über Name oder E-Mail
      (sonst ließe sich der Name eines gelöschten Kunden über die Suche erraten).
    - Suche und Filter laufen in Python über die geladenen Kunden. Für die Größe des
      Projekts reicht das und hält die Regeln an einer Stelle.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.accounts.models import User
from app.accounts.service import AccountError
from app.orders.models import Order
from app.orders.order_service import STATUS_LABELS, order_number, salutation_label

CUSTOMER_ROLE = "customer"

STATUS_ACTIVE = "active"
STATUS_UNVERIFIED = "unverified"
STATUS_DELETED = "deleted"
STATUS_LABELS_CUSTOMER = {
    STATUS_ACTIVE: "Aktiv",
    STATUS_UNVERIFIED: "E-Mail nicht bestätigt",
    STATUS_DELETED: "Konto gelöscht",
}
DELETED_NAME = "Gelöschter Kunde"

MSG_CUSTOMER_NOT_FOUND = "Diesen Kunden gibt es nicht."


class CustomerNotFoundError(AccountError):
    """Keine Kunden-ID (oder die ID gehört zu einem Mitarbeiter) → 404."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_CUSTOMER_NOT_FOUND)


def customer_number(user_id: int) -> str:
    """Kundennummer für die Anzeige, z. B. 42 → "K-000042"."""
    return f"K-{user_id:06d}"


def parse_customer_number(text: str) -> int | None:
    """Erkennt eine Kundennummer in der Suche: "K-000042", "k42" oder "42" → 42."""
    cleaned = text.strip().upper().removeprefix("K").lstrip("-").strip()
    return int(cleaned) if cleaned.isdigit() else None


def status_of(user: User) -> str:
    """Status eines Kunden für Liste und Filter."""
    if not user.is_active or user.anonymized_at is not None:
        return STATUS_DELETED
    if not user.is_verified:
        return STATUS_UNVERIFIED
    return STATUS_ACTIVE


def _shipping_address(user: User):
    return next((address for address in user.addresses if address.type == "shipping"), None)


def _matches(user: User, search: str) -> bool:
    """Passt der Kunde zur Suche? Leere Suche passt immer."""
    text = search.strip().lower()
    if not text:
        return True
    number = parse_customer_number(text)
    if number is not None and number == user.id:
        return True
    if status_of(user) == STATUS_DELETED:
        return False  # gelöschte Konten nur über die Kundennummer
    address = _shipping_address(user)
    fields = [user.email, user.first_name, user.last_name,
              f"{user.first_name or ''} {user.last_name or ''}"]
    if address:
        fields += [address.postal_code, address.city]
    return any(text in (field or "").lower() for field in fields)


def _order_counts(db: Session) -> dict[int, int]:
    rows = db.execute(select(Order.user_id, func.count(Order.id)).group_by(Order.user_id)).all()
    return {user_id: count for user_id, count in rows}


def list_customers(db: Session, search: str = "", status: str = "") -> dict:
    """Alle Kunden, neueste zuerst, gefiltert nach Suche und Status.

    Args:
        search: Freitext (Name, E-Mail, PLZ, Ort, Kundennummer).
        status: "", "active", "unverified" oder "deleted" ("" = alle; Unbekanntes = alle).

    Returns:
        {"customers": [...], "counts": {...}} passend zu CustomerListResponse.
    """
    customers = db.scalars(
        select(User).where(User.role == CUSTOMER_ROLE).options(selectinload(User.addresses))
        .order_by(User.created_at.desc(), User.id.desc())
    ).all()
    orders = _order_counts(db)
    counts = {"all": len(customers), STATUS_ACTIVE: 0, STATUS_UNVERIFIED: 0, STATUS_DELETED: 0}
    rows = []
    for user in customers:
        state = status_of(user)
        counts[state] += 1
        if status in STATUS_LABELS_CUSTOMER and state != status:
            continue
        if not _matches(user, search):
            continue
        deleted = state == STATUS_DELETED
        address = None if deleted else _shipping_address(user)
        name = " ".join(part for part in (user.first_name, user.last_name) if part)
        rows.append({
            "id": user.id,
            "customer_number": customer_number(user.id),
            "status": state,
            "status_label": STATUS_LABELS_CUSTOMER[state],
            "name": DELETED_NAME if deleted else (name or "–"),
            "email": None if deleted else user.email,
            "postal_code": address.postal_code if address else None,
            "city": address.city if address else None,
            "created_at": user.created_at,
            "order_count": orders.get(user.id, 0),
        })
    return {"customers": rows, "counts": counts}


def get_customer(db: Session, customer_id: int) -> dict:
    """Stammdaten eines Kunden mit seinen Bestellungen (neueste zuerst).

    Raises:
        CustomerNotFoundError: ID unbekannt oder kein Kunde (404).
    """
    user = db.get(User, customer_id)
    if user is None or user.role != CUSTOMER_ROLE:
        raise CustomerNotFoundError()
    state = status_of(user)
    deleted = state == STATUS_DELETED
    address = None if deleted else _shipping_address(user)
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.ordered_at.desc())).all()
    return {
        "id": user.id,
        "customer_number": customer_number(user.id),
        "status": state,
        "status_label": STATUS_LABELS_CUSTOMER[state],
        "salutation": None if deleted else (salutation_label(user.salutation) or None),
        "first_name": None if deleted else user.first_name,
        "last_name": None if deleted else user.last_name,
        "email": None if deleted else user.email,
        "street": address.street if address else None,
        "postal_code": address.postal_code if address else None,
        "city": address.city if address else None,
        "created_at": user.created_at,
        "is_verified": user.is_verified,
        "orders": [
            {
                "id": order.id,
                "order_number": order_number(order),
                "ordered_at": order.ordered_at,
                "status_label": STATUS_LABELS.get(order.status, order.status),
                "total_cent": order.total_cent,
            }
            for order in orders
        ],
    }
