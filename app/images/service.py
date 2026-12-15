"""Logik des Moduls images: Kundenbilder hochladen und abrufen (US04).

Ablauf beim Hochladen (siehe upload_image):
    1. Produkt prüfen (muss existieren, sichtbar sein und einen Gravurbereich haben)
    2. Datei prüfen (nicht leer, höchstens 5 MB, JPEG oder PNG)
    3. Bildqualität prüfen (app/images/quality.py): Auflösung hart, Kontrast und Schärfe als Warnung
    4. Datei über app/storage.py speichern (Neon Object Storage oder lokal)
    5. Eintrag in customer_images mit Status "uploaded" und ggf. Warnungen anlegen

Freistellen (US05) ist ein eigener Aufruf nach dem Upload (remove_background_for):
Hauptmotiv erkennen, Hintergrund entfernen, Ergebnis als Variante speichern. Die gewählte
Variante (chosen_variant) gilt später für alle Stück (US07).
"""

import logging
import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import storage
from app.accounts.models import User
from app.catalog.models import Product
from app.images import background, quality, selection
from app.images.models import CustomerImage
from app.orders.models import CartItem, OrderItem

# Gleicher Name wie in background.py, damit alle Meldungen der Bildaufbereitung im Terminal erscheinen.
logger = logging.getLogger("uvicorn.error.laserflow")

# Höchstgröße laut Akzeptanzkriterium von US04. Genau 5 MB sind noch erlaubt.
MAX_BYTES = 5 * 1024 * 1024

MSG_EMPTY = "Die Datei ist leer."
MSG_SIZE = f"Das Bild darf höchstens {MAX_BYTES // (1024 * 1024)} MB groß sein."
MSG_TYPE = "Bitte wähle ein Bild im Format JPEG oder PNG."
MSG_PRODUCT_NOT_FOUND = "Dieses Produkt gibt es nicht."
MSG_IMAGE_NOT_FOUND = "Dieses Bild gibt es nicht."
MSG_NO_UPLOAD = quality.MSG_NO_ENGRAVING_AREA
MSG_NO_MOTIF = "Wir konnten kein eindeutiges Motiv erkennen. Wir arbeiten mit deinem Originalbild weiter."
MSG_VARIANT = "Diese Bildvariante gibt es nicht."
MSG_NO_BACKGROUND_REMOVED = "Für dieses Bild gibt es keine freigestellte Variante."
MSG_BACKGROUND_UNAVAILABLE = (
    "Die Bildaufbereitung ist gerade nicht verfügbar. Wir arbeiten mit deinem Originalbild weiter."
)
MSG_EMPTY_SELECTION = "Mit dieser Auswahl bleibt nichts zum Gravieren übrig."

# Trennzeichen, wenn mehrere Warnungen in der Spalte quality_warning stehen
WARNING_SEPARATOR = "; "

STATUS_UPLOADED = "uploaded"
STATUS_READY = "ready"
# Bild wurde nach Ablauf der Löschfrist gelöscht: Dateien sind weg, der Eintrag bleibt
# (Löschen nur per Flag, siehe CLAUDE.md). Für den Kunden verhält es sich wie "nicht gefunden".
STATUS_DELETED = "deleted"

# Löschfrist (Datenschutz): Kundenbilder, die nach so vielen Tagen weder im Warenkorb noch
# in einer Bestellung stecken, werden gelöscht. Warum: Kundenfotos zeigen oft Personen und
# sollen nicht länger als nötig gespeichert bleiben (Datensparsamkeit, DSGVO).
IMAGE_RETENTION_DAYS = 7

# Bildvarianten, die der Kunde wählen kann (Spalte chosen_variant in customer_images)
VARIANT_ORIGINAL = "original"
VARIANT_BACKGROUND_REMOVED = "background_removed"
VARIANTS = (VARIANT_ORIGINAL, VARIANT_BACKGROUND_REMOVED)


# --------------------------------------------------------------------------- Fehler


