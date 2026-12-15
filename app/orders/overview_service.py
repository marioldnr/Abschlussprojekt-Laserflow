"""Bestellübersicht für Mitarbeiter (US11): alle Bestellungen, nach Kunde gruppiert.

Akzeptanzkriterien und Umsetzung:
    1. Chronologisch: Bestellungen älteste zuerst (so werden sie abgearbeitet). Die Gruppen
       stehen in der Reihenfolge ihrer ältesten Bestellung.
    2. Gruppiert unter dem Namen des Kunden, mit Anzahl (``order_count``).
    3. Auffächerbar: jede Bestellung bringt Artikel, Lieferadresse, Rechnungsadresse,
       Zahlungsart und Lieferdatum gleich mit.
    4. Produktionsdatei und -paket: Links, sobald US08 sie erzeugt hat
       (``production_files``, ``production_jobs.package_path``). Vorher sind sie leer.
    5. Gelöschte Konten: Gruppe "Gelöschter Kunde" mit ``account_deleted`` (Anzeige "Konto gelöscht").

Datenschutz bei gelöschten Konten (Entscheidung Sita, 15.12.2026):
    Der Name aus dem Konto wird nie gezeigt. Die Lieferadresse steht in der Bestellung selbst
    (Beleg, Aufbewahrungspflicht) und wird gebraucht, solange die Bestellung noch versendet
    werden muss. Ist sie versendet oder storniert, wird die Adresse nicht mehr angezeigt.

Filter (``status``): "open" (Standard: eingegangen, in Bearbeitung, Fertig), "shipped",
"cancelled", "" oder "all" (alle).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import storage
from app.accounts import customer_service
from app.accounts.models import User
from app.catalog.models import Product
from app.images.models import CustomerImage
from app.orders import order_service, status_service
from app.orders.models import Order, OrderItem
from app.production.models import ProductionFile, ProductionJob

FILTER_OPEN = "open"
OPEN_STATUSES = ("ordered", "paid", "in_production", "finished")
FILTERS = {
    FILTER_OPEN: OPEN_STATUSES,
    "shipped": ("shipped",),
    "cancelled": ("cancelled",),
}
DONE_STATUSES = ("shipped", "cancelled")

PRODUCTION_LABELS = {
    "pending": "Dateien werden noch erzeugt",
    "ready": "Dateien bereit",
    "done": "Graviert",
    "failed": "Fehler beim Erzeugen",
}

MSG_FILE_NOT_FOUND = "Diese Datei gibt es (noch) nicht."
MSG_IMAGE_NOT_FOUND = "Zu diesem Artikel gibt es kein Kundenbild."


class FileNotFoundForOrderError(order_service.OrderError):
    """Produktionsdatei, Paket oder Kundenbild fehlt (noch)."""

    status_code = 404

    def __init__(self, detail: str = MSG_FILE_NOT_FOUND):
        super().__init__(detail)


def _base_url(order_id: int) -> str:
    return f"/api/employee/orders/{order_id}"


def _group_name(user: User | None) -> str:
    if user is None or customer_service.status_of(user) == customer_service.STATUS_DELETED:
        return customer_service.DELETED_NAME
    name = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return name or user.email


def _production(job: ProductionJob | None, order_id: int) -> dict | None:
    if job is None:
        return None
    files = [
        {
            "id": file.id,
            "label": f"{file.file_format.upper()} · Platte {file.sheet_number}",
            "url": f"{_base_url(order_id)}/production-files/{file.id}",
        }
        for file in sorted(job.files, key=lambda f: (f.sheet_number, f.id))
    ]
    return {
        "status": job.status,
        "status_label": PRODUCTION_LABELS.get(job.status, job.status),
        "files": files,
        "package_url": f"{_base_url(order_id)}/production-package" if job.package_path else None,
    }


def _order(order: Order, products: dict[int, Product], deleted: bool, job: ProductionJob | None) -> dict:
    items = [
        {
            "id": item.id,
            "name": products[item.product_id].name if item.product_id in products else f"Produkt {item.product_id}",
            "quantity": item.quantity,
            "unit_price_cent": item.unit_price_cent,
            "line_total_cent": item.unit_price_cent * item.quantity,
            "image_url": f"{_base_url(order.id)}/items/{item.id}/image" if item.customer_image_id else None,
        }
        for item in sorted(order.items, key=lambda i: i.id)
    ]
    hide_address = deleted and order.status in DONE_STATUSES
    shipping = None if hide_address else order_service._address(order, order_service.SHIP_PREFIX)
    billing = None if hide_address else order_service._address(order, order_service.BILL_PREFIX)
    return {
        "id": order.id,
        "order_number": order_service.order_number(order),
        "ordered_at": order.ordered_at,
        "status": order.status,
        "status_label": order_service.STATUS_LABELS.get(order.status, order.status),
        "total_cent": order.total_cent,
        "item_count": sum(item["quantity"] for item in items),
        "payment_label": order_service.PAYMENT_METHODS.get(order.payment_method or "", "–"),
        "expected_delivery": order.expected_delivery,
        "items": items,
        "shipping": shipping,
        "billing": billing,
        "billing_same_as_shipping": shipping == billing,
        "address_hidden": hide_address,
        "production": _production(job, order.id),
        # US12: Status, die der Mitarbeiter von hier aus setzen darf (inkl. "cancelled" = stornieren)
        "next_statuses": [
            {
                "value": value,
                "label": order_service.STATUS_LABELS[value],
                "sends_mail": value in status_service.MAIL_STATUSES,
            }
            for value in status_service.next_statuses(order.status)
        ],
    }


def list_orders(db: Session, status: str = FILTER_OPEN) -> dict:
    """Bestellungen nach Kunde gruppiert, chronologisch, plus Zähler je Filter."""
    orders = db.scalars(
        select(Order).options(selectinload(Order.items)).order_by(Order.ordered_at, Order.id)
    ).all()
    counts = {"all": len(orders)}
    for key, statuses in FILTERS.items():
        counts[key] = sum(order.status in statuses for order in orders)

    wanted = FILTERS.get(status)
    if wanted is not None:
        orders = [order for order in orders if order.status in wanted]

    user_ids = {order.user_id for order in orders}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    product_ids = {item.product_id for order in orders for item in order.items}
    products = (
        {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids)))} if product_ids else {}
    )
    order_ids = [order.id for order in orders]
    jobs = (
        {
            job.order_id: job
            for job in db.scalars(
                select(ProductionJob).options(selectinload(ProductionJob.files)).where(ProductionJob.order_id.in_(order_ids))
            )
        }
        if order_ids
        else {}
    )

    groups: dict[int, dict] = {}  # dict behält die Reihenfolge: älteste Bestellung zuerst
    for order in orders:
        user = users.get(order.user_id)
        deleted = user is None or customer_service.status_of(user) == customer_service.STATUS_DELETED
        group = groups.get(order.user_id)
        if group is None:
            group = groups[order.user_id] = {
                "customer_id": order.user_id,
                "customer_number": customer_service.customer_number(order.user_id),
                "name": _group_name(user),
                "account_deleted": deleted,
                "order_count": 0,
                "orders": [],
            }
        group["orders"].append(_order(order, products, deleted, jobs.get(order.id)))
        group["order_count"] += 1
    return {"groups": list(groups.values()), "counts": counts}


def order_view(db: Session, order: Order) -> dict:
    """Eine einzelne Bestellung wie in list_orders (z. B. nach einer Statusänderung, US12)."""
    user = db.get(User, order.user_id)
    deleted = user is None or customer_service.status_of(user) == customer_service.STATUS_DELETED
    product_ids = {item.product_id for item in order.items}
    products = (
        {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids)))} if product_ids else {}
    )
    job = db.scalar(
        select(ProductionJob).options(selectinload(ProductionJob.files)).where(ProductionJob.order_id == order.id)
    )
    return _order(order, products, deleted, job)


def _get_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise order_service.OrderNotFoundError()
    return order


def _read(key: str | None, detail: str = MSG_FILE_NOT_FOUND) -> bytes:
    content = storage.read_file(key) if key else None
    if content is None:
        raise FileNotFoundForOrderError(detail)
    return content


def _extension(key: str, fallback: str) -> str:
    name = key.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else fallback


def production_file(db: Session, order_id: int, file_id: int) -> tuple[bytes, str, str]:
    """Eine Produktionsdatei: (Inhalt, Content-Type, Dateiname). Fehlt sie: 404."""
    order = _get_order(db, order_id)
    file = db.get(ProductionFile, file_id)
    if file is None or file.job is None or file.job.order_id != order.id:
        raise FileNotFoundForOrderError()
    content = _read(file.file_path)
    ext = _extension(file.file_path, file.file_format.lower())
    filename = f"{order_service.order_number(order)}-platte-{file.sheet_number}.{ext}"
    return content, storage.content_type_for(file.file_path), filename


def production_package(db: Session, order_id: int) -> tuple[bytes, str, str]:
    """Das Produktionspaket (z. B. ZIP mit allen Dateien) einer Bestellung. Fehlt es: 404."""
    order = _get_order(db, order_id)
    job = db.scalar(select(ProductionJob).where(ProductionJob.order_id == order.id))
    key = job.package_path if job else None
    content = _read(key)
    filename = f"{order_service.order_number(order)}-produktionspaket.{_extension(key, 'zip')}"
    return content, storage.content_type_for(key), filename


def _image_key(image: CustomerImage) -> str | None:
    by_variant = {
        "processed": image.processed_path,
        "background_removed": image.background_removed_path,
        "original": image.original_path,
    }
    return by_variant.get(image.chosen_variant or "") or image.processed_path or image.background_removed_path or image.original_path


def item_image(db: Session, order_id: int, item_id: int) -> tuple[bytes, str]:
    """Das Kundenbild eines Artikels in der gewählten Variante: (Inhalt, Content-Type)."""
    order = _get_order(db, order_id)
    item = db.get(OrderItem, item_id)
    if item is None or item.order_id != order.id or item.customer_image_id is None:
        raise FileNotFoundForOrderError(MSG_IMAGE_NOT_FOUND)
    image = db.get(CustomerImage, item.customer_image_id)
    key = _image_key(image) if image else None
    content = _read(key, MSG_IMAGE_NOT_FOUND)
    return content, storage.content_type_for(key)
