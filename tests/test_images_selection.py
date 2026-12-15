"""Tests für app/images/selection.py und die Auswahl in app/images/background.py (US05, Erweiterung).

Ohne echtes Modell: ``selection._encode`` und ``selection._decode`` werden durch Fakes ersetzt.
Der Fake-SAM markiert die Hälfte des Bildes, auf der der Klick liegt. Der Fake für das
u2net-Modell (``background._run_model``) liefert eine feste Deckkraft. So sind alle Ergebnisse
vorhersagbar. Der Test mit dem echten Modell ist optional (siehe unten).
"""

import importlib.util
import io
import os

import numpy as np
import pytest
from PIL import Image

from app.images import background, selection

PNG_HEADER = b"\x89PNG\r\n\x1a\n"
WIDTH, HEIGHT = 200, 100


def image(width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    return Image.new("RGB", (width, height), (200, 200, 200))


def png_bytes(width: int = 100, height: int = 100) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 200, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


def opaque_rgba(width: int, height: int, share: float = 1.0) -> Image.Image:
    """u2net-Ersatz: die oberen ``share`` Anteile sind deckend, der Rest transparent."""
    alpha = np.zeros(width * height, dtype=np.uint8)
    alpha[: round(share * width * height)] = 255
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., :3] = 90
    rgba[..., 3] = alpha.reshape(height, width)
    return Image.fromarray(rgba, mode="RGBA")


@pytest.fixture(autouse=True)
def empty_cache():
    background.clear_caches()  # leert auch die gemerkten u2net-Masken
    yield
    background.clear_caches()


