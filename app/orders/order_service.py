"""Kasse und Bestellung abschließen (US07 Task 4 und 5).

Ablauf von place_order():
    1. Eingaben prüfen: Lieferadresse, ggf. abweichende Rechnungsadresse, Zahlungsart.
       Gleiche Regeln wie bei Registrierung und "Mein Konto" (validation.PROFILE_RULES).
    2. Warenkorb prüfen: nicht leer, alle Produkte noch bestellbar.
    3. Bestellung anlegen mit Status "ordered" (in der Oberfläche: "eingegangen").
       Adressen und Stückpreise werden KOPIERT, damit spätere Änderungen an Konto oder
       Produkt die Bestellung nicht verändern.
    4. Produktionsauftrag anlegen (Status "pending", US08 #8). Die Bezahlung ist der
       verbindliche Freigabepunkt; die laserfertigen Dateien erzeugt später US08.
    5. Auf Wunsch Anrede, Name und Lieferadresse ins Konto übernehmen ("save_address").
    6. Warenkorb leeren. Schritte 3 bis 6 laufen in EINER Transaktion: entweder alles
       oder nichts.
    7. Rechnung als PDF erstellen und in der Bestellung vermerken (invoice_service.py, US09).

Bezahlung wird nur simuliert (CLAUDE.md, Abschnitt 6): Die Kasse zeigt bei PayPal ein
Bezahlfenster als Simulation, erst danach wird die Bestellung gespeichert. Bei
Banküberweisung wird sofort gespeichert, die Bestätigung zeigt die Überweisungsdaten.

Geliefert wird nur innerhalb Deutschlands (Entscheidung 01.12.2026, Sita). Das sichert
die Prüfung auf eine fünfstellige deutsche Postleitzahl, das Land ist fest "Deutschland".
"""

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts.models import Address, User
from app.accounts.validation import PROFILE_RULES, validate_fields
from app.catalog.models import Product
from app.catalog.schemas import image_url
from app.catalog.service import PRODUCT_TYPE_CUSTOMER_IMAGE
from app.orders.models import CartItem, Order, OrderItem
from app.orders.order_schemas import AddressResponse, OrderItemResponse, OrderResponse
from app.production.models import ProductionJob

# Erlaubte Zahlungsarten (Wert in orders.payment_method) und ihre Anzeige.
PAYMENT_METHODS = {"paypal": "PayPal", "bank_transfer": "Banküberweisung"}

# Status einer Bestellung (Werte laut orders.models.Order) und ihre Anzeige.
STATUS_ORDERED = "ordered"
STATUS_LABELS = {
    "ordered": "eingegangen",
    "paid": "bezahlt",
    "in_production": "in Bearbeitung",
    "finished": "Fertig",  # US12
    "shipped": "versendet",
    "cancelled": "storniert",
}

# Voraussichtliche Lieferung laut US09: Bestelltag + 3 Werktage Produktion + 2 Werktage Versand
# (Montag bis Freitag). Feiertage zählen (noch) als Werktag.
PRODUCTION_BUSINESS_DAYS = 3
SHIPPING_BUSINESS_DAYS = 2
DELIVERY_BUSINESS_DAYS = PRODUCTION_BUSINESS_DAYS + SHIPPING_BUSINESS_DAYS

# Nur Lieferungen innerhalb Deutschlands (Entscheidung 01.12.2026).
COUNTRY = "Deutschland"

# Anrede (Wert in orders.ship_salutation / bill_salutation und users.salutation) und ihre
# Bezeichnung in der Auswahl. Entscheidung 08.12.2026 (Sita): Pflichtfeld mit vier Optionen.
SALUTATIONS = {"frau": "Frau", "herr": "Herr", "divers": "Divers", "keine": "Keine Angabe"}
# Nur diese Anreden stehen vor dem Namen (Bestätigung, Rechnung). Bei "Divers" und
# "Keine Angabe" steht nur der Name, wie in Briefanschriften üblich.
SALUTATIONS_IN_ADDRESS = {"frau": "Frau", "herr": "Herr"}

