"""Tests für app/images/background.py (US05): Hintergrund entfernen.

Ohne echtes Modell: ``background._run_model`` wird durch einen Fake ersetzt, der eine
Transparenzmaske mit festem Motivanteil liefert. So laufen die Tests schnell und ohne
rembg. Der Test mit dem echten Modell ist optional (siehe unten).
"""

import importlib.util
import io
import logging
import os
import sys

import numpy as np
import pytest
from PIL import Image

from app.images import background, selection

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def empty_caches():
    """Jeder Test startet mit leeren Masken- und Embedding-Zwischenspeichern."""
    background.clear_caches()
    yield
    background.clear_caches()


def png_bytes(width: int = 100, height: int = 100) -> bytes:
    """Einfaches PNG (Inhalt egal, das Modell wird ersetzt)."""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 200, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


def fake_result(content: bytes, share: float) -> Image.Image:
    """Ersatz für das KI-Modell: die oberen ``share`` Anteile des Bildes sind deckend, der Rest transparent."""
    width, height = Image.open(io.BytesIO(content)).size
    alpha = np.zeros(width * height, dtype=np.uint8)
    alpha[: round(share * width * height)] = 255
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., :3] = 90
    rgba[..., 3] = alpha.reshape(height, width)
    return Image.fromarray(rgba, mode="RGBA")


@pytest.fixture
def fake_model(monkeypatch):
    """Ersetzt das Modell. Der Test legt den Motivanteil in ``state`` fest, ``calls`` merkt die Eingaben."""
    state = {"share": 0.5, "calls": []}

    def run(content: bytes) -> Image.Image:
        state["calls"].append(content)
        return fake_result(content, state["share"])

    monkeypatch.setattr(background, "_run_model", run)
    return state


# --------------------------------------------------------------------------- clean_alpha