class ImageError(Exception):
    """Basis für alle erwarteten Fehler in diesem Modul.

    Attributes:
        status_code: passender HTTP-Status (der Router gibt ihn weiter).
        detail: Meldung für das Frontend (Text oder Liste von Feldfehlern).
    """

    status_code = 400

    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


class ImageValidationError(ImageError):
    """Die hochgeladene Datei ist ungültig (422).

    ``detail`` hat dasselbe Format wie bei den Formularen im Modul accounts:
    [{"loc": ["body", "image"], "msg": "<meldung>"}]. So zeigt das Frontend die Meldung
    an der gleichen Stelle wie alle anderen Feldfehler.
    """

    status_code = 422

    def __init__(self, message: str):
        super().__init__([{"loc": ["body", "image"], "msg": message}])
        self.message = message


class ProductNotFoundError(ImageError):
    """Das Produkt gibt es nicht oder es ist ausgeblendet (404)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_PRODUCT_NOT_FOUND)


class ProductNotUploadableError(ImageError):
    """Das Produkt hat keinen Gravurbereich, ein Kundenbild ist dafür nicht möglich (404)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_NO_UPLOAD)


class ImageNotFoundError(ImageError):
    """Das Bild gibt es nicht oder es gehört einem anderen Kunden (404)."""

    status_code = 404

    def __init__(self):
        super().__init__(MSG_IMAGE_NOT_FOUND)


class VariantError(ImageError):
    """Die gewünschte Bildvariante gibt es nicht (422).

    ``detail`` im Format der Feldfehler, Feld ist "variant" (siehe ImageValidationError).
    """

    status_code = 422

    def __init__(self):
        super().__init__([{"loc": ["body", "variant"], "msg": MSG_VARIANT}])


class NoBackgroundRemovedError(ImageError):
    """Die freigestellte Variante wurde nicht erzeugt (kein Motiv) und kann nicht gewählt werden (409)."""

    status_code = 409

    def __init__(self):
        super().__init__(MSG_NO_BACKGROUND_REMOVED)


class EmptySelectionError(ImageError):
    """Nach der Auswahl bleibt nichts übrig (422). Das Bild bleibt unverändert.

    ``detail`` im Feldformat, Feld ist "points" (siehe ImageValidationError).
    """

    status_code = 422

    def __init__(self):
        super().__init__([{"loc": ["body", "points"], "msg": MSG_EMPTY_SELECTION}])


class BackgroundRemovalError(ImageError):
    """Das KI-Modell konnte den Hintergrund nicht entfernen (503).

    Das Bild bleibt mit dem Original nutzbar. Der Service speichert vorher
    chosen_variant = "original", der Aufrufer muss also nichts nachholen.
    """

    status_code = 503

    def __init__(self):
        super().__init__(MSG_BACKGROUND_UNAVAILABLE)


# --------------------------------------------------------------------------- Prüfung


def detect_image_type(content: bytes) -> str | None:
    """Erkennt JPEG oder PNG an den ersten Bytes der Datei ("Magic Bytes").

    Warum nicht Dateiendung oder Content-Type: Beides schickt der Browser mit und lässt
    sich beliebig fälschen. Die ersten Bytes gehören zum Dateiformat selbst.

    Returns:
        "jpg" oder "png", sonst None.
    """
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    return None


def validate_file(content: bytes) -> str:
    """Prüft die Datei, bevor sie gespeichert wird (US04 Task 2).

    Reihenfolge: leer → zu groß → falscher Typ. Die Größe zuerst, damit eine riesige
    Datei nicht noch untersucht wird.

    Returns:
        Dateiendung für den Speicher-Schlüssel ("jpg" oder "png").

    Raises:
        ImageValidationError: Datei leer, größer als 5 MB oder kein JPEG/PNG.
    """
    if not content:
        raise ImageValidationError(MSG_EMPTY)
    if len(content) > MAX_BYTES:
        raise ImageValidationError(MSG_SIZE)
    extension = detect_image_type(content)
    if extension is None:
        raise ImageValidationError(MSG_TYPE)
    return extension


# --------------------------------------------------------------------------- Hochladen und abrufen