@pytest.fixture
def fake_sam(monkeypatch):
    """Ersetzt Encoder und Decoder. Der Decoder markiert die Bildhälfte, auf der der Klick liegt.

    ``encoded`` zählt die Aufrufe des Encoders, ``decoded`` merkt sich die Klicks in Pixeln.
    """
    state = {"encoded": 0, "decoded": []}

    def encode(img):
        state["encoded"] += 1
        height, width = np.asarray(img).shape[:2]
        return selection.Encoding(embedding=np.zeros((1, 1, 1, 1), np.float32), transform=np.eye(3), size=(height, width))

    def decode(encoding, x_px, y_px):
        state["decoded"].append((x_px, y_px))
        height, width = encoding.size
        mask = np.zeros((height, width), dtype=bool)
        if x_px < width / 2:
            mask[:, : width // 2] = True
        else:
            mask[:, width // 2 :] = True
        return mask

    monkeypatch.setattr(selection, "_encode", encode)
    monkeypatch.setattr(selection, "_decode", decode)
    return state


@pytest.fixture
def fake_u2net(monkeypatch):
    """u2net-Ersatz. ``state["share"]`` legt den Deckungsanteil fest."""
    state = {"share": 1.0}

    def run(content: bytes):
        width, height = Image.open(io.BytesIO(content)).size
        return opaque_rgba(width, height, state["share"])

    monkeypatch.setattr(background, "_run_model", run)
    return state


# --------------------------------------------------------------------------- Cache (Embedding merken)


def test_second_click_on_same_image_does_not_encode_again(fake_sam):
    point = selection.SelectionPoint(0.2, 0.5)
    selection.selection_masks("bild-1", image(), [point])
    selection.selection_masks("bild-1", image(), [point])
    assert fake_sam["encoded"] == 1


def test_other_image_is_encoded_separately(fake_sam):
    point = selection.SelectionPoint(0.2, 0.5)
    selection.selection_masks("bild-1", image(), [point])
    selection.selection_masks("bild-2", image(), [point])
    assert fake_sam["encoded"] == 2


def test_cache_evicts_least_recently_used_image(fake_sam):
    point = selection.SelectionPoint(0.2, 0.5)
    for index in range(selection.MAX_CACHED + 1):
        selection.selection_masks(f"bild-{index}", image(), [point])

    assert len(selection._cache) == selection.MAX_CACHED
    assert "bild-0" not in selection._cache  # der älteste fliegt raus
    assert "bild-1" in selection._cache


def test_using_an_image_keeps_it_in_cache(fake_sam):
    point = selection.SelectionPoint(0.2, 0.5)
    for index in range(selection.MAX_CACHED):
        selection.selection_masks(f"bild-{index}", image(), [point])
    selection.selection_masks("bild-0", image(), [point])  # wird wieder benutzt
    selection.selection_masks("neu", image(), [point])  # verdrängt jetzt bild-1

    assert "bild-0" in selection._cache
    assert "bild-1" not in selection._cache


# --------------------------------------------------------------------------- selection_masks


def test_each_point_is_decoded_on_its_own(fake_sam):
    points = [selection.SelectionPoint(0.1, 0.5), selection.SelectionPoint(0.9, 0.5)]
    selection.selection_masks("bild-1", image(), points)
    assert len(fake_sam["decoded"]) == 2


def test_keep_points_are_united(fake_sam):
    points = [selection.SelectionPoint(0.1, 0.5), selection.SelectionPoint(0.9, 0.5)]
    keep, remove = selection.selection_masks("bild-1", image(), points)
    assert keep.all()
    assert remove is None


def test_remove_points_are_separate_from_keep(fake_sam):
    points = [selection.SelectionPoint(0.1, 0.5, keep=True), selection.SelectionPoint(0.9, 0.5, keep=False)]
    keep, remove = selection.selection_masks("bild-1", image(), points)
    assert keep[:, : WIDTH // 2].all() and not keep[:, WIDTH // 2 :].any()
    assert remove[:, WIDTH // 2 :].all() and not remove[:, : WIDTH // 2].any()


def test_no_points_gives_no_masks_and_no_model_call(fake_sam):
    assert selection.selection_masks("bild-1", image(), []) == (None, None)
    assert fake_sam["encoded"] == 0


def test_too_many_points_are_rejected(fake_sam):
    points = [selection.SelectionPoint(0.5, 0.5)] * (selection.MAX_POINTS + 1)
    with pytest.raises(ValueError):
        selection.selection_masks("bild-1", image(), points)


def test_relative_coordinates_become_pixels_at_the_edges(fake_sam):
    points = [selection.SelectionPoint(0.0, 0.0), selection.SelectionPoint(1.0, 1.0)]
    selection.selection_masks("bild-1", image(), points)
    assert fake_sam["decoded"] == [(0.0, 0.0), (float(WIDTH), float(HEIGHT))]


def test_relative_coordinates_are_scaled_to_original_size(fake_sam):
    selection.selection_masks("bild-1", image(), [selection.SelectionPoint(0.25, 0.5)])
    assert fake_sam["decoded"] == [(WIDTH * 0.25, HEIGHT * 0.5)]


# --------------------------------------------------------------------------- apply_selection


def test_keep_cuts_away_everything_outside():
    base = opaque_rgba(100, 100)
    keep = np.zeros((100, 100), dtype=bool)
    keep[:, :50] = True
    alpha = np.asarray(selection.apply_selection(base, keep, None))[..., 3]

    assert alpha[:, :50].min() == 255
    assert alpha[:, 58:].max() == 0  # weit weg vom Klick: weg


def test_keep_grows_by_selection_grow_px_to_protect_edges():
    base = opaque_rgba(100, 100)
    keep = np.zeros((100, 100), dtype=bool)
    keep[:, :50] = True
    alpha = np.asarray(selection.apply_selection(base, keep, None))[..., 3]

    grow = selection.SELECTION_GROW_PX
    assert alpha[50, 49 + grow] == 255  # Haarkante, noch innerhalb der Erweiterung
    assert alpha[50, 49 + grow + 1] == 0  # eine Zeile weiter: weg


def test_remove_deletes_its_area_without_growing():
    base = opaque_rgba(100, 100)
    remove = np.zeros((100, 100), dtype=bool)
    remove[40:60, 40:60] = True
    alpha = np.asarray(selection.apply_selection(base, None, remove))[..., 3]

    assert alpha[40:60, 40:60].max() == 0
    assert alpha[39, 50] == 255  # keine Erweiterung um die Entfernen-Fläche


def test_keep_and_remove_combined():
    base = opaque_rgba(100, 100)
    keep = np.zeros((100, 100), dtype=bool)
    keep[:, :50] = True
    remove = np.zeros((100, 100), dtype=bool)
    remove[0:10, 0:10] = True
    alpha = np.asarray(selection.apply_selection(base, keep, remove))[..., 3]

    assert alpha[0:10, 0:10].max() == 0
    assert alpha[20, 20] == 255


def test_without_points_alpha_stays_as_it_was():
    base = opaque_rgba(100, 100, share=0.3)
    result = selection.apply_selection(base, None, None)
    assert np.array_equal(np.asarray(result), np.asarray(base))


def test_keep_nothing_leaves_fully_transparent():
    base = opaque_rgba(100, 100)
    keep = np.zeros((100, 100), dtype=bool)
    alpha = np.asarray(selection.apply_selection(base, keep, None))[..., 3]
    assert alpha.max() == 0


def test_apply_selection_does_not_change_the_input():
    base = opaque_rgba(100, 100)
    keep = np.zeros((100, 100), dtype=bool)
    selection.apply_selection(base, keep, None)
    assert base.getpixel((0, 0))[3] == 255


# --------------------------------------------------------------------------- remove_background_with_selection


def test_selection_gives_cut_out_of_clicked_half(fake_sam, fake_u2net):
    points = [selection.SelectionPoint(0.1, 0.5)]
    result = background.remove_background_with_selection(png_bytes(), "bild-1", points)

    assert result.motif_found is True
    assert result.png.startswith(PNG_HEADER)
    assert 0.5 <= result.motif_share <= 0.65  # eine Hälfte plus Erweiterung


def test_selection_that_leaves_nothing_is_no_motif(fake_sam, fake_u2net):
    # Dieselbe Stelle behalten und entfernen: Entfernen gewinnt, es bleibt nichts übrig.
    points = [selection.SelectionPoint(0.1, 0.5), selection.SelectionPoint(0.1, 0.5, keep=False)]
    fake_u2net["share"] = 0.0  # Ränder der Erweiterung bleiben so auch leer
    result = background.remove_background_with_selection(png_bytes(), "bild-1", points)
    assert result.motif_found is False
    assert result.png is None


def test_selection_above_upper_limit_still_counts(fake_sam, fake_u2net):
    """Die obere Grenze (98 %) gilt bei der Auswahl nicht: der Kunde hat bewusst alles behalten."""
    points = [selection.SelectionPoint(0.1, 0.5), selection.SelectionPoint(0.9, 0.5)]
    result = background.remove_background_with_selection(png_bytes(), "bild-1", points)
    assert result.motif_share == pytest.approx(1.0)
    assert result.motif_found is True


def test_empty_points_behave_like_automatic(fake_sam, fake_u2net):
    fake_u2net["share"] = 0.5
    auto = background.remove_background(png_bytes())
    with_empty = background.remove_background_with_selection(png_bytes(), "bild-1", [])
    assert with_empty.motif_found == auto.motif_found is True
    assert with_empty.motif_share == pytest.approx(auto.motif_share)
    assert fake_sam["encoded"] == 0


# --------------------------------------------------------------------------- optional: echtes Modell

REAL_MODEL = importlib.util.find_spec("rembg") is not None and os.environ.get("LASERFLOW_KI_TEST") == "1"


@pytest.mark.skipif(not REAL_MODEL, reason="Echtes SAM nur mit installiertem rembg und LASERFLOW_KI_TEST=1")
def test_real_sam_runs_with_a_click():
    """Prüft nur, dass SAM und u2net zusammen laufen und ein Ergebnis liefern. Die Qualität
    wird mit echten Fotos von Hand geprüft (siehe docs/module/bild-upload.md)."""
    buffer = io.BytesIO()
    picture = Image.new("RGB", (400, 300), (240, 240, 240))
    picture.paste((30, 30, 30), (120, 80, 280, 220))
    picture.save(buffer, format="PNG")

    result = background.remove_background_with_selection(
        buffer.getvalue(), "echt-test", [selection.SelectionPoint(0.5, 0.5)]
    )
    assert isinstance(result, background.BackgroundResult)
    assert 0.0 <= result.motif_share <= 1.0
    if result.motif_found:
        assert result.png.startswith(PNG_HEADER)


# --------------------------------------------------------------------------- Zurückholen, was u2net entfernt hat


def test_keep_click_on_object_u2net_removed_brings_it_back():
    """Tippt der Kunde auf etwas, das u2net als Hintergrund entfernt hat, wird die SAM-Form übernommen."""
    base = opaque_rgba(100, 100)
    pixels = np.array(base)
    pixels[:, 50:, 3] = 0  # rechte Hälfte hat u2net entfernt
    base = Image.fromarray(pixels, mode="RGBA")
    person = np.zeros((100, 100), dtype=bool)
    person[:, :40] = True  # links, im u2net-Motiv
    flower = np.zeros((100, 100), dtype=bool)
    flower[40:60, 70:90] = True  # rechts, von u2net entfernt

    alpha = np.asarray(selection.apply_selection(base, [person, flower], None))[..., 3]

    assert alpha[40:60, 70:90].min() == 255  # Blume ist wieder da
    assert alpha[:, :40].min() == 255  # Person bleibt
    assert alpha[0:30, 70:90].max() == 0  # Rest rechts bleibt weg


def test_keep_click_mostly_inside_motif_keeps_u2net_edges():
    base = opaque_rgba(100, 100)
    pixels = np.array(base)
    pixels[:, 45:, 3] = 0
    base = Image.fromarray(pixels, mode="RGBA")
    person = np.zeros((100, 100), dtype=bool)
    person[:, :50] = True  # 90 % im Motiv -> keine Übernahme der SAM-Form

    alpha = np.asarray(selection.apply_selection(base, [person], None))[..., 3]

    assert alpha[:, 45:50].max() == 0  # u2net-Kante gilt weiter


def test_separate_keep_returns_one_mask_per_click(fake_sam):
    points = [selection.SelectionPoint(0.1, 0.5), selection.SelectionPoint(0.9, 0.5)]
    keep, remove = selection.selection_masks("bild-1", image(), points, separate_keep=True)
    assert isinstance(keep, list) and len(keep) == 2
    assert remove is None


# --------------------------------------------------------------------------- Pinsel (US05, Erweiterung)

GREY = (10, 20, 30)


def stroke(points, size=0.1, keep=True):
    """Pinselstrich wie vom Frontend: Punkte relativ zum Bild, Dicke relativ zur Breite."""
    return selection.Stroke(points=tuple(points), size=size, keep=keep)


def test_stroke_mask_draws_a_line_between_its_points():
    mask = selection.stroke_mask((100, 100), [stroke([(0.1, 0.5), (0.9, 0.5)], size=0.1)], keep=True)
    assert mask.shape == (100, 100)
    assert mask[50, 10] and mask[50, 50] and mask[50, 90]  # auf der Linie
    assert not mask[10, 50] and not mask[90, 50]  # weit weg von der Linie


def test_stroke_width_follows_size_of_image_width():
    # Dicke 0,1 von 100 px = 10 px, also reicht die Linie etwa 5 px über und unter die Mitte
    mask = selection.stroke_mask((100, 100), [stroke([(0.1, 0.5), (0.9, 0.5)], size=0.1)], keep=True)
    rows = np.flatnonzero(mask[:, 50])
    assert 9 <= len(rows) <= 11
    assert rows.min() >= 44 and rows.max() <= 56


def test_single_point_gives_a_disc():
    mask = selection.stroke_mask((100, 100), [stroke([(0.5, 0.5)], size=0.2)], keep=True)
    assert mask[50, 50]
    assert not mask[0, 0]
    assert mask.sum() > 200  # Kreis mit Radius 10 px, also etwa 314 Pixel


def test_very_thin_stroke_is_at_least_one_pixel():
    mask = selection.stroke_mask((100, 100), [stroke([(0.5, 0.5)], size=0.001)], keep=True)
    assert mask.sum() >= 1


def test_stroke_mask_keeps_keep_and_remove_apart():
    strokes = [stroke([(0.1, 0.1)], keep=True), stroke([(0.9, 0.9)], keep=False)]
    keep_mask = selection.stroke_mask((100, 100), strokes, keep=True)
    remove_mask = selection.stroke_mask((100, 100), strokes, keep=False)
    assert keep_mask[10, 10] and not keep_mask[90, 90]
    assert remove_mask[90, 90] and not remove_mask[10, 10]


def test_stroke_mask_is_none_without_strokes_of_that_mode():
    only_keep = [stroke([(0.5, 0.5)], keep=True)]
    assert selection.stroke_mask((100, 100), only_keep, keep=False) is None
    assert selection.stroke_mask((100, 100), [], keep=True) is None


def test_keep_stroke_takes_original_colour_and_full_alpha():
    base = Image.new("RGBA", (100, 100), (0, 0, 0, 0))  # u2net hat hier nichts gefunden
    original = Image.new("RGB", (100, 100), GREY)
    result = np.asarray(selection.apply_strokes(base, original, [stroke([(0.1, 0.5), (0.9, 0.5)], keep=True)]))
    assert tuple(result[50, 50]) == (*GREY, 255)
    assert result[0, 0, 3] == 0  # außerhalb des Strichs bleibt es wie vorher


def test_remove_stroke_sets_alpha_to_zero():
    base = Image.new("RGBA", (100, 100), (200, 0, 0, 255))
    original = Image.new("RGB", (100, 100), GREY)
    result = np.asarray(selection.apply_strokes(base, original, [stroke([(0.5, 0.5)], size=0.2, keep=False)]))
    assert result[50, 50, 3] == 0
    assert result[0, 0, 3] == 255
    assert tuple(result[50, 50, :3]) == (200, 0, 0)  # Farbe wird beim Entfernen nicht geändert


def test_later_stroke_wins_where_strokes_overlap():
    base = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    original = Image.new("RGB", (100, 100), GREY)
    keep = stroke([(0.5, 0.5)], size=0.2, keep=True)
    remove = stroke([(0.5, 0.5)], size=0.2, keep=False)
    assert np.asarray(selection.apply_strokes(base, original, [keep, remove]))[50, 50, 3] == 0
    # Umgekehrt: zu viel entfernt, dann mit "Behalten" zurückgemalt
    assert np.asarray(selection.apply_strokes(base, original, [remove, keep]))[50, 50, 3] == 255


def test_apply_strokes_does_not_change_the_inputs():
    base = Image.new("RGBA", (100, 100), (1, 2, 3, 255))
    original = Image.new("RGB", (100, 100), GREY)
    selection.apply_strokes(base, original, [stroke([(0.5, 0.5)], size=0.2, keep=False)])
    assert base.getpixel((50, 50)) == (1, 2, 3, 255)
    assert original.getpixel((50, 50)) == GREY


def test_apply_strokes_without_strokes_is_a_copy_of_base():
    base = Image.new("RGBA", (10, 10), (5, 6, 7, 128))
    result = selection.apply_strokes(base, Image.new("RGB", (10, 10)), [])
    assert result is not base
    assert result.getpixel((3, 3)) == (5, 6, 7, 128)


def test_stroke_limits_match_the_frontend_constants():
    assert selection.MAX_STROKES == 30
    assert selection.MAX_STROKE_POINTS == 500