# Status eines neuen Produktionsauftrags (Werte laut production.models.ProductionJob).
PRODUCTION_PENDING = "pending"

MSG_PAYMENT_MISSING = "Bitte wähle eine Zahlungsart."
MSG_SALUTATION_MISSING = "Bitte wähle eine Anrede."
MSG_CART_EMPTY = "Dein Warenkorb ist leer."
MSG_UNAVAILABLE = "Diese Artikel sind nicht mehr bestellbar: {names}. Bitte entferne sie aus dem Warenkorb."
MSG_ORDER_NOT_FOUND = "Diese Bestellung gibt es nicht."

# Präfixe der Feldnamen in Fehlermeldungen, z. B. "ship_postal_code". Das Kassenformular
# benutzt genau diese Namen, so landet jede Meldung unter dem richtigen Feld.
SHIP_PREFIX = "ship_"
BILL_PREFIX = "bill_"


# --------------------------------------------------------------------------- Fehler


class OrderError(Exception):
    """Basis für erwartete Fehler bei der Bestellung. ``status_code`` gibt der Router weiter."""

    status_code = 400

    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


class OrderFieldError(OrderError):
    """Eingaben im Kassenformular sind ungültig (422).

    ``detail`` hat das Format, das auch FastAPI und "Mein Konto" benutzen:
    [{"loc": ["body", "<feld>"], "msg": "<meldung>"}, ...].
    """

    status_code = 422

    def __init__(self, errors: dict[str, str]):
        super().__init__([{"loc": ["body", field], "msg": message} for field, message in errors.items()])
        self.errors = errors


class EmptyCartError(OrderError):
    """Im Warenkorb liegt nichts (409)."""

    status_code = 409

    def __init__(self):
        super().__init__(MSG_CART_EMPTY)


class UnavailableItemsError(OrderError):
    """Mindestens ein Produkt ist ausverkauft, ausgeblendet oder ohne Kundenbild (409)."""

    status_code = 409

    def __init__(self, names: list[str]):
        super().__init__(MSG_UNAVAILABLE.format(names=", ".join(names)))
        self.names = names