@dataclass
class UploadResult:
    """Ergebnis eines Uploads: der neue Datenbank-Eintrag und die Messwerte der Prüfung.

    ``quality.needs_upscale`` wird nicht gespeichert (keine eigene Spalte). US06 rechnet
    den Faktor beim Aufbereiten aus Bild und Produkt selbst neu aus.
    """

    image: CustomerImage
    quality: quality.QualityResult


def upload_image(db: Session, user: User, product_id: int, content: bytes) -> UploadResult:
    """Prüft und speichert ein Kundenbild für ein Produkt (US04 Task 1 bis 3).

    Die Datei kommt unverändert in den Bildspeicher, in der Datenbank steht nur der
    Schlüssel (z. B. ``customer-images/3-a1b2c3d4e5f60718.png``). Der Zufallsteil
    verhindert, dass zwei Uploads denselben Namen bekommen.
    Gespeichert wird erst, wenn alle harten Prüfungen bestanden sind. Warnungen
    (Kontrast, Schärfe) stehen danach in ``quality_warning``, getrennt mit "; ".

    Args:
        db: Datenbank-Session.
        user: angemeldetes Konto.
        product_id: Produkt, auf das graviert werden soll.
        content: Inhalt der Datei.

    Returns:
        UploadResult mit dem neuen Eintrag (Status "uploaded") und den Messwerten.

    Raises:
        ProductNotFoundError: Produkt fehlt oder ist ausgeblendet.
        ProductNotUploadableError: Produkt hat keinen Gravurbereich.
        ImageValidationError: Datei ungültig (siehe validate_file), nicht lesbar oder
            so klein, dass auch Hochskalieren nicht reicht (Meldung nennt die Mindestgröße).
    """
    # Bei jedem Upload abgelaufene Bilder aufräumen. Warum hier: So läuft die Löschfrist
    # ohne eigenen Zeitplaner und ohne Änderung an app/main.py. Ein Fehler beim Aufräumen
    # darf den Upload des Kunden nie verhindern.
    try:
        purge_expired_images(db)
    except Exception:  # noqa: BLE001 - Aufräumen ist Nebensache, Upload geht vor
        db.rollback()
        logger.exception("Aufräumen abgelaufener Kundenbilder fehlgeschlagen")

    product = db.get(Product, product_id)
    if product is None or product.is_hidden:
        raise ProductNotFoundError()
    try:
        quality.target_size(product.engraving_width_mm, product.engraving_height_mm)
    except quality.NoEngravingAreaError as error:
        raise ProductNotUploadableError() from error

    extension = validate_file(content)
    try:
        result = quality.check_quality(content, product.engraving_width_mm, product.engraving_height_mm)
    except (quality.ResolutionTooLowError, quality.UnreadableImageError) as error:
        raise ImageValidationError(error.message) from error

    key = f"customer-images/{user.id}-{secrets.token_hex(8)}.{extension}"
    storage.save_file(key, content)
    # Das Freistellen kommt meist direkt danach. Das Original ist dann schon im Speicher,
    # es muss nicht erst wieder aus Neon geladen werden.
    _remember(key, content)

    image = CustomerImage(
        user_id=user.id,
        product_id=product.id,
        original_path=key,
        status=STATUS_UPLOADED,
        quality_warning=WARNING_SEPARATOR.join(result.warnings) or None,
    )
    db.add(image)
    db.commit()
    db.refresh(image)
    # Modelle im Hintergrund vorwärmen: Der Kunde sieht jetzt das Ergebnis des Uploads und
    # klickt danach. Bis dahin sind die Modelle geladen (siehe _start_warm_up).
    _start_warm_up()
    return UploadResult(image=image, quality=result)


def get_own_image(db: Session, user: User, image_id: int) -> CustomerImage:
    """Liefert ein Bild, aber nur, wenn es dem angemeldeten Kunden gehört.

    Warum 404 statt 403 bei fremden Bildern: So erfährt niemand, ob es ein Bild mit
    dieser Nummer überhaupt gibt.

    Raises:
        ImageNotFoundError: Bild fehlt, gehört jemand anderem oder wurde nach der
            Löschfrist gelöscht.
    """
    image = db.get(CustomerImage, image_id)
    if image is None or image.user_id != user.id or image.status == STATUS_DELETED:
        raise ImageNotFoundError()
    return image


