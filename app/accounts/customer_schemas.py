"""Antworten der Kundenliste für Mitarbeiter (USxx).

Bei gelöschten Konten sind alle persönlichen Felder None (auch wenn die Anonymisierung
wegen laufender Bestellungen noch aussteht), siehe customer_service.
"""

from datetime import datetime

from pydantic import BaseModel


class CustomerListItem(BaseModel):
    """Eine Zeile der Liste."""

    id: int
    customer_number: str  # "K-000042"
    status: str  # "active", "unverified", "deleted"
    status_label: str  # "Aktiv", "E-Mail nicht bestätigt", "Konto gelöscht"
    name: str  # bei gelöschten Konten "Gelöschter Kunde"
    email: str | None
    postal_code: str | None
    city: str | None
    created_at: datetime
    order_count: int


class CustomerCounts(BaseModel):
    """Zahlen für die Filter (immer über alle Kunden, unabhängig von Suche und Filter)."""

    all: int
    active: int
    unverified: int
    deleted: int


class CustomerListResponse(BaseModel):
    customers: list[CustomerListItem]
    counts: CustomerCounts


class CustomerOrder(BaseModel):
    """Eine Bestellung des Kunden in der Detailansicht."""

    id: int
    order_number: str
    ordered_at: datetime
    status_label: str
    total_cent: int


class CustomerDetail(BaseModel):
    """Stammdaten eines Kunden (Klick auf eine Zeile)."""

    id: int
    customer_number: str
    status: str
    status_label: str
    salutation: str | None  # Anzeigetext, z. B. "Frau"
    first_name: str | None
    last_name: str | None
    email: str | None
    street: str | None  # Straße mit Hausnummer
    postal_code: str | None
    city: str | None
    created_at: datetime
    is_verified: bool
    orders: list[CustomerOrder]
