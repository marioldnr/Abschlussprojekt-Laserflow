"""Ein- und Ausgabeformate des Moduls orders (Warenkorb US07, Bestellhistorie US09)."""

from datetime import date, datetime

from pydantic import BaseModel, Field

# Wie MAX_QUANTITY in frontend/js/modules/cart.js
MAX_QUANTITY = 20


class CartAddRequest(BaseModel):
    """Produkt in den Warenkorb legen."""

    product_id: int
    quantity: int = Field(default=1, ge=1, le=MAX_QUANTITY)
    # Nur bei Produkten mit eigenem Bild (US07 Task 3): ID aus POST /api/images
    customer_image_id: int | None = None


class CartQuantityRequest(BaseModel):
    """Menge einer Position ändern."""

    quantity: int = Field(ge=1, le=MAX_QUANTITY)


class CartItemResponse(BaseModel):
    """Eine Position, wie das Frontend sie anzeigt (Produktdaten gleich mitgeliefert)."""

    id: int
    product_id: int
    name: str
    price_cent: int
    quantity: int
    line_total_cent: int
    image: str | None
    is_available: bool
    customer_image_id: int | None = None


class CartResponse(BaseModel):
    """Der ganze Warenkorb mit Summen."""

    items: list[CartItemResponse]
    item_count: int
    total_cent: int


# --------------------------------------------------------------------------- Bestellhistorie (US09)


class OrderItemResponse(BaseModel):
    """Eine Position einer Bestellung, mit dem Preis zum Zeitpunkt der Bestellung."""

    product_id: int
    name: str
    quantity: int
    unit_price_cent: int
    line_total_cent: int
    image: str | None
    customer_image_id: int | None


class OrderResponse(BaseModel):
    """Eine Bestellung, wie der Kunde sie in "Meine Bestellungen" sieht.

    ``status`` ist der gespeicherte Wert (z. B. "ordered"), ``status_label`` der Text für
    die Anzeige (z. B. "eingegangen"). ``status_step`` ist der Schritt in der Statusleiste:
    1 = eingegangen, 2 = in Bearbeitung, 3 = versendet, 0 = storniert.
    """

    id: int
    ordered_at: datetime
    status: str
    status_label: str
    status_step: int
    expected_delivery: date | None
    payment_method: str | None
    total_cent: int
    items: list[OrderItemResponse]
    # Ergänzt mit US09 Task 3 (Sita): Bestellnummer wie in der Bestätigung (z. B. "LF-000042")
    # und Adresse der Rechnung als PDF (herunterladen mit ?download=true)
    order_number: str = ""
    invoice_url: str | None = None