# Zuletzt gelesene Originale im Arbeitsspeicher (Pfad -> Bytes), höchstens ORIGINAL_CACHE_SIZE.
# Warum: Bei der Auswahl per Klick wird das Original bei jedem Klick gebraucht. Liegt es in
# Neon, müsste es jedes Mal neu über das Netz geladen werden (bis 5 MB). Originale ändern sich
# nie (jeder Upload hat einen eigenen Pfad), deshalb kann der Inhalt nie veralten.
# Der Zwischenspeicher gilt pro Serverprozess: Nach einem Neustart wird einmal aus Neon geladen.
ORIGINAL_CACHE_SIZE = 8
_original_cache: "OrderedDict[str, bytes]" = OrderedDict()
_original_cache_lock = threading.Lock()

# Zuletzt erzeugte Freistellbilder (Pfad -> PNG-Bytes), höchstens CUTOUT_CACHE_SIZE.
# Warum: Die Vorschau holt das Freistellbild nach jedem Klick ab. Ohne Zwischenspeicher wäre
# das jedes Mal ein Download aus Neon (bis mehrere MB).
CUTOUT_CACHE_SIZE = 8
_cutout_cache: "OrderedDict[str, bytes]" = OrderedDict()
_cutout_cache_lock = threading.Lock()

# Vorwärmen der KI-Modelle beim Hochladen (siehe _start_warm_up). Tests schalten es ab.
WARM_UP_ENABLED = True
_warm_up_started = False
_warm_up_lock = threading.Lock()


def _put(cache: OrderedDict, lock: threading.Lock, limit: int, path: str, content: bytes) -> None:
    """Legt einen Eintrag in einen LRU-Zwischenspeicher und wirft die ältesten Einträge raus."""
    with lock:
        cache[path] = content
        cache.move_to_end(path)
        while len(cache) > limit:
            cache.popitem(last=False)  # das am längsten nicht genutzte Bild fliegt raus


def _remember(path: str, content: bytes) -> None:
    """Merkt sich den Inhalt eines Originals im Zwischenspeicher (siehe ORIGINAL_CACHE_SIZE)."""
    _put(_original_cache, _original_cache_lock, ORIGINAL_CACHE_SIZE, path, content)


def original_file(image: CustomerImage) -> tuple[bytes, str]:
    """Inhalt und Content-Type des Originalbilds (mit kleinem Zwischenspeicher, siehe oben).

    Raises:
        ImageNotFoundError: Die Datei fehlt im Bildspeicher.
    """
    path = image.original_path
    with _original_cache_lock:
        content = _original_cache.get(path)
        if content is not None:
            _original_cache.move_to_end(path)
    if content is None:
        content = storage.read_file(path)
        if content is None:
            raise ImageNotFoundError()
        _remember(path, content)
    return content, storage.content_type_for(path)


def clear_caches() -> None:
    """Leert alle Zwischenspeicher dieses Moduls, auch die der Hintergrund-Erkennung.

    Nur für Tests gedacht: Damit ein Test nicht von Bildern eines früheren Tests abhängt.
    """
    with _original_cache_lock:
        _original_cache.clear()
    with _cutout_cache_lock:
        _cutout_cache.clear()
    background.clear_caches()


def _start_warm_up() -> None:
    """Startet einmal pro Serverprozess im Hintergrund das Vorwärmen der KI-Modelle.

    Warum im Hintergrund: Der Upload soll nicht auf das Laden der Modelle (mehrere Sekunden
    und ~540 MB) warten. Ein Hintergrund-Thread (daemon) erledigt das, danach wartet der erste
    Klick des Kunden nicht mehr darauf. Ohne rembg meldet background.warm_up nur einen Hinweis.
    Ohne Änderung an app/main.py, weil der Upload-Aufruf die Stelle ist, an der es Sinn ergibt.
    """
    global _warm_up_started
    if not WARM_UP_ENABLED:
        return
    with _warm_up_lock:
        if _warm_up_started:
            return
        _warm_up_started = True
    threading.Thread(target=background.warm_up, daemon=True, name="laserflow-warm-up").start()