def test_clean_alpha_sets_weak_values_to_zero_only():
    rgba = np.zeros((1, 4, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[0, :, 3] = [10, 19, 20, 255]  # unter 20 → 0, ab 20 bleibt
    image = Image.fromarray(rgba, mode="RGBA")

    cleaned = np.asarray(background.clean_alpha(image))
    assert cleaned[0, :, 3].tolist() == [0, 0, 20, 255]
    assert cleaned[0, :, :3].tolist() == [[255, 255, 255]] * 4  # Farben unverändert


def test_clean_alpha_does_not_change_the_input():
    image = Image.new("RGBA", (2, 2), (1, 2, 3, 10))
    background.clean_alpha(image)
    assert image.getpixel((0, 0)) == (1, 2, 3, 10)


# --------------------------------------------------------------------------- motif_share und Grenzen


@pytest.mark.parametrize("share", [0.0, 0.25, 0.5, 1.0])
def test_motif_share_counts_opaque_pixels(share):
    image = fake_result(png_bytes(), share)
    assert background.motif_share(image) == pytest.approx(share, abs=0.01)


def test_motif_share_ignores_half_transparent_pixels():
    rgba = np.zeros((1, 4, 4), dtype=np.uint8)
    rgba[0, :, 3] = [128, 129, 255, 0]  # 128 zählt nicht (nur > 128), 129 und 255 zählen
    assert background.motif_share(Image.fromarray(rgba, mode="RGBA")) == pytest.approx(2 / 4)


@pytest.mark.parametrize(
    ("share", "expected"),
    [(0.019, False), (0.02, True), (0.5, True), (0.98, True), (0.981, False), (0.0, False), (1.0, False)],
)
def test_motif_share_limits_are_inclusive(share, expected):
    assert background.is_motif_share_ok(share) is expected


# --------------------------------------------------------------------------- remove_background


def test_motif_found_returns_png_with_cleaned_background(fake_model):
    result = background.remove_background(png_bytes())

    assert result.motif_found is True
    assert result.png.startswith(PNG_HEADER)
    assert result.motif_share == pytest.approx(0.5, abs=0.01)
    assert result.seconds >= 0
    freigestellt = Image.open(io.BytesIO(result.png))
    assert freigestellt.size == (100, 100)
    assert freigestellt.mode == "RGBA"


def test_weak_edge_pixels_are_removed_in_output(fake_model, monkeypatch):
    def with_edge(content):
        image = fake_result(content, 0.5)
        rgba = np.asarray(image).copy()
        rgba[0, :, 3] = 10  # Randreste, die nach dem Bereinigen 0 sein müssen
        return Image.fromarray(rgba, mode="RGBA")

    monkeypatch.setattr(background, "_run_model", with_edge)
    result = background.remove_background(png_bytes())
    assert np.asarray(Image.open(io.BytesIO(result.png)))[0, :, 3].max() == 0


def test_fully_transparent_result_is_no_motif(fake_model):
    fake_model["share"] = 0.0
    result = background.remove_background(png_bytes())
    assert result.motif_found is False
    assert result.png is None
    assert result.motif_share == 0.0


def test_fully_opaque_result_is_no_motif(fake_model):
    fake_model["share"] = 1.0
    result = background.remove_background(png_bytes())
    assert result.motif_found is False
    assert result.png is None


def test_share_at_limits_still_counts_as_motif(fake_model):
    fake_model["share"] = 0.02
    assert background.remove_background(png_bytes()).motif_found is True
    fake_model["share"] = 0.98
    assert background.remove_background(png_bytes()).motif_found is True


def test_share_just_below_lower_limit_is_no_motif(fake_model):
    fake_model["share"] = 0.01  # 100 von 10000 Pixeln
    assert background.remove_background(png_bytes()).motif_found is False


def test_model_gets_image_turned_by_exif(fake_model):
    """Hochformat-Foto mit EXIF-Drehung: das Modell bekommt das aufrechte Bild (Breite und Höhe getauscht)."""
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: 90° drehen
    Image.new("RGB", (200, 100), (10, 10, 10)).save(buffer, format="JPEG", exif=exif.tobytes())

    background.remove_background(buffer.getvalue())
    sent = Image.open(io.BytesIO(fake_model["calls"][0]))
    assert sent.size == (100, 200)


def test_model_is_called_with_png_bytes(fake_model):
    background.remove_background(png_bytes())
    assert fake_model["calls"][0].startswith(PNG_HEADER)


# --------------------------------------------------------------------------- Modell laden


def test_get_session_without_rembg_raises_import_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "rembg", None)
    monkeypatch.setattr(background, "_session", None)
    monkeypatch.setattr(background, "_remove", None)
    with pytest.raises(ImportError):
        background._get_session()


# --------------------------------------------------------------------------- optional: echtes Modell

REAL_MODEL = importlib.util.find_spec("rembg") is not None and os.environ.get("LASERFLOW_KI_TEST") == "1"


@pytest.mark.skipif(not REAL_MODEL, reason="Echtes Modell nur mit installiertem rembg und LASERFLOW_KI_TEST=1")
def test_real_model_runs_and_returns_a_result():
    """Prüft nur, dass das echte Modell läuft und ein Ergebnis liefert. Die Qualität
    der Freistellung wird mit echten Fotos von Hand geprüft (siehe docs/module/bild-upload.md)."""
    buffer = io.BytesIO()
    image = Image.new("RGB", (400, 300), (240, 240, 240))
    image.paste((30, 30, 30), (120, 80, 280, 220))
    image.save(buffer, format="PNG")

    result = background.remove_background(buffer.getvalue())
    assert isinstance(result, background.BackgroundResult)
    assert 0.0 <= result.motif_share <= 1.0
    if result.motif_found:
        assert result.png.startswith(PNG_HEADER)


def test_large_photo_is_scaled_down_before_the_model(fake_model):
    """Große Handyfotos werden auf die Arbeitsgröße (Standard DEFAULT_WORK_PX) verkleinert, Seitenverhältnis bleibt."""
    big = Image.new("RGB", (4000, 2250), (120, 80, 40))
    buffer = io.BytesIO()
    big.save(buffer, format="JPEG")

    result = background.remove_background(buffer.getvalue())

    width, height = Image.open(io.BytesIO(result.png)).size
    assert max(width, height) == background.DEFAULT_WORK_PX
    assert abs(width / height - 4000 / 2250) < 0.01


def test_small_photo_is_not_enlarged(fake_model):
    small = Image.new("RGB", (800, 600), (120, 80, 40))
    buffer = io.BytesIO()
    small.save(buffer, format="PNG")

    result = background.remove_background(buffer.getvalue())

    assert Image.open(io.BytesIO(result.png)).size == (800, 600)


# --------------------------------------------------------------------------- Arbeitsgröße (Tempo, US05)


@pytest.mark.parametrize(
    ("target", "expected"),
    [(None, 1200), ((780, 580), 1200), ((1580, 1180), 1580), ((2980, 1980), 2000)],
)
def test_work_px_for_follows_target_within_limits(target, expected):
    assert background.work_px_for(target) == expected


@pytest.mark.parametrize("work_px", [1200, 1580])
def test_work_px_sets_the_longest_side(fake_model, work_px):
    buffer = io.BytesIO()
    Image.new("RGB", (3000, 2000), (120, 80, 40)).save(buffer, format="PNG")

    result = background.remove_background(buffer.getvalue(), work_px=work_px)

    assert max(Image.open(io.BytesIO(result.png)).size) == work_px


# --------------------------------------------------------------------------- Zwischenspeicher für Masken (US05, Tempo)

LEFT = selection.SelectionPoint(0.2, 0.5, keep=True)
RIGHT = selection.SelectionPoint(0.8, 0.5, keep=True)


@pytest.fixture
def fake_sam(monkeypatch):
    """SAM-Ersatz wie in test_images_selection: Der Klick markiert die Bildhälfte, auf der er liegt."""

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


def test_second_click_uses_the_stored_mask(fake_model, fake_sam):
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT, RIGHT])

    assert len(fake_model["calls"]) == 1  # u2net nur einmal


