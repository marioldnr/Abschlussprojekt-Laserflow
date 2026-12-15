"""Produkte anlegen und bearbeiten (US14: Produkte verwalten). Nur für Mitarbeiter und Admins.

Akzeptanzkriterien und Umsetzung:
    1. Beim Hinzufügen: Name, Produktbilder, Beschreibung, Maße, Preis und Produktart
       ("mit Kundenbild" oder "fertig") → create_product_with_files.
    2. Produkte mit Kundenbild: CAD-Vorlage (SVG/DXF), Gravurbereich und Lasereinstellungen.
       Fertige Produkte: ein vorhandenes Laserprogramm (Datei). Das Material wird nicht erfasst.
    3. Bearbeiten → update_product. Ausverkauft markieren gibt es schon (service.set_sold_out).
    4. Nie löschen, nur ausblenden (service.set_hidden, Rückfrage im Frontend). Hier gibt es
       bewusst keine Löschfunktion.
    5. Nur Mitarbeiter und Admins: dafür sorgt admin_router.py (require_employee).

Dateien liegen im Bildspeicher (app/storage.py), in der Datenbank steht nur der Schlüssel:
    products/<id>/bild-<zufall>.<endung>            Produktbilder (PNG, JPG, WebP)
    products/<id>/cad-vorlage-<zufall>.<endung>     CAD-Vorlage (SVG, DXF)
    products/<id>/laserprogramm-<zufall>.<endung>   Laserprogramm (LightBurn, G-Code, SVG, DXF, ZIP)
Hochgeladene Bilder liefert GET /api/products/images/<bild-id> aus (ProductResponse rechnet den
Schlüssel in diese Adresse um). Alte Bilder der Demodaten liegen weiter unter frontend/img/produkte/.

Entscheidungen (Sita, 15.12.2026):
    - Eine neue CAD-Vorlage oder ein neues Laserprogramm ersetzt die alte Datei in der Datenbank.
      Die alte Datei bleibt im Speicher liegen (frühere Bestellungen könnten sie noch brauchen).
    - Entfernte Produktbilder werden auch im Speicher gelöscht (keine Bestellung zeigt auf sie).
    - Wechselt die Produktart, werden die Felder der anderen Art geleert.
"""

import io
import secrets
from pathlib import Path

from sqlalchemy.orm import Session

from app import storage
from app.catalog import service
from app.catalog.models import Product, ProductImage

MB = 1024 * 1024
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
CAD_EXTENSIONS = (".svg", ".dxf")
PROGRAM_EXTENSIONS = (".lbrn", ".lbrn2", ".gcode", ".gc", ".nc", ".svg", ".dxf", ".zip")
MAX_IMAGE_BYTES = 5 * MB
MAX_FILE_BYTES = 10 * MB
MAX_IMAGES = 8

# Grenzen der Eingaben
NAME_MAX = 150
DESCRIPTION_MAX = 5000
SETTINGS_MAX = 2000
SIZE_MAX_MM = 2000
DEPTH_MAX_MM = 500
PRICE_MAX_CENT = 1_000_000  # 10.000 €