# --------------------------------------------------------------------------- Hintergrund entfernen (US05)


@dataclass
class BackgroundOutcome:
    """Ergebnis von remove_background_for.

    Attributes:
        image: der aktualisierte Eintrag (chosen_variant und Pfad sind gesetzt).
        motif_found: True, wenn ein Freistellbild erzeugt wurde.
        message: Hinweis für den Kunden, sonst None (bei fehlendem Motiv: MSG_NO_MOTIF).
    """

    image: CustomerImage
    motif_found: bool
    message: str | None


def remove_background_for(db: Session, user: User, image_id: int) -> BackgroundOutcome:
    """Erkennt das Hauptmotiv eines eigenen Bildes und entfernt den Hintergrund (US05).

    Ablauf: Original lesen → KI-Freistellung (app/images/background.py) → bei Motiv das
    Freistellbild speichern und als gewählte Variante setzen; ohne Motiv bleibt das
    Original gewählt und der Kunde bekommt einen Hinweis.

    Args:
        db: Datenbank-Session.
        user: angemeldetes Konto (nur eigene Bilder).
        image_id: ID des Bildes.

    Returns:
        BackgroundOutcome mit aktualisiertem Eintrag und Hinweis.

    Raises:
        ImageNotFoundError: Bild fehlt, gehört jemand anderem oder die Datei fehlt im Speicher (404).
        BackgroundRemovalError: das Modell hat versagt (503). Vorher wird chosen_variant
            auf "original" gesetzt und gespeichert.
    """
    image = get_own_image(db, user, image_id)
    content, _ = original_file(image)
    work_px = _work_px(db, image)

    try:
        # Speicherpfad als Schlüssel: die Maske wird für Klicks gemerkt (siehe background.py)
        result = background.remove_background(content, cache_key=image.original_path, work_px=work_px)
    except Exception as error:  # Modell fehlt oder ist abgestürzt: Original bleibt nutzbar
        image.chosen_variant = VARIANT_ORIGINAL
        db.commit()
        raise BackgroundRemovalError() from error

    return _store_background(db, user, image, result)


def apply_selection_for(
    db: Session,
    user: User,
    image_id: int,
    points: list[selection.SelectionPoint],
    strokes: list[selection.Stroke] | None = None,
) -> BackgroundOutcome:
    """Freistellen nach Auswahl per Klick und Pinsel (US05, Erweiterung).

    Ohne Klicks und ohne Striche (Zurücksetzen) gibt es die automatische Freistellung wie bisher.
    Sonst wird nur das freigestellt, was der Kunde ausgewählt hat. Bleibt nach der Auswahl nichts
    übrig, wird nichts gespeichert: Das Bild und seine Datei bleiben unverändert.

    Args:
        db: Datenbank-Session.
        user: angemeldetes Konto (nur eigene Bilder).
        image_id: ID des Bildes.
        points: Klicks des Kunden (Reihenfolge egal, höchstens selection.MAX_POINTS).
        strokes: Pinselstriche des Kunden (höchstens selection.MAX_STROKES). None wie leere Liste.

    Returns:
        BackgroundOutcome mit aktualisiertem Eintrag. Mit Auswahl ist ``message`` immer None.

    Raises:
        ImageNotFoundError: Bild fehlt, gehört jemand anderem oder die Datei fehlt im Speicher (404).
        EmptySelectionError: nach der Auswahl bleibt nichts übrig (422).
        BackgroundRemovalError: das Modell hat versagt (503). Vorher wird chosen_variant
            auf "original" gesetzt und gespeichert.
    """
    if not points and not strokes:
        return remove_background_for(db, user, image_id)

    image = get_own_image(db, user, image_id)
    content, _ = original_file(image)
    work_px = _work_px(db, image)
    try:
        # Der Speicherpfad des Originals ist eindeutig pro Upload und dient als Cache-Schlüssel
        result = background.remove_background_with_selection(
            content, image.original_path, points, work_px=work_px, strokes=strokes or []
        )
    except Exception as error:
        image.chosen_variant = VARIANT_ORIGINAL
        db.commit()
        raise BackgroundRemovalError() from error

    if not result.motif_found:
        raise EmptySelectionError()
    return _store_background(db, user, image, result)