def test_automatic_cutout_always_runs_the_model(fake_model):
    background.remove_background(png_bytes(), cache_key="bild-1")
    background.remove_background(png_bytes(), cache_key="bild-1")

    assert len(fake_model["calls"]) == 2  # Automatik rechnet immer neu


def test_automatic_cutout_stores_the_mask_for_later_clicks(fake_model, fake_sam):
    background.remove_background(png_bytes(), cache_key="bild-1")
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])

    assert len(fake_model["calls"]) == 1


def test_other_work_px_is_calculated_again(fake_model, fake_sam):
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT], work_px=1200)
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT], work_px=1580)

    assert len(fake_model["calls"]) == 2


def test_forget_removes_mask_and_embedding_of_this_image_only(fake_model, fake_sam):
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])
    background.remove_background_with_selection(png_bytes(), "bild-10", [LEFT])

    background.forget("bild-1")

    assert not any(key.startswith("bild-1@") for key in background._mask_cache)
    assert not any(key.startswith("bild-1@") for key in selection._cache)
    assert any(key.startswith("bild-10@") for key in background._mask_cache)  # anderes Bild bleibt
    assert any(key.startswith("bild-10@") for key in selection._cache)


def test_timing_line_marks_a_mask_from_memory(fake_model, fake_sam, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.laserflow")
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])
    background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])

    lines = [record.getMessage() for record in caplog.records if record.name == "uvicorn.error.laserflow"]
    assert len(lines) == 2
    assert lines[0].startswith("Freistellen 100x100 px: vorbereiten ")
    assert "(gemerkt)" not in lines[0]
    assert "(gemerkt)" in lines[1]


# --------------------------------------------------------------------------- Vorwärmen (US05, Tempo)


def test_warm_up_swallows_errors(monkeypatch):
    def broken():
        raise ImportError("rembg fehlt")

    monkeypatch.setattr(background, "_get_session", broken)
    background.warm_up()  # darf keine Ausnahme werfen


# --------------------------------------------------------------------------- Pinsel (US05, Erweiterung)


def brush(points, size=0.2, keep=True):
    return selection.Stroke(points=tuple(points), size=size, keep=keep)


def test_strokes_alone_use_the_stored_mask(fake_model):
    background.remove_background(png_bytes(), cache_key="bild-1")
    background.remove_background_with_selection(png_bytes(), "bild-1", [], strokes=[brush([(0.5, 0.5)])])

    assert len(fake_model["calls"]) == 1  # u2net nur einmal, der Pinsel nutzt die Maske


def test_strokes_alone_without_stored_mask_run_the_model_once(fake_model):
    result = background.remove_background_with_selection(
        png_bytes(), "bild-2", [], strokes=[brush([(0.5, 0.5)])]
    )
    assert result.motif_found is True
    assert len(fake_model["calls"]) == 1


def test_remove_stroke_after_the_clicks_overwrites_them(fake_model, fake_sam):
    # Klick links behält die linke Hälfte, der Pinsel entfernt oben links danach wieder
    result = background.remove_background_with_selection(
        png_bytes(), "bild-1", [LEFT], strokes=[brush([(0.1, 0.1)], size=0.2, keep=False)]
    )
    cutout = Image.open(io.BytesIO(result.png)).convert("RGBA")
    assert cutout.getpixel((10, 10))[3] == 0  # vorher deckend (u2net oben, SAM links), jetzt weg
    assert cutout.getpixel((40, 10))[3] == 255  # außerhalb des Pinsels bleibt es, wie es war


def test_keep_stroke_after_the_clicks_restores_what_clicks_left_out(fake_model, fake_sam):
    # Klick links schneidet die rechte Hälfte weg, der Pinsel holt unten rechts wieder etwas zurück
    result = background.remove_background_with_selection(
        png_bytes(), "bild-1", [LEFT], strokes=[brush([(0.9, 0.9)], size=0.2, keep=True)]
    )
    cutout = Image.open(io.BytesIO(result.png)).convert("RGBA")
    assert cutout.getpixel((90, 90))[:3] == (200, 200, 200)  # Farbe aus dem Original
    assert cutout.getpixel((90, 90))[3] == 255


def test_remove_stroke_over_everything_gives_no_motif(fake_model):
    grid = [(x / 10, y / 10) for x in range(11) for y in range(11)]  # dicht genug, dass nichts übrig bleibt
    result = background.remove_background_with_selection(
        png_bytes(), "bild-1", [], strokes=[brush(grid, size=0.2, keep=False)]
    )
    assert result.motif_found is False
    assert result.png is None


def test_strokes_default_to_none_like_no_strokes(fake_model, fake_sam):
    result = background.remove_background_with_selection(png_bytes(), "bild-1", [LEFT])
    assert result.motif_found is True
