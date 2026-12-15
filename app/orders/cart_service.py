"""Logik des Warenkorbs (US07 Task 1).

Der Warenkorb hängt am Kundenkonto: Er ist nach erneuter Anmeldung und auf jedem Gerät
derselbe. Es gibt keine eigene Tabelle "Warenkorb", sondern nur Zeilen in cart_items
mit der user_id des Kunden (siehe app/orders/models.py).

Regeln:
    - nur sichtbare Produkte (ausgeblendet = wie nicht vorhanden, 404)
    - ausverkaufte Produkte können nicht neu hinzugefügt werden (409)
    - Produkte mit Kundenbild brauchen ein eigenes Bild des Kunden zu genau diesem Produkt (Task 3);
      jedes Bild ist eine eigene Position, dasselbe Bild nochmal erhöht nur die Menge
    - das Bild muss geprüft (US04) UND aufbereitet sein (US05), der Kunde hat die Vorschau
      also gesehen (Akzeptanzkriterium US07); ein frisch hochgeladenes Bild reicht nicht
    - Menge 1 bis 20 pro Position; dasselbe Produkt nochmal hinzufügen erhöht die Menge (höchstens 20)
    - ein Kunde sieht und ändert nur seine eigenen Positionen (fremde → 404)
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import User
from app.catalog.models import Product
from app.catalog.schemas import image_url
from app.catalog.service import PRODUCT_TYPE_CUSTOMER_IMAGE
from app.images.models import CustomerImage
from app.orders.models import CartItem
from app.orders.schemas import MAX_QUANTITY, CartItemResponse, CartResponse

MSG_PRODUCT_NOT_FOUND = "Dieses Produkt gibt es nicht."
MSG_SOLD_OUT = "Dieses Produkt ist zurzeit ausverkauft."
MSG_NEEDS_IMAGE = "Für dieses Produkt lädst du zuerst dein eigenes Bild hoch."
MSG_IMAGE_NOT_USABLE = "Dieses Bild passt nicht zu diesem Produkt. Bitte lade es für dieses Produkt hoch."
MSG_NO_IMAGE_ALLOWED = "Für dieses Produkt kann kein eigenes Bild verwendet werden."
MSG_IMAGE_NOT_PREPARED = (
    "Dein Bild wird noch aufbereitet. Sobald du die Vorschau siehst, kannst du es in den Warenkorb legen."
)

# Bilder in diesen Status sind nie verwendbar (fehlgeschlagen oder nach Löschfrist gelöscht).
UNUSABLE_IMAGE_STATUSES = ("failed", "deleted")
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
    """Produkt mit Kundenbild, aber kein Bild mitgeschickt (422)."""

    status_code = 422

    def __init__(self):
        super().__init__(MSG_NEEDS_IMAGE)


class ImageNotUsableError(CartError):
    """Bild fehlt, gehört jemand anderem, gehört zu einem anderen Produkt oder ist fehlgeschlagen (422).

    Absichtlich eine einzige Meldung für alle Fälle: So erfährt niemand, ob es ein fremdes
    Bild mit dieser Nummer gibt.
    """

    status_code = 422

    def __init__(self):
        super().__init__(MSG_IMAGE_NOT_USABLE)


class ImageNotPreparedError(CartError):
    """Eigenes Bild, aber noch nicht aufbereitet: der Kunde hat die Vorschau nicht gesehen (409)."""

    status_code = 409

    def __init__(self):
        super().__init__(MSG_IMAGE_NOT_PREPARED)


class NoImageAllowedError(CartError):
    """Fertiges Produkt, aber ein Bild mitgeschickt (422)."""

    status_code = 422

    def __init__(self):
        super().__init__(MSG_NO_IMAGE_ALLOWED)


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
                image=_image_for(item, product),
                is_available=not (product.is_hidden or product.is_sold_out),
                customer_image_id=item.customer_image_id,
            )
        )
    return CartResponse(
        items=lines,
        item_count=sum(line.quantity for line in lines),
        total_cent=sum(line.line_total_cent for line in lines),
    )


def _image_for(item: CartItem, product: Product) -> str | None:
    """Bild für die Anzeige: das Kundenbild, wenn es eins gibt, sonst das erste Produktfoto."""
    if item.customer_image_id is not None:
        return f"/api/images/{item.customer_image_id}/original"
    return image_url(product.images[0]) if product.images else None  # US14: hochgeladene Bilder über /api


# --------------------------------------------------------------------------- Ändern


def is_prepared(image: CustomerImage) -> bool:
    """Ist das Bild aufbereitet und hat der Kunde das Ergebnis gesehen? (Akzeptanzkriterium US07)

    Aufbereitet heißt: Das Freistellen (US05, images.service) ist gelaufen. Danach steht immer
    eine Variante in ``chosen_variant`` ("background_removed" oder "original"), auch wenn
    kein Motiv gefunden wurde oder die KI nicht verfügbar war (dann arbeitet der Kunde laut
    US05 mit dem Original weiter). Status "ready" setzt das Freistellen ebenfalls.
    Die Vorschau dieser Variante sieht der Kunde auf bild-hochladen.html, erst danach
    erscheint dort der Button "In den Warenkorb".
    """
    if image.status in UNUSABLE_IMAGE_STATUSES:
        return False
    return image.status == "ready" or image.chosen_variant is not None


def _check_image(db: Session, user: User, product: Product, customer_image_id: int | None) -> None:
    """Prüft, ob Produkt und Bild zusammenpassen (US07 Task 3).

    Raises:
        NeedsImageError: Produkt mit Kundenbild, aber kein Bild.
        NoImageAllowedError: fertiges Produkt, aber ein Bild.
        ImageNotUsableError: Bild fehlt, ist fremd, gehört zu einem anderen Produkt oder ist fehlgeschlagen.
        ImageNotPreparedError: eigenes Bild, aber noch nicht aufbereitet (Vorschau nicht gesehen).
    """
    needs_image = product.product_type == PRODUCT_TYPE_CUSTOMER_IMAGE
    if not needs_image:
        if customer_image_id is not None:
            raise NoImageAllowedError()
        return
    if customer_image_id is None:
        raise NeedsImageError()
    image = db.get(CustomerImage, customer_image_id)
    if (
        image is None
        or image.user_id != user.id
        or image.product_id != product.id
        or image.status in UNUSABLE_IMAGE_STATUSES
    ):
        raise ImageNotUsableError()
    if not is_prepared(image):
        raise ImageNotPreparedError()


def add_item(
    db: Session, user: User, product_id: int, quantity: int = 1, customer_image_id: int | None = None
) -> CartItem:
    """Legt ein Produkt in den Warenkorb.

    Liegt dasselbe Produkt (bei Produkten mit Kundenbild: mit demselben Bild) schon drin,
    wird die Menge erhöht (höchstens 20), wie im Frontend (addItem in cart.js).
    Verschiedene Bilder zum selben Produkt sind getrennte Positionen.

    Args:
        customer_image_id: nur bei Produkten mit eigenem Bild, die ID aus POST /api/images.

    Raises:
        ProductNotFoundError: Produkt fehlt oder ist ausgeblendet.
        SoldOutError: Produkt ist ausverkauft.
        NeedsImageError / NoImageAllowedError / ImageNotUsableError / ImageNotPreparedError:
            siehe _check_image.
    """
    product = db.get(Product, product_id)
    if product is None or product.is_hidden:
        raise ProductNotFoundError()
    if product.is_sold_out:
        raise SoldOutError()
    _check_image(db, user, product, customer_image_id)

    same_image = (
        CartItem.customer_image_id.is_(None)
        if customer_image_id is None
        else CartItem.customer_image_id == customer_image_id
    )
    existing = db.scalar(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.product_id == product.id, same_image)
    )
    if existing:
        existing.quantity = min(existing.quantity + quantity, MAX_QUANTITY)
        item = existing
    else:
        item = CartItem(
            user_id=user.id,
            product_id=product.id,
            customer_image_id=customer_image_id,
            quantity=min(quantity, MAX_QUANTITY),
        )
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
