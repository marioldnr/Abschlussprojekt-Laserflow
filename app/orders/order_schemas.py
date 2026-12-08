"""Ein- und Ausgabeformate für Kasse und Bestellung (US07 Task 4 und 5).

Bewusst alle Eingabefelder als Text mit Standardwert "": Fehlt ein Feld oder ist es leer,
soll nicht FastAPI mit einer englischen Meldung antworten, sondern order_service mit einer
deutschen Meldung am richtigen Feld (gleiches Vorgehen wie bei "Mein Konto").
"""

from datetime import date, datetime

from pydantic import BaseModel


class AddressInput(BaseModel):
    """Eine Adresse aus dem Kassenformular. Straße und Hausnummer getrennt, wie bei der Registrierung.

    ``salutation``: "frau", "herr", "divers" oder "keine" (siehe order_service.SALUTATIONS).
    """

    salutation: str = ""
    first_name: str = ""
    last_name: str = ""
    street: str = ""
    house_number: str = ""
    postal_code: str = ""
    city: str = ""


class OrderCreateRequest(BaseModel):
    """Bestellung abschließen.

    ``billing`` wird nur gelesen, wenn ``billing_same_as_shipping`` False ist.
    ``payment_method``: "paypal" oder "bank_transfer" (siehe order_service.PAYMENT_METHODS).
    ``save_address``: True = Anrede, Name und Lieferadresse auch ins Konto übernehmen
    (für künftige Bestellungen, Akzeptanzkriterium US07).
    """

    shipping: AddressInput = AddressInput()
    billing_same_as_shipping: bool = True
    billing: AddressInput | None = None
    payment_method: str = ""
    save_address: bool = False


class AddressResponse(BaseModel):
    """Adresse, wie sie in der Bestellung festgehalten ist (Straße mit Hausnummer in einem Feld).

    ``salutation`` ist schon der Anzeigetext ("Frau", "Herr") oder leer (Divers, Keine Angabe,
    alte Bestellungen ohne Anrede).
    """

    salutation: str = ""
    first_name: str
    last_name: str
    street: str
    postal_code: str
    city: str
    country: str


class OrderItemResponse(BaseModel):
    """Eine Position der Bestellung mit dem Preis zum Zeitpunkt der Bestellung."""

    product_id: int
    name: str
    quantity: int
    unit_price_cent: int
    line_total_cent: int
    image: str | None


class OrderResponse(BaseModel):
    """Bestellung für die Bestellbestätigung."""

    id: int
    order_number: str
    status: str
    status_label: str
    ordered_at: datetime
    expected_delivery: date | None
    payment_method: str | None
    payment_label: str
    total_cent: int
    item_count: int
    billing_same_as_shipping: bool
    shipping: AddressResponse
    billing: AddressResponse
    items: list[OrderItemResponse]
    # Rechnung als PDF (US09): ansehen/drucken unter dieser Adresse, herunterladen mit ?download=true
    invoice_url: str | None = None