class OrderNotFoundError(OrderError):
    """Bestellung fehlt oder gehört einem anderen Kunden (404, wie beim Warenkorb)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_ORDER_NOT_FOUND)


# --------------------------------------------------------------------------- Hilfen


def add_business_days(start: date, days: int) -> date:
    """Zählt Werktage (Montag bis Freitag) ab ``start`` weiter.

    Beispiel: Freitag + 1 Werktag = Montag. Feiertage werden nicht berücksichtigt.

    Args:
        start: Ausgangstag (zählt selbst nicht mit).
        days: Anzahl Werktage, mindestens 0.

    Returns:
        Das Datum nach ``days`` Werktagen.
    """
    result = start
    remaining = days
    while remaining > 0:
        result += timedelta(days=1)
        if result.weekday() < 5:  # 0 = Montag ... 4 = Freitag
            remaining -= 1
    return result


def salutation_label(value: str | None) -> str:
    """Anrede für Anschrift und Rechnung: "Frau", "Herr" oder "" (Divers, Keine Angabe, leer)."""
    return SALUTATIONS_IN_ADDRESS.get(value or "", "")


def _validate_address(address: dict) -> dict[str, str]:
    """Prüft eine Adresse: Anrede plus dieselben Regeln wie bei Registrierung und "Mein Konto"."""
    errors = {}
    if address.get("salutation") not in SALUTATIONS:
        errors["salutation"] = MSG_SALUTATION_MISSING
    errors.update(validate_fields(address, PROFILE_RULES))
    return errors


def validate_order_input(data: dict) -> dict[str, str]:
    """Prüft das Kassenformular.

    Args:
        data: Eingaben wie OrderCreateRequest.model_dump().

    Returns:
        Feldname (z. B. "ship_salutation", "ship_city", "bill_postal_code", "payment_method")
        → Meldung. Leer, wenn alles gültig ist.
    """
    errors = {}
    for field, message in _validate_address(data.get("shipping") or {}).items():
        errors[SHIP_PREFIX + field] = message
    if not data.get("billing_same_as_shipping", True):
        for field, message in _validate_address(data.get("billing") or {}).items():
            errors[BILL_PREFIX + field] = message
    if data.get("payment_method") not in PAYMENT_METHODS:
        errors["payment_method"] = MSG_PAYMENT_MISSING
    return errors


def _clean_address(address: dict) -> dict:
    """Adresse ohne überflüssige Leerzeichen; Straße und Hausnummer wie im Konto zusammen."""
    return {
        "salutation": address["salutation"],
        "first_name": address["first_name"].strip(),
        "last_name": address["last_name"].strip(),
        "street": f"{address['street'].strip()} {address['house_number'].strip()}",
        "postal_code": address["postal_code"].strip(),
        "city": address["city"].strip(),
    }


def _save_to_account(user: User, address: dict) -> None:
    """Übernimmt Anrede, Name und Lieferadresse ins Konto (Häkchen an der Kasse).

    Gleiche Speicherform wie "Mein Konto" (account_service.update_profile): Straße und
    Hausnummer zusammen in addresses.street. Kein Commit hier, das macht place_order
    gemeinsam mit der Bestellung.
    """
    user.salutation = address["salutation"]
    user.first_name = address["first_name"]
    user.last_name = address["last_name"]
    account_address = next((entry for entry in user.addresses if entry.type == "shipping"), None)
    if account_address is None:
        account_address = Address(type="shipping", street="", postal_code="", city="")
        user.addresses.append(account_address)
    account_address.street = address["street"]
    account_address.postal_code = address["postal_code"]
    account_address.city = address["city"]


def _is_orderable(product: Product | None, item: CartItem) -> bool:
    """Darf diese Warenkorb-Position bestellt werden?"""
    if product is None or product.is_hidden or product.is_sold_out:
        return False
    # Produkte mit Kundenbild nur mit Bild (wird mit US07 Task 3 im Warenkorb gesetzt).
    if product.product_type == PRODUCT_TYPE_CUSTOMER_IMAGE and item.customer_image_id is None:
        return False
    return True


# --------------------------------------------------------------------------- Bestellen


def place_order(db: Session, user: User, data: dict, today: date | None = None) -> Order:
    """Schließt die Bestellung ab: prüfen, Bestellung und Produktionsauftrag speichern,
    ggf. Adresse ins Konto übernehmen, Warenkorb leeren.

    Args:
        db: Datenbank-Session.
        user: der angemeldete Kunde.
        data: Eingaben wie OrderCreateRequest.model_dump().
        today: nur für Tests; sonst der heutige Tag (für das Lieferdatum).

    Returns:
        Die gespeicherte Bestellung (Status "ordered") mit Produktionsauftrag ("pending").

    Raises:
        OrderFieldError: Adresse oder Zahlungsart ungültig (422).
        EmptyCartError: Warenkorb ist leer (409).
        UnavailableItemsError: mindestens ein Artikel ist nicht mehr bestellbar (409).
    """
    errors = validate_order_input(data)
    if errors:
        raise OrderFieldError(errors)

    cart_items = db.scalars(select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.id)).all()
    if not cart_items:
        raise EmptyCartError()

    products = {item.id: db.get(Product, item.product_id) for item in cart_items}
    unavailable = [
        products[item.id].name if products[item.id] else f"Produkt {item.product_id}"
        for item in cart_items
        if not _is_orderable(products[item.id], item)
    ]
    if unavailable:
        raise UnavailableItemsError(unavailable)

    shipping = _clean_address(data["shipping"])
    billing = shipping if data.get("billing_same_as_shipping", True) else _clean_address(data["billing"])
    order_day = today or date.today()

    order = Order(
        user_id=user.id,
        status=STATUS_ORDERED,
        payment_method=data["payment_method"],
        expected_delivery=add_business_days(order_day, DELIVERY_BUSINESS_DAYS),
        total_cent=sum(products[item.id].price_cent * item.quantity for item in cart_items),
        **{f"ship_{key}": value for key, value in shipping.items()},
        **{f"bill_{key}": value for key, value in billing.items()},
    )
    for item in cart_items:
        order.items.append(
            OrderItem(
                product_id=item.product_id,
                customer_image_id=item.customer_image_id,
                quantity=item.quantity,
                unit_price_cent=products[item.id].price_cent,  # Preis von heute festschreiben
            )
        )
    db.add(order)
    db.flush()  # vergibt order.id für den Produktionsauftrag

    # Bezahlen ist der verbindliche Freigabepunkt: ab jetzt gibt es einen Produktionsauftrag.
    # Die Menge steht in order_items.quantity; bei Menge > 1 wird dieselbe Bildkonfiguration
    # (order_items.customer_image_id) so oft produziert. Die Dateien erzeugt US08.
    db.add(ProductionJob(order_id=order.id, status=PRODUCTION_PENDING))

    if data.get("save_address"):
        _save_to_account(user, shipping)

    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()  # Bestellung, Produktionsauftrag, Konto und leerer Warenkorb gemeinsam, oder gar nichts

    # Rechnung nach der (simulierten) Bezahlung erstellen (US09 Task 3). Ein Fehler dabei
    # macht die Bestellung nicht ungültig; die Rechnung wird dann beim ersten Abruf nachgeholt.
    # Import hier statt oben, weil invoice_service seinerseits order_service benutzt.
    from app.orders import invoice_service

    invoice_service.create_invoice_safely(db, order)
    return order


# --------------------------------------------------------------------------- Lesen


def get_order(db: Session, user: User, order_id: int) -> Order:
    """Eine eigene Bestellung.

    Raises:
        OrderNotFoundError: Bestellung fehlt oder gehört jemand anderem (404).
    """
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise OrderNotFoundError()
    return order


def order_number(order: Order) -> str:
    """Bestellnummer für Anzeige und Verwendungszweck, z. B. "LF-000042"."""
    return f"LF-{order.id:06d}"


def _address(order: Order, prefix: str) -> AddressResponse:
    return AddressResponse(
        salutation=salutation_label(getattr(order, f"{prefix}salutation")),
        first_name=getattr(order, f"{prefix}first_name"),
        last_name=getattr(order, f"{prefix}last_name"),
        street=getattr(order, f"{prefix}street"),
        postal_code=getattr(order, f"{prefix}postal_code"),
        city=getattr(order, f"{prefix}city"),
        country=COUNTRY,
    )


def to_response(db: Session, order: Order) -> OrderResponse:
    """Baut die Antwort für die Bestellbestätigung.

    Preise kommen aus der Bestellung (order_items.unit_price_cent), nicht aus dem Produkt.
    Nur Name und Bild werden aus dem Produkt gelesen, weil order_items sie nicht speichert.
    """
    items = []
    for item in order.items:
        product = db.get(Product, item.product_id)
        items.append(
            OrderItemResponse(
                product_id=item.product_id,
                name=product.name if product else f"Produkt {item.product_id}",
                quantity=item.quantity,
                unit_price_cent=item.unit_price_cent,
                line_total_cent=item.unit_price_cent * item.quantity,
                image=image_url(product.images[0]) if product and product.images else None,  # US14
            )
        )
    shipping = _address(order, SHIP_PREFIX)
    billing = _address(order, BILL_PREFIX)
    return OrderResponse(
        id=order.id,
        order_number=order_number(order),
        status=order.status,
        status_label=STATUS_LABELS.get(order.status, order.status),
        ordered_at=order.ordered_at,
        expected_delivery=order.expected_delivery,
        payment_method=order.payment_method,
        payment_label=PAYMENT_METHODS.get(order.payment_method or "", "–"),
        total_cent=order.total_cent,
        item_count=sum(item.quantity for item in items),
        billing_same_as_shipping=shipping == billing,
        shipping=shipping,
        billing=billing,
        items=items,
        invoice_url=f"/api/orders/{order.id}/invoice",
    )