def _work_px(db: Session, image: CustomerImage) -> int:
    """Arbeitsgröße für das Freistellen, abhängig vom Gravurbereich des Produkts (siehe background.work_px_for).

    Warum hier und nicht in background.py: Nur der Service kennt das Produkt. Fehlt das Produkt
    oder hat es keinen Gravurbereich, gilt die Standardgröße (das Bild wurde dann ohnehin nicht
    mit diesem Produkt hochgeladen).

    Args:
        db: Datenbank-Session.
        image: das Bild, dessen Produkt gilt.

    Returns:
        Arbeitsgröße in Pixeln (längste Seite).
    """
    product = db.get(Product, image.product_id)
    if product is None:
        return background.DEFAULT_WORK_PX
    try:
        target = quality.target_size(product.engraving_width_mm, product.engraving_height_mm)
    except quality.NoEngravingAreaError:
        return background.DEFAULT_WORK_PX
    return background.work_px_for(target)


def _store_background(db: Session, user: User, image: CustomerImage, result) -> BackgroundOutcome:
    """Speichert das Ergebnis des Freistellens am Bild (gemeinsam für Automatik und Auswahl).

    Warum das Ergebnis vor dem Löschen des alten Freistellbildes gespeichert wird: Schlägt
    das Speichern fehl, bleibt das bisherige Ergebnis erhalten. Die alte Datei wird erst
    nach dem Commit gelöscht, damit die Datenbank nie auf eine gelöschte Datei zeigt.

    Args:
        db: Datenbank-Session.
        user: Besitzer des Bildes (für den Schlüssel im Speicher).
        image: das Bild, zu dem das Ergebnis gehört.
        result: BackgroundResult aus app/images/background.py.

    Returns:
        BackgroundOutcome mit aktualisiertem Eintrag und Hinweis (nur ohne Motiv).
    """
    old_key = image.background_removed_path
    if result.motif_found:
        key = f"customer-images/{user.id}-{secrets.token_hex(8)}-freigestellt.png"
        storage.save_file(key, result.png)
        _put(_cutout_cache, _cutout_cache_lock, CUTOUT_CACHE_SIZE, key, result.png)
        image.background_removed_path = key
        image.chosen_variant = VARIANT_BACKGROUND_REMOVED
        message = None
    else:
        image.background_removed_path = None
        image.chosen_variant = VARIANT_ORIGINAL
        message = MSG_NO_MOTIF
    image.status = STATUS_READY
    db.commit()
    db.refresh(image)

    if old_key:
        storage.delete_file(old_key)  # altes Freistellbild, z. B. bei erneutem Aufruf
        with _cutout_cache_lock:
            _cutout_cache.pop(old_key, None)  # der Zwischenspeicher darf nie eine gelöschte Datei ausliefern
    return BackgroundOutcome(image=image, motif_found=result.motif_found, message=message)


def set_variant(db: Session, user: User, image_id: int, variant: str) -> CustomerImage:
    """Speichert, welche Variante der Kunde gewählt hat (chosen_variant).

    Die Wahl gilt für alle Stück des Bildes (US07 nutzt sie später).

    Args:
        db: Datenbank-Session.
        user: angemeldetes Konto (nur eigene Bilder).
        image_id: ID des Bildes.
        variant: "original" oder "background_removed".

    Returns:
        Der aktualisierte Eintrag.

    Raises:
        ImageNotFoundError: Bild fehlt oder gehört jemand anderem (404).
        VariantError: unbekannte Variante (422).
        NoBackgroundRemovedError: "background_removed" gewählt, es gibt aber kein Freistellbild (409).
    """
    image = get_own_image(db, user, image_id)
    if variant not in VARIANTS:
        raise VariantError()
    if variant == VARIANT_BACKGROUND_REMOVED and not image.background_removed_path:
        raise NoBackgroundRemovedError()

    image.chosen_variant = variant
    db.commit()
    db.refresh(image)
    return image


