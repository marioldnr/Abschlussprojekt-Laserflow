"""Antwort-Modelle der Bestellübersicht für Mitarbeiter (US11). Logik: overview_service.py."""

from datetime import date, datetime

from pydantic import BaseModel

from app.orders.order_schemas import AddressResponse


class OverviewItem(BaseModel):
    """Eine Position. ``image_url`` nur bei Artikeln mit Kundenbild."""

    id: int
    name: str
    quantity: int
    unit_price_cent: int
    line_total_cent: int
    image_url: str | None


class ProductionFileLink(BaseModel):
    """Eine laserfertige Datei (US08) zum Herunterladen."""

    id: int
    label: str
    url: str


class ProductionInfo(BaseModel):
    """Produktionsauftrag einer Bestellung. Dateien und Paket erzeugt US08."""

    status: str
    status_label: str
    files: list[ProductionFileLink]
    package_url: str | None


class StatusOption(BaseModel):
    """Ein Status, den der Mitarbeiter setzen darf (US12). ``sends_mail``: Kunde bekommt eine E-Mail."""

    value: str
    label: str
    sends_mail: bool


class OverviewOrder(BaseModel):
    """Eine Bestellung mit allen Details zum Auffächern.

    ``shipping``/``billing`` sind None, wenn das Konto gelöscht und die Bestellung
    abgeschlossen ist (dann braucht niemand mehr die Adresse, ``address_hidden`` ist True).
    """

    id: int
    order_number: str
    ordered_at: datetime
    status: str
    status_label: str
    total_cent: int
    item_count: int
    payment_label: str
    expected_delivery: date | None
    items: list[OverviewItem]
    shipping: AddressResponse | None
    billing: AddressResponse | None
    billing_same_as_shipping: bool
    address_hidden: bool
    production: ProductionInfo | None
    next_statuses: list[StatusOption]


class OverviewGroup(BaseModel):
    """Alle Bestellungen eines Kunden, älteste zuerst."""

    customer_id: int
    customer_number: str
    name: str
    account_deleted: bool
    order_count: int
    orders: list[OverviewOrder]


class OverviewCounts(BaseModel):
    """Anzahl Bestellungen je Filter (für die Filter-Knöpfe)."""

    open: int
    shipped: int
    cancelled: int
    all: int


class OverviewResponse(BaseModel):
    groups: list[OverviewGroup]
    counts: OverviewCounts


class StatusChangeRequest(BaseModel):
    """Neuer Status einer Bestellung (US12): "in_production", "finished", "shipped" oder "cancelled".

    ``reason``: optionaler Grund beim Stornieren, steht in der E-Mail an den Kunden.
    """

    status: str
    reason: str | None = None


class StatusChangeResponse(BaseModel):
    """Antwort nach der Statusänderung.

    mail: "sent" (E-Mail verschickt), "not_sent" (vorgesehen, aber nur im Terminal) oder
    "none" (für diesen Status keine E-Mail).
    """

    order: OverviewOrder
    mail: str
    message: str
