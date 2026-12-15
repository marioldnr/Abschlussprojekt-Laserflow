"""Logik der Bestellhistorie (US09 Task 1): Ein Kunde sieht seine eigenen Bestellungen.

Die Bestellungen selbst entstehen beim Bestellabschluss (US07 Task 5, #87, order_service.py).
Dieses Modul liest nur die Liste. Eine einzelne Bestellung liefert order_service.get_order. Es steht bewusst in einer eigenen Datei, damit es nicht mit dem
Bestellabschluss (andere Person, gleicher Zeitraum) kollidiert.

Status in der Datenbank → Anzeige (Statusleiste laut US09):
    ordered, paid  → eingegangen     (Schritt 1)
    in_production  → in Bearbeitung  (Schritt 2)
    finished       → Fertig          (Schritt 3, US12)
    shipped        → versendet       (Schritt 4)
    cancelled      → storniert       (Schritt 0, keine Leiste)
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import User
from app.catalog.models import Product
from app.catalog.schemas import image_url
from app.orders import invoice_service, order_service
from app.orders.models import Order
from app.orders.schemas import OrderItemResponse, OrderResponse

# Gespeicherter Status → (Text für die Anzeige, Schritt in der Statusleiste)
STATUS_DISPLAY = {
    "ordered": ("eingegangen", 1),
    "paid": ("eingegangen", 1),
    "in_production": ("in Bearbeitung", 2),
    "finished": ("Fertig", 3),  # US12
    "shipped": ("versendet", 4),
    "cancelled": ("storniert", 0),
}
# Unbekannter Wert (sollte nicht vorkommen): lieber "eingegangen" zeigen als abstürzen
UNKNOWN_STATUS = ("eingegangen", 1)

def status_display(status: str) -> tuple[str, int]:
    """Text und Schritt der Statusleiste zu einem gespeicherten Status."""
    return STATUS_DISPLAY.get(status, UNKNOWN_STATUS)


def _to_response(db: Session, order: Order) -> OrderResponse:
    """Baut die Antwort für eine Bestellung (Produktname und Bild kommen aus products)."""
    label, step = status_display(order.status)
    items = []
    for item in order.items:
        product = db.get(Product, item.product_id)
        if item.customer_image_id is not None:
            image = f"/api/images/{item.customer_image_id}/original"
        else:
            image = image_url(product.images[0]) if product.images else None  # US14
        items.append(
            OrderItemResponse(
                product_id=product.id,
                name=product.name,
                quantity=item.quantity,
                unit_price_cent=item.unit_price_cent,
                line_total_cent=item.unit_price_cent * item.quantity,
                image=image,
                customer_image_id=item.customer_image_id,
            )
        )
    return OrderResponse(
        id=order.id,
        ordered_at=order.ordered_at,
        status=order.status,
        status_label=label,
        status_step=step,
        expected_delivery=order.expected_delivery,
        payment_method=order.payment_method,
        total_cent=order.total_cent,
        items=items,
        order_number=order_service.order_number(order),
        invoice_url=invoice_service.invoice_url(order),
    )


def list_orders(db: Session, user: User) -> list[OrderResponse]:
    """Alle Bestellungen des Kunden, neueste zuerst (laut US09 "chronologisch").

    Bei gleichem Zeitpunkt entscheidet die Bestellnummer, damit die Reihenfolge immer gleich ist.
    """
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.ordered_at.desc(), Order.id.desc())
    ).all()
    return [_to_response(db, order) for order in orders]
