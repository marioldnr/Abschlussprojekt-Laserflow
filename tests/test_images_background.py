"""Tests für app/images/background.py (US05): Hintergrund entfernen.

Ohne echtes Modell: ``background._run_model`` wird durch einen Fake ersetzt, der eine
Transparenzmaske mit festem Motivanteil liefert. So laufen die Tests schnell und ohne
rembg. Der Test mit dem echten Modell ist optional (siehe unten).
"""

import importlib.util
import io
import os
import sys

import numpy as np
import pytest
from PIL import Image

from app.images import background

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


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
    """Große Handyfotos werden auf MAX_WORK_PX verkleinert (Tempo, Dateigröße), Seitenverhältnis bleibt."""
    big = Image.new("RGB", (4000, 2250), (120, 80, 40))
    buffer = io.BytesIO()
    big.save(buffer, format="JPEG")

    result = background.remove_background(buffer.getvalue())

    width, height = Image.open(io.BytesIO(result.png)).size
    assert max(width, height) == background.MAX_WORK_PX
    assert abs(width / height - 4000 / 2250) < 0.01


def test_small_photo_is_not_enlarged(fake_model):
    small = Image.new("RGB", (800, 600), (120, 80, 40))
    buffer = io.BytesIO()
    small.save(buffer, format="PNG")

    result = background.remove_background(buffer.getvalue())

    assert Image.open(io.BytesIO(result.png)).size == (800, 600)
