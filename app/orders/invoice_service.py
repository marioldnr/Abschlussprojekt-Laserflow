"""Rechnung zur Bestellung (US09 Task 3): erzeugen, speichern, ausliefern.

Ablauf:
    1. Nach dem Bestellabschluss (also nach der simulierten Bezahlung) ruft
       order_service.place_order() create_invoice_safely() auf.
    2. Die Rechnung wird als PDF erzeugt (invoice_pdf.py), über app/storage.py abgelegt
       (Neon-Bildspeicher bzw. lokal unter uploads/) und in der Bestellung vermerkt:
       ``orders.invoice_path`` (Schlüssel der Datei) und ``orders.invoice_created_at``.
    3. Der Kunde ruft sie über GET /api/orders/{id}/invoice ab (ansehen, drucken, herunterladen).

Bewusste Entscheidungen:
    - Keine E-Mail (Entscheidung 01.12.2026, Sita): Die Rechnung gibt es nur im Konto unter
      "Meine Bestellungen" und auf der Bestellbestätigung.
    - Inhalt kommt aus der Bestellung (kopierte Rechnungsadresse, festgeschriebene Preise),
      nicht aus Konto oder Produkt. Nur der Produktname wird aus products gelesen, weil
      order_items keinen Namen speichert.
    - Schlägt das Erzeugen beim Bestellen fehl (z. B. Bildspeicher nicht erreichbar), bleibt
      die Bestellung trotzdem gültig. Die Rechnung wird dann beim ersten Abruf nachgeholt.
    - Fehlt die Datei im Speicher, wird sie aus der Bestellung neu erzeugt. Weil alle Daten in
      der Bestellung festgeschrieben sind, kommt dieselbe Rechnung heraus (Datum bleibt das
      gespeicherte invoice_created_at).
"""

import logging
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app import storage
from app.accounts.models import User
from app.catalog.models import Product
from app.orders import order_service
from app.orders.invoice_pdf import InvoiceData, InvoiceLine, format_date, format_euro, render_invoice
from app.orders.models import Order

logger = logging.getLogger(__name__)

# Zahlungsziel bei Banküberweisung (nur Text auf der Rechnung, es wird nichts geprüft)
PAYMENT_TERM_DAYS = 14

INVOICE_CONTENT_TYPE = "application/pdf"


def invoice_number(order: Order) -> str:
    """Rechnungsnummer, z. B. "RE-000042" (gleiche Zahl wie die Bestellnummer LF-000042)."""
    return f"RE-{order.id:06d}"


def invoice_key(order: Order) -> str:
    """Schlüssel der PDF-Datei im Speicher, z. B. "invoices/RE-000042.pdf"."""
    return f"invoices/{invoice_number(order)}.pdf"


def invoice_filename(order: Order) -> str:
    """Dateiname beim Herunterladen, z. B. "Rechnung-RE-000042.pdf"."""
    return f"Rechnung-{invoice_number(order)}.pdf"


def invoice_url(order: Order) -> str:
    """Adresse, unter der der Kunde die Rechnung abruft (für Links im Frontend)."""
    return f"/api/orders/{order.id}/invoice"


def _address_lines(order: Order, prefix: str) -> list[str]:
    return [
        # Anrede nur bei Frau/Herr, z. B. "Frau Anna Muster" (order_service.salutation_label)
        " ".join(
            part
            for part in (
                order_service.salutation_label(getattr(order, prefix + "salutation")),
                getattr(order, prefix + "first_name"),
                getattr(order, prefix + "last_name"),
            )
            if part
        ),
        getattr(order, prefix + "street"),
        f"{getattr(order, prefix + 'postal_code')} {getattr(order, prefix + 'city')}",
        order_service.COUNTRY,
    ]