MSG_CHECK_FIELDS = "Bitte prüfe die markierten Felder."
MSG_REQUIRED = "Bitte ausfüllen."
MSG_NAME = f"Bitte einen Namen mit 2 bis {NAME_MAX} Zeichen eingeben."
MSG_DESCRIPTION = f"Bitte eine Beschreibung eingeben (höchstens {DESCRIPTION_MAX} Zeichen)."
MSG_SIZE = f"Bitte eine ganze Zahl zwischen 1 und {SIZE_MAX_MM} mm eingeben."
MSG_DEPTH = f"Bitte leer lassen oder eine ganze Zahl zwischen 1 und {DEPTH_MAX_MM} mm eingeben."
MSG_PRICE = "Bitte einen Preis zwischen 0,01 € und 10.000 € eingeben."
MSG_TYPE = "Bitte die Produktart wählen."
MSG_ENGRAVING = "Bitte den Gravurbereich angeben (ganze Zahl in mm)."
MSG_ENGRAVING_TOO_BIG = "Der Gravurbereich darf nicht größer als das Produkt sein."
MSG_SETTINGS = f"Bitte die Lasereinstellungen eingeben (höchstens {SETTINGS_MAX} Zeichen)."
MSG_CAD_MISSING = "Bitte eine CAD-Vorlage hochladen (SVG oder DXF)."
MSG_CAD_TYPE = "Die CAD-Vorlage muss eine SVG- oder DXF-Datei sein."
MSG_PROGRAM_MISSING = "Bitte das Laserprogramm hochladen."
MSG_PROGRAM_TYPE = "Erlaubt sind LightBurn (.lbrn, .lbrn2), G-Code (.gcode, .gc, .nc), SVG, DXF oder ZIP."
MSG_FILE_TOO_BIG = f"Die Datei darf höchstens {MAX_FILE_BYTES // MB} MB groß sein."
MSG_FILE_EMPTY = "Die Datei ist leer."
MSG_IMAGES_MISSING = "Bitte mindestens ein Produktbild hochladen."
MSG_IMAGES_TOO_MANY = f"Höchstens {MAX_IMAGES} Produktbilder."
MSG_IMAGE_TYPE = "Produktbilder müssen PNG, JPG oder WebP sein."
MSG_IMAGE_TOO_BIG = f"Ein Produktbild darf höchstens {MAX_IMAGE_BYTES // MB} MB groß sein."
MSG_IMAGE_BROKEN = "Ein Bild lässt sich nicht öffnen. Bitte eine andere Datei wählen."
MSG_FILE_NOT_FOUND = "Diese Datei gibt es nicht."


class ProductValidationError(service.CatalogError):
    """Eingaben fehlerhaft (422). ``detail`` = {"message": ..., "fields": {feld: meldung}}."""

    status_code = 422

    def __init__(self, fields: dict[str, str]):
        super().__init__({"message": MSG_CHECK_FIELDS, "fields": fields})
        self.fields = fields


class ProductFileNotFoundError(service.CatalogError):
    """Datei fehlt (404)."""

    status_code = 404


class Upload:
    """Eine hochgeladene Datei, unabhängig von FastAPI (damit die Tests einfach bleiben)."""

    def __init__(self, filename: str, content: bytes):
        self.filename = filename or ""
        self.content = content

    @property
    def extension(self) -> str:
        return Path(self.filename).suffix.lower()


# --------------------------------------------------------------------------- Prüfen