def background_removed_file(image: CustomerImage) -> tuple[bytes, str]:
    """Inhalt und Content-Type des freigestellten Bildes (PNG).

    Raises:
        ImageNotFoundError: kein Freistellbild vorhanden oder die Datei fehlt im Speicher.
    """
    if not image.background_removed_path:
        raise ImageNotFoundError()
    path = image.background_removed_path
    with _cutout_cache_lock:
        content = _cutout_cache.get(path)
        if content is not None:
            _cutout_cache.move_to_end(path)
    if content is None:
        # Nicht im Zwischenspeicher (z. B. nach einem Neustart): einmal aus dem Speicher laden
        content = storage.read_file(path)
        if content is None:
            raise ImageNotFoundError()
        _put(_cutout_cache, _cutout_cache_lock, CUTOUT_CACHE_SIZE, path, content)
    return content, storage.content_type_for(path)


# --------------------------------------------------------------------------- Löschfrist (Datenschutz)


def purge_expired_images(db: Session, now: datetime | None = None) -> int:
    """Löscht Kundenbilder, die älter als IMAGE_RETENTION_DAYS sind und nicht gebraucht werden.

    Gebraucht wird ein Bild, solange es in einem Warenkorb (cart_items) oder in einer
    Bestellung (order_items) steckt. Gelöscht werden alle Dateien im Bildspeicher (Original,
    Freistellbild, Gravurbild). Der Eintrag in ``customer_images`` bleibt mit
    ``status = "deleted"`` erhalten (Löschen nur per Flag), die Pfade der abgeleiteten
    Dateien werden geleert. Die Dateien werden erst nach dem Commit gelöscht, damit die
    Datenbank nie auf eine schon gelöschte Datei zeigt, die noch gebraucht wird.

    Args:
        db: Datenbank-Session.
        now: aktueller Zeitpunkt (nur für Tests), sonst ``datetime.now()``.

    Returns:
        Anzahl der gelöschten Bilder.
    """
    cutoff = (now or datetime.now()) - timedelta(days=IMAGE_RETENTION_DAYS)
    in_cart = select(CartItem.customer_image_id).where(CartItem.customer_image_id.is_not(None))
    in_order = select(OrderItem.customer_image_id).where(OrderItem.customer_image_id.is_not(None))
    expired = db.scalars(
        select(CustomerImage).where(
            CustomerImage.created_at < cutoff,
            CustomerImage.status != STATUS_DELETED,
            CustomerImage.id.not_in(in_cart),
            CustomerImage.id.not_in(in_order),
        )
    ).all()
    if not expired:
        return 0

    keys = []
    originals = []  # Speicherpfade der Originale, für die gemerkte Masken gelöscht werden
    for image in expired:
        keys += [image.original_path, image.background_removed_path, image.processed_path]
        originals.append(image.original_path)  # vor dem Leeren merken, bleibt aber am Eintrag stehen
        image.background_removed_path = None
        image.processed_path = None
        image.chosen_variant = None
        image.status = STATUS_DELETED
    db.commit()

    for original in originals:
        background.forget(original)  # gemerkte Masken und Embeddings weg, nach dem Löschen nichts mehr im Speicher

    for key in keys:
        if not key:
            continue
        with _original_cache_lock:
            _original_cache.pop(key, None)
        with _cutout_cache_lock:
            _cutout_cache.pop(key, None)
        try:
            storage.delete_file(key)
        except Exception:  # noqa: BLE001 - eine fehlende Datei hält die anderen nicht auf
            logger.exception("Kundenbild %s konnte nicht gelöscht werden", key)
    return len(expired)