def _payment_note(order: Order, invoice_day: date) -> str:
    if order.payment_method == "bank_transfer":
        due = invoice_day + timedelta(days=PAYMENT_TERM_DAYS)
        return (
            f"Bitte überweise {format_euro(order.total_cent)} bis {format_date(due)} mit dem "
            f"Verwendungszweck {order_service.order_number(order)} (Demo – bitte nicht überweisen)."
        )
    label = order_service.PAYMENT_METHODS.get(order.payment_method or "", "–")
    return f"Bezahlt mit {label} am {format_date(order.ordered_at.date())} (Simulation)."


def build_invoice_data(db: Session, order: Order, invoice_day: date) -> InvoiceData:
    """Stellt die Rechnungsdaten aus der Bestellung zusammen."""
    lines = []
    for item in order.items:
        product = db.get(Product, item.product_id)
        name = product.name if product else f"Produkt {item.product_id}"
        if item.customer_image_id is not None:
            name += " (mit deinem Motiv)"
        lines.append(InvoiceLine(name=name, quantity=item.quantity, unit_price_cent=item.unit_price_cent))
    return InvoiceData(
        invoice_number=invoice_number(order),
        order_number=order_service.order_number(order),
        invoice_date=invoice_day,
        order_date=order.ordered_at.date(),
        payment_label=order_service.PAYMENT_METHODS.get(order.payment_method or "", "–"),
        payment_note=_payment_note(order, invoice_day),
        billing_lines=_address_lines(order, order_service.BILL_PREFIX),
        shipping_lines=_address_lines(order, order_service.SHIP_PREFIX),
        lines=lines,
    )


def create_invoice(db: Session, order: Order, now: datetime | None = None) -> bytes:
    """Erzeugt die Rechnung, legt sie im Speicher ab und vermerkt sie in der Bestellung.

    Ist schon ein Rechnungsdatum gespeichert (Datei fehlt nur), bleibt dieses Datum.

    Returns:
        Die PDF-Datei als Bytes.

    Raises:
        RuntimeError, botocore-Fehler: der Speicher ist nicht erreichbar (siehe app/storage.py).
    """
    created_at = order.invoice_created_at or now or datetime.now()
    pdf = render_invoice(build_invoice_data(db, order, created_at.date()))
    key = invoice_key(order)
    storage.save_file(key, pdf, INVOICE_CONTENT_TYPE)
    order.invoice_path = key
    order.invoice_created_at = created_at
    db.commit()
    return pdf


def create_invoice_safely(db: Session, order: Order) -> bool:
    """Wie create_invoice, aber ein Fehler bricht die Bestellung nicht ab.

    Returns:
        True, wenn die Rechnung gespeichert ist; False, wenn sie später nachgeholt wird.
    """
    try:
        create_invoice(db, order)
    except Exception:  # noqa: BLE001 – Bestellung soll nie an der Rechnung scheitern
        db.rollback()
        logger.exception("Rechnung für Bestellung %s konnte nicht erzeugt werden.", order.id)
        return False
    return True


def get_invoice_pdf(db: Session, user: User, order_id: int) -> tuple[bytes, str]:
    """Die Rechnung einer eigenen Bestellung.

    Gibt es noch keine (z. B. Bestellung von vor dieser Funktion oder Fehler beim Bestellen)
    oder fehlt die Datei im Speicher, wird sie jetzt erzeugt und gespeichert.

    Returns:
        (PDF-Bytes, Dateiname für den Download)

    Raises:
        order_service.OrderNotFoundError: Bestellung fehlt oder gehört jemand anderem (404).
    """
    order = order_service.get_order(db, user, order_id)
    content = storage.read_file(order.invoice_path) if order.invoice_path else None
    if content is None:
        try:
            content = create_invoice(db, order)
        except Exception:  # noqa: BLE001 – Speicher nicht erreichbar: trotzdem anzeigen
            db.rollback()
            logger.exception("Rechnung für Bestellung %s konnte nicht gespeichert werden.", order.id)
            invoice_day = (order.invoice_created_at or datetime.now()).date()
            content = render_invoice(build_invoice_data(db, order, invoice_day))
    return content, invoice_filename(order)