def _int(value, low: int, high: int) -> int | None:
    """Ganze Zahl im Bereich, sonst None. Leere Eingabe → None."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


def _text(value) -> str:
    return str(value or "").strip()


def _check_file(upload: Upload | None, extensions: tuple[str, ...], type_message: str) -> str | None:
    """Fehlermeldung für eine Datei oder None, wenn sie passt."""
    if upload.extension not in extensions:
        return type_message
    if not upload.content:
        return MSG_FILE_EMPTY
    if len(upload.content) > MAX_FILE_BYTES:
        return MSG_FILE_TOO_BIG
    return None


def _check_image(upload: Upload) -> str | None:
    if upload.extension not in IMAGE_EXTENSIONS:
        return MSG_IMAGE_TYPE
    if not upload.content:
        return MSG_FILE_EMPTY
    if len(upload.content) > MAX_IMAGE_BYTES:
        return MSG_IMAGE_TOO_BIG
    try:
        from PIL import Image

        with Image.open(io.BytesIO(upload.content)) as image:
            image.verify()
    except Exception:  # noqa: BLE001 – jede kaputte Datei soll dieselbe Meldung bekommen
        return MSG_IMAGE_BROKEN
    return None


def validate(
    data: dict,
    *,
    images: list[Upload],
    cad: Upload | None,
    program: Upload | None,
    existing: Product | None = None,
    remove_image_ids: set[int] = frozenset(),
) -> dict:
    """Prüft alle Eingaben und liefert die bereinigten Werte.

    Args:
        data: Formularfelder als Text (name, description, width_mm, height_mm, depth_mm,
            price_cent, product_type, engraving_width_mm, engraving_height_mm, laser_settings).
        images: neue Produktbilder.
        cad, program: neue Dateien oder None.
        existing: beim Bearbeiten das Produkt (dann dürfen Dateien fehlen, wenn es sie schon gibt).
        remove_image_ids: Bilder, die beim Bearbeiten entfernt werden sollen.

    Raises:
        ProductValidationError: mit allen Fehlern auf einmal (422).
    """
    errors: dict[str, str] = {}
    clean: dict = {}

    name = _text(data.get("name"))
    if not 2 <= len(name) <= NAME_MAX:
        errors["name"] = MSG_NAME
    clean["name"] = name

    description = _text(data.get("description"))
    if not description or len(description) > DESCRIPTION_MAX:
        errors["description"] = MSG_DESCRIPTION
    clean["description"] = description

    for field in ("width_mm", "height_mm"):
        clean[field] = _int(data.get(field), 1, SIZE_MAX_MM)
        if clean[field] is None:
            errors[field] = MSG_SIZE
    depth_text = _text(data.get("depth_mm"))
    clean["depth_mm"] = _int(depth_text, 1, DEPTH_MAX_MM) if depth_text else None
    if depth_text and clean["depth_mm"] is None:
        errors["depth_mm"] = MSG_DEPTH

    clean["price_cent"] = _int(data.get("price_cent"), 1, PRICE_MAX_CENT)
    if clean["price_cent"] is None:
        errors["price_cent"] = MSG_PRICE

    product_type = _text(data.get("product_type"))
    if product_type not in service.PRODUCT_TYPES:
        errors["product_type"] = MSG_TYPE
    clean["product_type"] = product_type

    if product_type == service.PRODUCT_TYPE_CUSTOMER_IMAGE:
        for field, size in (("engraving_width_mm", "width_mm"), ("engraving_height_mm", "height_mm")):
            clean[field] = _int(data.get(field), 1, SIZE_MAX_MM)
            if clean[field] is None:
                errors[field] = MSG_ENGRAVING
            elif clean[size] is not None and clean[field] > clean[size]:
                errors[field] = MSG_ENGRAVING_TOO_BIG
        settings = _text(data.get("laser_settings"))
        if not settings or len(settings) > SETTINGS_MAX:
            errors["laser_settings"] = MSG_SETTINGS
        clean["laser_settings"] = settings
        if cad is not None:
            if message := _check_file(cad, CAD_EXTENSIONS, MSG_CAD_TYPE):
                errors["cad_template"] = message
        elif not (existing and existing.cad_template_path):
            errors["cad_template"] = MSG_CAD_MISSING
    elif product_type == service.PRODUCT_TYPE_FINISHED:
        clean.update(engraving_width_mm=None, engraving_height_mm=None, laser_settings=None)
        if program is not None:
            if message := _check_file(program, PROGRAM_EXTENSIONS, MSG_PROGRAM_TYPE):
                errors["laser_program"] = message
        elif not (existing and existing.laser_program_path):
            errors["laser_program"] = MSG_PROGRAM_MISSING

    kept = [image for image in (existing.images if existing else []) if image.id not in remove_image_ids]
    if len(kept) + len(images) == 0:
        errors["images"] = MSG_IMAGES_MISSING
    elif len(kept) + len(images) > MAX_IMAGES:
        errors["images"] = MSG_IMAGES_TOO_MANY
    else:
        for upload in images:
            if message := _check_image(upload):
                errors["images"] = message
                break

    if errors:
        raise ProductValidationError(errors)
    return clean


# --------------------------------------------------------------------------- Speichern


def _key(product_id: int, kind: str, extension: str) -> str:
    return f"products/{product_id}/{kind}-{secrets.token_hex(6)}{extension}"


def _save(product_id: int, kind: str, upload: Upload) -> str:
    key = _key(product_id, kind, ".jpg" if upload.extension == ".jpeg" else upload.extension)
    storage.save_file(key, upload.content)
    return key


def _store_files(product: Product, images: list[Upload], cad: Upload | None, program: Upload | None) -> None:
    next_order = max((image.sort_order for image in product.images), default=-1) + 1
    for offset, upload in enumerate(images):
        product.images.append(ProductImage(file_path=_save(product.id, "bild", upload), sort_order=next_order + offset))
    if cad is not None and product.product_type == service.PRODUCT_TYPE_CUSTOMER_IMAGE:
        product.cad_template_path = _save(product.id, "cad-vorlage", cad)
    if program is not None and product.product_type == service.PRODUCT_TYPE_FINISHED:
        product.laser_program_path = _save(product.id, "laserprogramm", program)


def create_product_with_files(
    db: Session, data: dict, *, images: list[Upload], cad: Upload | None = None, program: Upload | None = None
) -> Product:
    """Legt ein neues Produkt mit Bildern und Dateien an (sichtbar, nicht ausverkauft)."""
    clean = validate(data, images=images, cad=cad, program=program)
    product = Product(**clean)
    db.add(product)
    db.flush()  # ID für die Speicher-Schlüssel
    _store_files(product, images, cad, program)
    db.commit()
    db.refresh(product)
    return product


def update_product(
    db: Session,
    product_id: int,
    data: dict,
    *,
    images: list[Upload] = (),
    cad: Upload | None = None,
    program: Upload | None = None,
    remove_image_ids: set[int] = frozenset(),
) -> Product:
    """Ändert ein Produkt. Fehlende Dateien bleiben, wie sie sind; neue Bilder kommen hinten dazu."""
    product = service.get_product(db, product_id)
    images = list(images)
    clean = validate(data, images=images, cad=cad, program=program, existing=product,
                     remove_image_ids=set(remove_image_ids))
    for field, value in clean.items():
        setattr(product, field, value)
    if product.product_type == service.PRODUCT_TYPE_CUSTOMER_IMAGE:
        product.laser_program_path = None
    else:
        product.cad_template_path = None

    for image in [image for image in product.images if image.id in remove_image_ids]:
        if image.file_path.startswith("products/"):
            storage.delete_file(image.file_path)
        product.images.remove(image)
        db.delete(image)
    for index, image in enumerate(sorted(product.images, key=lambda i: (i.sort_order, i.id))):
        image.sort_order = index
    _store_files(product, images, cad, program)
    db.commit()
    db.refresh(product)
    return product


# --------------------------------------------------------------------------- Auslesen


def image_file(db: Session, image_id: int) -> tuple[bytes, str]:
    """Ein hochgeladenes Produktbild (Inhalt, Content-Type) für den Katalog."""
    image = db.get(ProductImage, image_id)
    if image is None or not image.file_path.startswith("products/"):
        raise ProductFileNotFoundError(MSG_FILE_NOT_FOUND)
    content = storage.read_file(image.file_path)
    if content is None:
        raise ProductFileNotFoundError(MSG_FILE_NOT_FOUND)
    return content, storage.content_type_for(image.file_path)


def product_file(db: Session, product_id: int, kind: str) -> tuple[bytes, str]:
    """CAD-Vorlage ("cad") oder Laserprogramm ("program") als (Inhalt, Dateiname)."""
    product = service.get_product(db, product_id)
    key = product.cad_template_path if kind == "cad" else product.laser_program_path
    content = storage.read_file(key) if key else None
    if content is None:
        raise ProductFileNotFoundError(MSG_FILE_NOT_FOUND)
    label = "cad-vorlage" if kind == "cad" else "laserprogramm"
    return content, f"produkt-{product.id}-{label}{Path(key).suffix.lower()}"


def file_name(key: str | None) -> str | None:
    """Anzeigename einer gespeicherten Datei (nur die Endung ist interessant), z. B. "SVG"."""
    if not key:
        return None
    return Path(key).suffix.lstrip(".").upper() or "Datei"
