"""Tests für app/images/service.py (US04 Task 1 und 2): Prüfung und Speichern von Kundenbildern.

Datenbank im Arbeitsspeicher (Fixture ``db`` aus conftest.py), Bilder im Test-Ordner.
"""

import io
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app import config
from app.accounts.models import User
from app.catalog.models import Product
from app.images import quality, service
from app.images.models import CustomerImage

PNG_HEADER = b"\x89PNG\r\n\x1a\n"
JPEG_HEADER = b"\xff\xd8\xff"
PNG = PNG_HEADER + b"\x00" * 50
JPEG = JPEG_HEADER + b"\x00" * 50


def image_bytes(width: int = 780, height: int = 580, fmt: str = "PNG", flat: bool = False) -> bytes:
    """Echtes Testbild (Schachbrett, scharf und kontrastreich). ``flat`` = einfarbig grau."""
    if flat:
        image = Image.new("L", (width, height), 128)
    else:
        y, x = np.indices((height, width))
        image = Image.fromarray((((x // 40 + y // 40) % 2) * 255).astype(np.uint8))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


GOOD_PNG = image_bytes()
GOOD_JPEG = image_bytes(fmt="JPEG")


@pytest.fixture(autouse=True)
def local_uploads(tmp_path, monkeypatch):
    """Bilder landen im Test-Ordner, nie im echten uploads/."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def no_warm_up_and_empty_caches(monkeypatch):
    """Kein Vorwärmen im Hintergrund in Tests, und jeder Test startet mit leeren Zwischenspeichern."""
    monkeypatch.setattr(service, "WARM_UP_ENABLED", False)
    service.clear_caches()
    yield
    service.clear_caches()


@pytest.fixture
def user(db):
    account = User(email="anna@example.de", password_hash="x", is_verified=True)
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def other_user(db):
    account = User(email="ben@example.de", password_hash="x", is_verified=True)
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def product(db):
    item = Product(
        name="Gravurplatte", width_mm=100, height_mm=80, price_cent=2990,
        engraving_width_mm=80, engraving_height_mm=60,
    )
    db.add(item)
    db.commit()
    return item


# --------------------------------------------------------------------------- validate_file (Task 2)


def test_png_and_jpeg_are_accepted():
    assert service.validate_file(PNG) == "png"
    assert service.validate_file(JPEG) == "jpg"


def test_exactly_5_mb_is_allowed():
    content = PNG_HEADER + b"\x00" * (service.MAX_BYTES - len(PNG_HEADER))
    assert len(content) == 5 * 1024 * 1024
    assert service.validate_file(content) == "png"


def test_one_byte_over_5_mb_is_rejected():
    content = PNG_HEADER + b"\x00" * (service.MAX_BYTES - len(PNG_HEADER) + 1)
    with pytest.raises(service.ImageValidationError) as error:
        service.validate_file(content)
    assert error.value.message == service.MSG_SIZE


@pytest.mark.parametrize(
    "content",
    [
        b"%PDF-1.4 ...",  # PDF
        b"RIFF\x00\x00\x00\x00WEBPVP8 ",  # WebP (beim Profilbild erlaubt, hier nicht)
        b"GIF89a....",  # GIF
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",  # SVG
        b"\x89PN",  # abgeschnittener PNG-Anfang
    ],
)
def test_wrong_type_is_rejected(content):
    with pytest.raises(service.ImageValidationError) as error:
        service.validate_file(content)
    assert error.value.message == service.MSG_TYPE


def test_empty_file_is_rejected():
    with pytest.raises(service.ImageValidationError) as error:
        service.validate_file(b"")
    assert error.value.message == service.MSG_EMPTY


def test_error_has_field_format_for_frontend():
    with pytest.raises(service.ImageValidationError) as error:
        service.validate_file(b"")
    assert error.value.status_code == 422
    assert error.value.detail == [{"loc": ["body", "image"], "msg": service.MSG_EMPTY}]


# --------------------------------------------------------------------------- upload_image (Task 1)


def test_upload_saves_file_and_creates_entry(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image

    assert image.id is not None
    assert image.user_id == user.id
    assert image.product_id == product.id
    assert image.status == "uploaded"
    assert image.original_path.startswith(f"customer-images/{user.id}-")
    assert image.original_path.endswith(".png")
    assert (Path(local_uploads) / image.original_path).read_bytes() == GOOD_PNG
    assert db.query(CustomerImage).count() == 1


def test_two_uploads_get_different_keys(db, user, product):
    first = service.upload_image(db, user, product.id, GOOD_PNG).image
    second = service.upload_image(db, user, product.id, GOOD_PNG).image
    assert first.original_path != second.original_path


def test_upload_for_unknown_product_is_rejected(db, user, local_uploads):
    with pytest.raises(service.ProductNotFoundError):
        service.upload_image(db, user, 999, GOOD_PNG)
    assert db.query(CustomerImage).count() == 0


def test_upload_for_hidden_product_is_rejected(db, user, product):
    product.is_hidden = True
    db.commit()
    with pytest.raises(service.ProductNotFoundError):
        service.upload_image(db, user, product.id, GOOD_PNG).image


def test_invalid_file_is_not_saved(db, user, product, local_uploads):
    with pytest.raises(service.ImageValidationError):
        service.upload_image(db, user, product.id, b"%PDF-1.4 ...")
    assert db.query(CustomerImage).count() == 0
    assert not (Path(local_uploads) / "customer-images").exists()


# --------------------------------------------------------------------------- get_own_image


def test_own_image_is_returned(db, user, product):
    image = service.upload_image(db, user, product.id, GOOD_JPEG).image
    assert service.get_own_image(db, user, image.id).id == image.id
    content, content_type = service.original_file(image)
    assert content == GOOD_JPEG
    assert content_type == "image/jpeg"


def test_foreign_image_is_not_found(db, user, other_user, product):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.ImageNotFoundError):
        service.get_own_image(db, other_user, image.id)


def test_unknown_image_is_not_found(db, user):
    with pytest.raises(service.ImageNotFoundError):
        service.get_own_image(db, user, 12345)


def test_missing_file_in_storage_is_not_found(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    service.clear_caches()  # sonst liefert der Zwischenspeicher das Original noch aus
    (Path(local_uploads) / image.original_path).unlink()
    with pytest.raises(service.ImageNotFoundError):
        service.original_file(image)


# --------------------------------------------------------------------------- Qualitätsprüfung beim Upload (Task 3)


def test_good_image_has_no_warnings_and_needs_no_upscale(db, user, product):
    result = service.upload_image(db, user, product.id, GOOD_PNG)
    assert result.image.quality_warning is None
    assert result.quality.needs_upscale is False


def test_half_size_image_is_saved_and_needs_upscale(db, user, product):
    result = service.upload_image(db, user, product.id, image_bytes(390, 290))
    assert result.quality.needs_upscale is True
    assert result.image.status == "uploaded"


def test_too_small_image_is_rejected_and_not_saved(db, user, product, local_uploads):
    with pytest.raises(service.ImageValidationError) as error:
        service.upload_image(db, user, product.id, image_bytes(150, 100))
    assert error.value.message == "Das Bild ist zu klein für dieses Produkt. Es braucht mindestens 195 × 145 Pixel."
    assert db.query(CustomerImage).count() == 0
    assert not (Path(local_uploads) / "customer-images").exists()


def test_warnings_are_stored_separated(db, user, product):
    image = service.upload_image(db, user, product.id, image_bytes(flat=True)).image
    assert image.quality_warning == "; ".join([quality.WARNING_CONTRAST, quality.WARNING_SHARPNESS])


def test_broken_image_with_correct_header_is_rejected(db, user, product):
    with pytest.raises(service.ImageValidationError) as error:
        service.upload_image(db, user, product.id, PNG)  # PNG-Anfang, danach nur Nullen
    assert error.value.message == quality.MSG_UNREADABLE


def test_product_without_engraving_area_is_rejected_before_file_check(db, user, product):
    product.engraving_width_mm = None
    db.commit()
    with pytest.raises(service.ProductNotUploadableError) as error:
        service.upload_image(db, user, product.id, b"")  # leere Datei: Produkt wird zuerst geprüft
    assert error.value.status_code == 404
    assert error.value.detail == "Für dieses Produkt ist kein Bild-Upload möglich."


# --------------------------------------------------------------------------- Hintergrund entfernen (US05)

from app.images import background  # noqa: E402


def fake_model(share: float):
    """Ersetzt das KI-Modell: Motiv deckt die oberen ``share`` Anteile ab, der Rest ist transparent."""
    def run(content: bytes):
        width, height = Image.open(io.BytesIO(content)).size
        alpha = np.zeros(width * height, dtype=np.uint8)
        alpha[: round(share * width * height)] = 255
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[..., 3] = alpha.reshape(height, width)
        return Image.fromarray(rgba, mode="RGBA")

    return run


@pytest.fixture
def model(monkeypatch):
    """Standard: Motiv mit 50 % Anteil. Tests können ``model`` durch einen anderen Fake ersetzen."""
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))


def test_motif_is_saved_and_chosen(db, user, product, model, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image

    outcome = service.remove_background_for(db, user, image.id)

    assert outcome.motif_found is True
    assert outcome.message is None
    assert outcome.image.background_removed_path.startswith(f"customer-images/{user.id}-")
    assert outcome.image.background_removed_path.endswith("-freigestellt.png")
    assert (Path(local_uploads) / outcome.image.background_removed_path).read_bytes().startswith(PNG_HEADER)
    assert outcome.image.chosen_variant == service.VARIANT_BACKGROUND_REMOVED
    assert outcome.image.status == service.STATUS_READY


def test_original_stays_saved_after_removal(db, user, product, model, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    service.remove_background_for(db, user, image.id)
    assert (Path(local_uploads) / image.original_path).read_bytes() == GOOD_PNG


def test_no_motif_keeps_original_with_message(db, user, product, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.0))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.remove_background_for(db, user, image.id)

    assert outcome.motif_found is False
    assert outcome.message == service.MSG_NO_MOTIF
    assert outcome.image.background_removed_path is None
    assert outcome.image.chosen_variant == service.VARIANT_ORIGINAL
    assert outcome.image.status == service.STATUS_READY


def test_model_error_gives_503_and_keeps_original(db, user, product, monkeypatch):
    def broken(content):
        raise RuntimeError("Modell kaputt")

    monkeypatch.setattr(background, "_run_model", broken)
    image = service.upload_image(db, user, product.id, GOOD_PNG).image

    with pytest.raises(service.BackgroundRemovalError) as error:
        service.remove_background_for(db, user, image.id)

    assert error.value.status_code == 503
    assert error.value.detail == service.MSG_BACKGROUND_UNAVAILABLE
    db.refresh(image)
    assert image.chosen_variant == service.VARIANT_ORIGINAL
    assert image.background_removed_path is None


def test_missing_model_package_gives_503(db, user, product, monkeypatch):
    """Ohne installiertes rembg kommt ein ImportError; das ist für den Kunden dasselbe: 503."""
    monkeypatch.setitem(sys.modules, "rembg", None)
    monkeypatch.setattr(background, "_session", None)
    monkeypatch.setattr(background, "_remove", None)
    image = service.upload_image(db, user, product.id, GOOD_PNG).image

    with pytest.raises(service.BackgroundRemovalError):
        service.remove_background_for(db, user, image.id)


def test_foreign_image_is_not_processed(db, user, other_user, product, model):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.ImageNotFoundError):
        service.remove_background_for(db, other_user, image.id)


def test_unknown_image_is_not_processed(db, user, model):
    with pytest.raises(service.ImageNotFoundError):
        service.remove_background_for(db, user, 12345)


def test_second_run_replaces_old_file(db, user, product, model, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    first = service.remove_background_for(db, user, image.id).image.background_removed_path
    second = service.remove_background_for(db, user, image.id).image.background_removed_path

    assert first != second
    assert not (Path(local_uploads) / first).exists()
    assert (Path(local_uploads) / second).exists()


def test_second_run_without_motif_removes_old_file(db, user, product, monkeypatch, local_uploads):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    old = service.remove_background_for(db, user, image.id).image.background_removed_path

    monkeypatch.setattr(background, "_run_model", fake_model(0.0))
    outcome = service.remove_background_for(db, user, image.id)

    assert outcome.image.background_removed_path is None
    assert outcome.image.chosen_variant == service.VARIANT_ORIGINAL
    assert not (Path(local_uploads) / old).exists()


# --------------------------------------------------------------------------- Variante wählen (US05)


def test_set_variant_original_is_always_allowed(db, user, product):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    assert service.set_variant(db, user, image.id, service.VARIANT_ORIGINAL).chosen_variant == "original"


def test_set_variant_background_removed_after_motif(db, user, product, model):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    service.remove_background_for(db, user, image.id)
    service.set_variant(db, user, image.id, service.VARIANT_ORIGINAL)
    assert service.set_variant(db, user, image.id, service.VARIANT_BACKGROUND_REMOVED).chosen_variant == (
        "background_removed"
    )


def test_set_variant_background_removed_without_file_gives_409(db, user, product):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.NoBackgroundRemovedError) as error:
        service.set_variant(db, user, image.id, service.VARIANT_BACKGROUND_REMOVED)
    assert error.value.status_code == 409
    assert image.chosen_variant is None


@pytest.mark.parametrize("variant", ["processed", "", "ORIGINAL"])
def test_set_variant_unknown_gives_422(db, user, product, variant):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.VariantError) as error:
        service.set_variant(db, user, image.id, variant)
    assert error.value.status_code == 422
    assert error.value.detail == [{"loc": ["body", "variant"], "msg": service.MSG_VARIANT}]


def test_set_variant_foreign_image_is_not_found(db, user, other_user, product):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.ImageNotFoundError):
        service.set_variant(db, other_user, image.id, service.VARIANT_ORIGINAL)


def test_background_removed_file_returns_png(db, user, product, model):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.remove_background_for(db, user, image.id)
    content, content_type = service.background_removed_file(outcome.image)
    assert content.startswith(PNG_HEADER)
    assert content_type == "image/png"


def test_background_removed_file_without_path_is_not_found(db, user, product):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.ImageNotFoundError):
        service.background_removed_file(image)


# --------------------------------------------------------------------------- Auswahl per Klick (US05, Erweiterung)

from app.images import selection  # noqa: E402


@pytest.fixture
def fake_sam(monkeypatch):
    """SAM-Ersatz: Der Klick markiert die Bildhälfte, auf der er liegt (kein echtes Modell)."""

    def encode(img):
        height, width = np.asarray(img).shape[:2]
        return selection.Encoding(embedding=np.zeros((1, 1, 1, 1), np.float32), transform=np.eye(3), size=(height, width))

    def decode(encoding, x_px, y_px):
        height, width = encoding.size
        mask = np.zeros((height, width), dtype=bool)
        if x_px < width / 2:
            mask[:, : width // 2] = True
        else:
            mask[:, width // 2 :] = True
        return mask

    monkeypatch.setattr(selection, "_encode", encode)
    monkeypatch.setattr(selection, "_decode", decode)
    selection._cache.clear()


LEFT = selection.SelectionPoint(0.2, 0.5, keep=True)


def test_selection_saves_new_cutout_and_deletes_old(db, user, product, model, fake_sam, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    old = service.remove_background_for(db, user, image.id).image.background_removed_path

    outcome = service.apply_selection_for(db, user, image.id, [LEFT])

    assert outcome.motif_found is True
    assert outcome.message is None
    assert outcome.image.background_removed_path != old
    assert outcome.image.chosen_variant == service.VARIANT_BACKGROUND_REMOVED
    assert (Path(local_uploads) / outcome.image.background_removed_path).read_bytes().startswith(PNG_HEADER)
    assert not (Path(local_uploads) / old).exists()


def test_empty_selection_is_automatic_cutout(db, user, product, model, fake_sam):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.apply_selection_for(db, user, image.id, [])

    assert outcome.motif_found is True
    assert outcome.image.chosen_variant == service.VARIANT_BACKGROUND_REMOVED


def test_selection_that_leaves_nothing_gives_422_and_keeps_old_cutout(db, user, product, monkeypatch, fake_sam, local_uploads):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    old = service.remove_background_for(db, user, image.id).image.background_removed_path

    # Dieselbe Hälfte behalten und entfernen: es bleibt nichts übrig.
    # Die gemerkte Maske (0,5) würde sonst weiterverwendet; der neue Fake soll aber greifen.
    service.clear_caches()
    monkeypatch.setattr(background, "_run_model", fake_model(0.0))
    with pytest.raises(service.EmptySelectionError) as error:
        service.apply_selection_for(db, user, image.id, [LEFT, selection.SelectionPoint(0.2, 0.5, keep=False)])

    assert error.value.status_code == 422
    assert error.value.detail == [{"loc": ["body", "points"], "msg": service.MSG_EMPTY_SELECTION}]
    db.refresh(image)
    assert image.background_removed_path == old  # unverändert
    assert (Path(local_uploads) / old).exists()


def test_selection_model_error_gives_503_and_original_chosen(db, user, product, monkeypatch, fake_sam):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image

    def broken(*args):
        raise RuntimeError("SAM kaputt")

    monkeypatch.setattr(selection, "_decode", broken)

    with pytest.raises(service.BackgroundRemovalError) as error:
        service.apply_selection_for(db, user, image.id, [LEFT])

    assert error.value.status_code == 503
    db.refresh(image)
    assert image.chosen_variant == service.VARIANT_ORIGINAL


def test_selection_for_foreign_image_is_not_found(db, user, other_user, product, model, fake_sam):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    with pytest.raises(service.ImageNotFoundError):
        service.apply_selection_for(db, other_user, image.id, [LEFT])


def test_selection_for_unknown_image_is_not_found(db, user, model, fake_sam):
    with pytest.raises(service.ImageNotFoundError):
        service.apply_selection_for(db, user, 12345, [LEFT])


def test_original_is_read_from_storage_only_once(db, user, product, monkeypatch):
    """Zwischenspeicher: Bei der Auswahl per Klick wird das Original nicht bei jedem Klick neu geladen."""
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    calls = []
    real_read = service.storage.read_file

    def counting_read(key):
        calls.append(key)
        return real_read(key)

    monkeypatch.setattr(service.storage, "read_file", counting_read)
    service.clear_caches()  # das Original liegt sonst schon seit dem Upload im Zwischenspeicher
    first, _ = service.original_file(image)
    second, _ = service.original_file(image)

    assert first == second == GOOD_PNG
    assert calls == [image.original_path]


def test_original_cache_keeps_only_the_newest(db, user, product, monkeypatch):
    monkeypatch.setattr(service, "ORIGINAL_CACHE_SIZE", 2)
    monkeypatch.setattr(service, "_original_cache", service.OrderedDict())
    images = [service.upload_image(db, user, product.id, GOOD_PNG).image for _ in range(3)]
    for image in images:
        service.original_file(image)

    assert list(service._original_cache) == [images[1].original_path, images[2].original_path]


# --------------------------------------------------------------------------- Löschfrist (Datenschutz)

from datetime import datetime, timedelta  # noqa: E402

from app.orders.models import CartItem, OrderItem  # noqa: E402


def make_old(db, image, days):
    """Setzt das Upload-Datum ``days`` Tage zurück."""
    image.created_at = datetime.now() - timedelta(days=days)
    db.commit()


def test_image_older_than_retention_is_deleted(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    make_old(db, image, service.IMAGE_RETENTION_DAYS + 1)

    assert service.purge_expired_images(db) == 1

    db.refresh(image)
    assert image.status == service.STATUS_DELETED
    assert not (Path(local_uploads) / image.original_path).exists()
    with pytest.raises(service.ImageNotFoundError):
        service.get_own_image(db, user, image.id)


def test_image_younger_than_retention_stays(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    make_old(db, image, service.IMAGE_RETENTION_DAYS - 1)

    assert service.purge_expired_images(db) == 0
    assert (Path(local_uploads) / image.original_path).exists()


def test_cutout_is_deleted_too(db, user, product, local_uploads, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    cutout = service.remove_background_for(db, user, image.id).image.background_removed_path
    make_old(db, image, service.IMAGE_RETENTION_DAYS + 1)

    service.purge_expired_images(db)

    db.refresh(image)
    assert image.background_removed_path is None
    assert not (Path(local_uploads) / cutout).exists()


def test_image_in_cart_stays(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    db.add(CartItem(user_id=user.id, product_id=product.id, customer_image_id=image.id))
    make_old(db, image, 30)

    assert service.purge_expired_images(db) == 0
    assert (Path(local_uploads) / image.original_path).exists()


def test_image_in_order_stays(db, user, product, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    db.add(OrderItem(order_id=1, product_id=product.id, customer_image_id=image.id, unit_price_cent=1290))
    make_old(db, image, 30)

    assert service.purge_expired_images(db) == 0


def test_upload_cleans_up_expired_images(db, user, product, local_uploads):
    old = service.upload_image(db, user, product.id, GOOD_PNG).image
    make_old(db, old, service.IMAGE_RETENTION_DAYS + 1)

    service.upload_image(db, user, product.id, GOOD_PNG)

    db.refresh(old)
    assert old.status == service.STATUS_DELETED


def test_upload_still_works_when_cleanup_fails(db, user, product, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("Speicher weg")

    monkeypatch.setattr(service, "purge_expired_images", broken)
    assert service.upload_image(db, user, product.id, GOOD_PNG).image.id is not None


# --------------------------------------------------------------------------- Tempo: Zwischenspeicher, Arbeitsgröße, Vorwärmen (US05)

import threading  # noqa: E402
import time  # noqa: E402


def count_storage_reads(monkeypatch):
    """Zählt die Lesezugriffe auf den Bildspeicher (Liste der Schlüssel)."""
    calls = []
    real_read = service.storage.read_file

    def counting_read(key):
        calls.append(key)
        return real_read(key)

    monkeypatch.setattr(service.storage, "read_file", counting_read)
    return calls


def test_original_is_not_read_from_storage_after_upload(db, user, product, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    calls = count_storage_reads(monkeypatch)

    service.remove_background_for(db, user, image.id)

    assert calls == []  # das Original kam aus dem Zwischenspeicher des Uploads


def test_cutout_is_served_from_cache_right_after_cutting(db, user, product, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.remove_background_for(db, user, image.id)
    calls = count_storage_reads(monkeypatch)

    content, content_type = service.background_removed_file(outcome.image)
    assert calls == []
    assert content.startswith(PNG_HEADER)
    assert content_type == "image/png"

    service.clear_caches()  # wie nach einem Neustart des Servers
    again, _ = service.background_removed_file(outcome.image)
    assert calls == [outcome.image.background_removed_path]  # einmal aus dem Speicher geladen
    assert again == content


def test_purge_removes_original_cutout_and_masks_from_memory(db, user, product, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.remove_background_for(db, user, image.id)
    original = image.original_path
    cutout = outcome.image.background_removed_path
    assert original in service._original_cache
    assert cutout in service._cutout_cache
    assert any(key.startswith(f"{original}@") for key in background._mask_cache)

    make_old(db, image, service.IMAGE_RETENTION_DAYS + 1)
    service.purge_expired_images(db)

    assert original not in service._original_cache
    assert cutout not in service._cutout_cache
    assert not any(key.startswith(f"{original}@") for key in background._mask_cache)


@pytest.mark.parametrize(
    ("width_mm", "height_mm", "expected"),
    [(80, 60, 1200), (160, 120, 1580), (300, 200, 2000), (None, None, 1200)],
)
def test_work_px_follows_engraving_size(db, user, product, monkeypatch, width_mm, height_mm, expected):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image  # Upload mit 80 x 60 mm
    product.engraving_width_mm, product.engraving_height_mm = width_mm, height_mm
    db.commit()
    seen = {}

    def fake(content, cache_key=None, work_px=None):
        seen["cache_key"] = cache_key
        seen["work_px"] = work_px
        return background.BackgroundResult(png=None, motif_found=False, motif_share=0.0, seconds=0.0)

    monkeypatch.setattr(background, "remove_background", fake)
    service.remove_background_for(db, user, image.id)

    assert seen == {"cache_key": image.original_path, "work_px": expected}


def test_selection_uses_the_same_work_px(db, user, product, monkeypatch):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    seen = {}

    def fake(content, cache_key, points, work_px=None, strokes=None):
        seen["work_px"] = work_px
        return background.BackgroundResult(png=None, motif_found=False, motif_share=0.0, seconds=0.0)

    monkeypatch.setattr(background, "remove_background_with_selection", fake)
    with pytest.raises(service.EmptySelectionError):
        service.apply_selection_for(db, user, image.id, [LEFT])

    assert seen["work_px"] == 1200


def test_upload_starts_warm_up_only_once(db, user, product, monkeypatch):
    monkeypatch.setattr(service, "WARM_UP_ENABLED", True)
    monkeypatch.setattr(service, "_warm_up_started", False)
    calls = []
    called = threading.Event()

    def fake_warm_up():
        calls.append(1)
        called.set()

    monkeypatch.setattr(background, "warm_up", fake_warm_up)
    service.upload_image(db, user, product.id, GOOD_PNG)
    service.upload_image(db, user, product.id, GOOD_PNG)

    assert called.wait(timeout=5)
    time.sleep(0.05)  # ein zweiter Thread hätte jetzt Zeit, sich zu melden
    assert calls == [1]


# --------------------------------------------------------------------------- Pinsel (US05, Erweiterung)

BRUSH = selection.Stroke(points=((0.2, 0.5), (0.4, 0.5)), size=0.1, keep=True)


def test_strokes_are_passed_to_the_background_step(db, user, product, monkeypatch):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    seen = {}

    def fake(content, cache_key, points, work_px=None, strokes=None):
        seen["points"] = points
        seen["strokes"] = strokes
        return background.BackgroundResult(png=None, motif_found=False, motif_share=0.0, seconds=0.0)

    monkeypatch.setattr(background, "remove_background_with_selection", fake)
    with pytest.raises(service.EmptySelectionError):
        service.apply_selection_for(db, user, image.id, [], [BRUSH])

    assert seen["points"] == []
    assert seen["strokes"] == [BRUSH]


def test_strokes_alone_save_a_new_cutout(db, user, product, model, local_uploads):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    outcome = service.apply_selection_for(db, user, image.id, [], [BRUSH])

    assert outcome.motif_found is True
    assert outcome.image.chosen_variant == service.VARIANT_BACKGROUND_REMOVED
    assert (Path(local_uploads) / outcome.image.background_removed_path).read_bytes().startswith(PNG_HEADER)


def test_empty_points_and_strokes_are_automatic_cutout(db, user, product, monkeypatch):
    image = service.upload_image(db, user, product.id, GOOD_PNG).image
    called = []

    def automatic(db_, user_, image_id):
        called.append(image_id)
        return "automatik"

    def selection_step(*args, **kwargs):
        raise AssertionError("Mit leerer Auswahl darf der Auswahl-Schritt nicht laufen")

    monkeypatch.setattr(service, "remove_background_for", automatic)
    monkeypatch.setattr(background, "remove_background_with_selection", selection_step)

    assert service.apply_selection_for(db, user, image.id, [], []) == "automatik"
    assert called == [image.id]
