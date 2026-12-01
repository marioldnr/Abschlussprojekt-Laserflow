"""Logik des Warenkorbs (US07 Task 1).

Der Warenkorb hängt am Kundenkonto: Er ist nach erneuter Anmeldung und auf jedem Gerät
derselbe. Es gibt keine eigene Tabelle "Warenkorb", sondern nur Zeilen in cart_items
mit der user_id des Kunden (siehe app/orders/models.py).

Regeln:
    - nur sichtbare Produkte (ausgeblendet = wie nicht vorhanden, 404)
    - ausverkaufte Produkte können nicht neu hinzugefügt werden (409)
    - Produkte mit Kundenbild brauchen ein Bild; das kommt mit US07 Task 3, bis dahin 422
    - Menge 1 bis 20 pro Position; dasselbe Produkt nochmal hinzufügen erhöht die Menge (höchstens 20)
    - ein Kunde sieht und ändert nur seine eigenen Positionen (fremde → 404)
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import User
from app.catalog.models import Product
from app.catalog.service import PRODUCT_TYPE_CUSTOMER_IMAGE
from app.orders.models import CartItem
from app.orders.schemas import MAX_QUANTITY, CartItemResponse, CartResponse

MSG_PRODUCT_NOT_FOUND = "Dieses Produkt gibt es nicht."
MSG_SOLD_OUT = "Dieses Produkt ist zurzeit ausverkauft."
MSG_NEEDS_IMAGE = "Für dieses Produkt lädst du zuerst dein eigenes Bild hoch."
MSG_ITEM_NOT_FOUND = "Diese Position ist nicht in deinem Warenkorb."


# --------------------------------------------------------------------------- Fehler


class CartError(Exception):
    """Basis für erwartete Fehler im Warenkorb. ``status_code`` gibt der Router weiter."""

    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class ProductNotFoundError(CartError):
    """Produkt fehlt oder ist ausgeblendet (404)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_PRODUCT_NOT_FOUND)


class SoldOutError(CartError):
    """Produkt ist ausverkauft (409)."""

    status_code = 409

    def __init__(self):
        super().__init__(MSG_SOLD_OUT)


class NeedsImageError(CartError):
    """Produkt mit Kundenbild ohne Bild (422). Wird mit US07 Task 3 erweitert."""

    status_code = 422

    def __init__(self):
        super().__init__(MSG_NEEDS_IMAGE)


class ItemNotFoundError(CartError):
    """Position fehlt oder gehört einem anderen Kunden (404)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_ITEM_NOT_FOUND)


# --------------------------------------------------------------------------- Lesen


def get_cart(db: Session, user: User) -> CartResponse:
    """Der Warenkorb des Kunden mit Produktdaten und Summen.

    Positionen bleiben sichtbar, auch wenn das Produkt inzwischen ausverkauft oder
    ausgeblendet ist. Sie sind dann mit ``is_available = False`` markiert, damit der
    Kunde sie selbst entfernen kann; die Kasse (Task 4/5) lässt sie nicht durch.

    Returns:
        CartResponse mit Positionen (älteste zuerst), Artikelanzahl und Gesamtbetrag in Cent.
    """
    items = db.scalars(select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.id)).all()
    lines = []
    for item in items:
        product = db.get(Product, item.product_id)
        lines.append(
            CartItemResponse(
                id=item.id,
                product_id=product.id,
                name=product.name,
                price_cent=product.price_cent,
                quantity=item.quantity,
                line_total_cent=product.price_cent * item.quantity,
                image=product.images[0].file_path if product.images else None,
                is_available=not (product.is_hidden or product.is_sold_out),
            )
        )
    return CartResponse(
        items=lines,
        item_count=sum(line.quantity for line in lines),
        total_cent=sum(line.line_total_cent for line in lines),
    )


# --------------------------------------------------------------------------- Ändern


def add_item(db: Session, user: User, product_id: int, quantity: int = 1) -> CartItem:
    """Legt ein Produkt in den Warenkorb.

    Liegt dasselbe Produkt schon drin, wird die Menge erhöht (höchstens 20), wie im
    Frontend (addItem in cart.js).

    Raises:
        ProductNotFoundError: Produkt fehlt oder ist ausgeblendet.
        SoldOutError: Produkt ist ausverkauft.
        NeedsImageError: Produkt braucht ein Kundenbild (kommt mit Task 3).
    """
    product = db.get(Product, product_id)
    if product is None or product.is_hidden:
        raise ProductNotFoundError()
    if product.is_sold_out:
        raise SoldOutError()
    if product.product_type == PRODUCT_TYPE_CUSTOMER_IMAGE:
        raise NeedsImageError()

    existing = db.scalar(
        select(CartItem).where(
            CartItem.user_id == user.id,
            CartItem.product_id == product.id,
            CartItem.customer_image_id.is_(None),
        )
    )
    if existing:
        existing.quantity = min(existing.quantity + quantity, MAX_QUANTITY)
        item = existing
    else:
        item = CartItem(user_id=user.id, product_id=product.id, quantity=min(quantity, MAX_QUANTITY))
        db.add(item)
    db.commit()
    return item


def _own_item(db: Session, user: User, item_id: int) -> CartItem:
    """Position holen, aber nur, wenn sie dem Kunden gehört (sonst 404, wie bei den Bildern)."""
    item = db.get(CartItem, item_id)
    if item is None or item.user_id != user.id:
        raise ItemNotFoundError()
    return item


def set_quantity(db: Session, user: User, item_id: int, quantity: int) -> CartItem:
    """Setzt die Menge einer Position (1 bis 20, geprüft im Schema).

    Raises:
        ItemNotFoundError: Position fehlt oder gehört jemand anderem.
    """
    item = _own_item(db, user, item_id)
    item.quantity = quantity
    db.commit()
    return item


def remove_item(db: Session, user: User, item_id: int) -> None:
    """Entfernt eine Position.

    Raises:
        ItemNotFoundError: Position fehlt oder gehört jemand anderem.
    """
    item = _own_item(db, user, item_id)
    db.delete(item)
    db.commit()
