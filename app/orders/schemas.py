"""Ein- und Ausgabeformate des Moduls orders (Warenkorb, US07)."""

from pydantic import BaseModel, Field

# Wie MAX_QUANTITY in frontend/js/modules/cart.js
MAX_QUANTITY = 20


class CartAddRequest(BaseModel):
    """Produkt in den Warenkorb legen."""

    product_id: int
    quantity: int = Field(default=1, ge=1, le=MAX_QUANTITY)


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


class CartResponse(BaseModel):
    """Der ganze Warenkorb mit Summen."""

    items: list[CartItemResponse]
    item_count: int
    total_cent: int
