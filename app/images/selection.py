"""Auswahl per Klick (US05, Erweiterung): Der Kunde tippt an, was graviert werden soll.

Zwei Modelle arbeiten zusammen (beide lokal, über das Paket ``rembg``):
    - u2net (app/images/background.py) findet das "vordere Hauptmotiv" im ganzen Bild und
      trennt feine Kanten (Haare) gut. Welches Objekt der Kunde meint, weiß es nicht.
    - SAM (Segment Anything, Modell "sam" = vit_b) liefert zu einem Klick die Form genau des
      angeklickten Objekts, an feinen Kanten aber nur grob.

Kombiniert wird so (siehe ``apply_selection``): Die Form kommt von SAM, die Kanten von u2net.

Warum das Embedding gemerkt wird: Der Encoder braucht auf dem Server (CPU) etwa 3,4 s pro
Bild, der Decoder für einen Klick nur etwa 0,1 s. Jeder Klick schickt alle bisherigen Punkte
noch einmal. Ohne Merken würde also jeder Klick 3,4 s kosten. Das Ergebnis des Encoders
(ein Array von etwa 4 MB) liegt deshalb im Arbeitsspeicher, höchstens MAX_CACHED Bilder.
Nach einem Neustart des Servers ist der Cache leer; der erste Klick kostet dann wieder 3,4 s.

Jeder Punkt wird einzeln dekodiert. Mehrere Personen in einem Aufruf liefern bei SAM nur ein
Teilstück (im Test nur 3 %), deshalb wird jede Personen-Auswahl als eigener Klick gemacht.

Das Modell wird erst beim ersten Klick geladen (rund 360 MB Download nach ~/.u2net).
Der Import von ``rembg`` steht nur in den lazy Funktionen, damit App und Tests ohne Modell
starten. Das Modul kennt weder Datenbank noch Bildspeicher; aufgerufen wird es aus
app/images/background.py.
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
from PIL import Image

# --------------------------------------------------------------------------- Grenzwerte

SAM_MODEL = "sam"  # rembg-Name für SAM (vit_b, ca. 360 MB)
# Eingangsgröße des Encoders (Höhe, Breite), wie in rembg.sessions.sam
SAM_INPUT_SIZE = (684, 1024)
SAM_TARGET = 1024
# Der Rand um die Auswahl wird um so viele Pixel erweitert, damit die feinen Kanten (Haare)
# von u2net nicht abgeschnitten werden. SAM liefert die Form nur grob.
SELECTION_GROW_PX = 8
# Liegt von einer Behalten-Maske weniger als dieser Anteil im u2net-Motiv, hat u2net das
# angetippte Objekt als Hintergrund entfernt (z. B. eine Blume oder eine Person hinten). Dann
# wird die Form von SAM selbst übernommen, sonst könnte der Kunde es nie zurückholen.
RECOVER_MAX_OVERLAP = 0.25
# Höchstzahl der Klicks je Auswahl (Schutz vor sehr langen Anfragen)
MAX_POINTS = 20
# Wie viele Bilder das Embedding im Arbeitsspeicher behalten (je etwa 4 MB)
MAX_CACHED = 8

# --------------------------------------------------------------------------- Datenformen


@dataclass
class Encoding:
    """Ergebnis des Encoders für ein Bild, gemerkt für weitere Klicks.

    Attributes:
        embedding: Bildmerkmale von SAM, Form 1 x 256 x 64 x 64 (float32).
        transform: 3 x 3 Matrix vom Originalbild zum Eingang des Encoders (Skalierung).
        size: (Höhe, Breite) des Originalbildes in Pixeln.
    """

    embedding: np.ndarray
    transform: np.ndarray
    size: tuple[int, int]


@dataclass
class SelectionPoint:
    """Ein Klick des Kunden.

    Attributes:
        x: Waagerechte Lage relativ zur Bildbreite, 0.0 (links) bis 1.0 (rechts).
        y: Senkrechte Lage relativ zur Bildhöhe, 0.0 (oben) bis 1.0 (unten).
        keep: True = behalten (Standard), False = entfernen.
    """

    x: float
    y: float
    keep: bool = True


# --------------------------------------------------------------------------- Modell (lazy)

_session = None
# Verhindert, dass zwei gleichzeitige erste Klicks das Modell doppelt laden.
_session_lock = threading.Lock()
_cache: "OrderedDict[str, Encoding]" = OrderedDict()
_cache_lock = threading.Lock()


def _get_session():
    """Lädt das SAM-Modell beim ersten Aufruf und merkt sich die Sitzung.

    Returns:
        rembg-Sitzung "sam" mit den Attributen ``encoder`` und ``decoder`` (onnxruntime).

    Raises:
        ImportError: rembg ist nicht installiert (siehe requirements.txt).
    """
    global _session
    with _session_lock:
        if _session is None:
            import rembg  # einziger Import von rembg in diesem Modul

            _session = rembg.new_session(SAM_MODEL)
    return _session


def _encode(image: Image.Image) -> Encoding:
    """Berechnet das Embedding eines Bildes (der langsame Schritt, rund 3,4 s auf der CPU).

    Vorverarbeitung wie in rembg.sessions.sam: Bild auf SAM_INPUT_SIZE verkleinern (das
    Seitenverhältnis bleibt), dann durch den Encoder. Der Import der Hilfsfunktionen steht
    hier, damit das Modul ohne rembg lädt. Tests ersetzen diese Funktion (monkeypatch).

    Args:
        image: Bild in der Ausrichtung, in der der Kunde es sieht (EXIF schon gedreht).

    Returns:
        Encoding mit Embedding, Umrechnungsmatrix und Größe des Originals.
    """
    from rembg.sessions.sam import warp_affine

    session = _get_session()
    rgb = np.array(image.convert("RGB"))
    height, width = rgb.shape[:2]
    scale = min(SAM_INPUT_SIZE[1] / width, SAM_INPUT_SIZE[0] / height)
    transform = np.array([[scale, 0, 0], [0, scale, 0], [0, 0, 1]], dtype=float)
    warped = warp_affine(rgb, transform[:2], SAM_INPUT_SIZE).astype(np.float32)
    input_name = session.encoder.get_inputs()[0].name
    embedding = session.encoder.run(None, {input_name: warped})[0]
    return Encoding(embedding=embedding, transform=transform, size=(height, width))


def _decode(encoding: Encoding, x_px: float, y_px: float) -> np.ndarray:
    """Liefert die Maske des Objekts an einer Stelle (0,1 s mit gemerktem Embedding).

    Ein einzelner Punkt mit Label 1 (= "dieses Objekt"). Der zweite, leere Punkt mit Label -1
    ist die Vorgabe von SAM für "kein Punkt" und gehört zum Aufruf dazu. Die Masken aller
    Ausgaben werden per ODER zusammengefasst und auf die Originalgröße zurückgerechnet.

    Args:
        encoding: gemerktes Ergebnis von ``_encode`` für dasselbe Bild.
        x_px: Klick waagerecht in Pixeln des Originals.
        y_px: Klick senkrecht in Pixeln des Originals.

    Returns:
        Bool-Array (Höhe x Breite des Originals), True = zum Objekt gehörend.
    """
    from rembg.sessions.sam import apply_coords

    session = _get_session()
    coords = np.array([[x_px, y_px], [0.0, 0.0]], dtype=float)[None]
    labels = np.array([1, -1], dtype=np.float32)[None]
    coords = apply_coords(coords, SAM_INPUT_SIZE, SAM_TARGET).astype(np.float32)
    coords = np.concatenate([coords, np.ones((1, coords.shape[1], 1), dtype=np.float32)], axis=2)
    coords = np.matmul(coords, encoding.transform.T)[:, :, :2].astype(np.float32)

    masks, _, _ = session.decoder.run(
        None,
        {
            "image_embeddings": encoding.embedding,
            "point_coords": coords,
            "point_labels": labels,
            "mask_input": np.zeros((1, 1, 256, 256), dtype=np.float32),
            "has_mask_input": np.zeros(1, dtype=np.float32),
            "orig_im_size": np.array(SAM_INPUT_SIZE, dtype=np.float32),
        },
    )
    # Die Masken liegen in Encoder-Größe (684 x 1024), das Bild steht oben links darin.
    # Warum nicht transform_masks aus rembg: Das rechnet jede Maske Pixel für Pixel in
    # Originalgröße um und braucht bei Handyfotos (z. B. 3664 x 2062) mehrere GB Speicher.
    # Hier wird erst ODER-verknüpft, der Bildteil ausgeschnitten und dann einmal mit Pillow
    # vergrößert: wenige MB, Millisekunden.
    height, width = encoding.size
    scale = encoding.transform[0, 0]
    small = (masks[0] > 0).any(axis=0)
    crop_h = max(1, min(small.shape[0], round(height * scale)))
    crop_w = max(1, min(small.shape[1], round(width * scale)))
    small = Image.fromarray((small[:crop_h, :crop_w] * 255).astype(np.uint8))
    return np.array(small.resize((width, height), Image.BILINEAR)) >= 128


def _encoding_for(cache_key: str, image: Image.Image) -> Encoding:
    """Gibt das gemerkte Embedding zurück oder berechnet und merkt es sich.

    Warum der Schlüssel der Speicherpfad des Originals: Jeder Upload bekommt einen
    eigenen, zufälligen Pfad. So passt ein gemerktes Embedding nie zu einem anderen Bild.
    Die Berechnung läuft außerhalb der Sperre, damit der Cache für andere Bilder frei bleibt.

    Raises:
        Alles, was ``_encode`` wirft (z. B. ImportError, wenn rembg fehlt).
    """
    with _cache_lock:
        encoding = _cache.get(cache_key)
        if encoding is not None:
            _cache.move_to_end(cache_key)
            return encoding
    encoding = _encode(image)
    with _cache_lock:
        _cache[cache_key] = encoding
        _cache.move_to_end(cache_key)
        while len(_cache) > MAX_CACHED:
            _cache.popitem(last=False)  # das am längsten nicht genutzte Bild fliegt raus
    return encoding


# --------------------------------------------------------------------------- Öffentliche Funktionen


def selection_masks(cache_key: str, image: Image.Image, points: list[SelectionPoint], separate_keep: bool = False):
    """Berechnet die Masken aller Behalten- und Entfernen-Punkte.

    Jeder Punkt wird einzeln dekodiert (siehe Modul-Docstring). Die Masken eines Modus
    werden per ODER vereint.

    Args:
        cache_key: Schlüssel für den Cache, hier der Speicherpfad des Originals.
        image: Originalbild in Kundenausrichtung (wird nur beim ersten Klick gebraucht).
        points: Klicks des Kunden, höchstens MAX_POINTS.
        separate_keep: True = die Behalten-Masken einzeln als Liste zurückgeben (für die
            Prüfung in ``apply_selection``, ob u2net ein angetipptes Objekt schon entfernt hat).

    Returns:
        Tupel (keep, remove). Jede Seite ist ein Bool-Array der Bildgröße oder None, wenn es
        keinen Punkt dieses Modus gibt. Mit ``separate_keep`` ist keep eine Liste von Masken.

    Raises:
        ValueError: mehr als MAX_POINTS Punkte.
    """
    if len(points) > MAX_POINTS:
        raise ValueError(f"höchstens {MAX_POINTS} Punkte")
    keep = None
    remove = None
    if not points:
        return keep, remove

    encoding = _encoding_for(cache_key, image)
    height, width = encoding.size
    for point in points:
        mask = _decode(encoding, point.x * width, point.y * height)
        if point.keep and separate_keep:
            keep = [mask] if keep is None else keep + [mask]
        elif point.keep:
            keep = mask if keep is None else (keep | mask)
        else:
            remove = mask if remove is None else (remove | mask)
    return keep, remove


def apply_selection(base: Image.Image, keep, remove) -> Image.Image:
    """Kombiniert das u2net-Ergebnis mit der Auswahl des Kunden.

    Regeln (warum so, siehe Modul-Docstring):
        - Gibt es Behalten-Punkte, bleibt nur, was in deren Masken liegt. Die Masken werden
          um SELECTION_GROW_PX Pixel erweitert, damit die Haarkanten von u2net erhalten bleiben.
        - Kommt keep als Liste einzelner Masken: Liegt eine Maske zu weniger als
          RECOVER_MAX_OVERLAP im u2net-Motiv, hat u2net das Objekt als Hintergrund entfernt.
          Dann wird die SAM-Form deckend übernommen (ohne feine Kanten), damit der Kunde es
          zurückholen kann.
        - Entfernen-Punkte löschen ihre Maske ganz (nicht erweitert).
        - Der Alpha-Wert des u2net-Ergebnisses bleibt überall sonst erhalten.

    Args:
        base: u2net-Ergebnis als RGBA-Bild (wird nicht verändert).
        keep: Bool-Maske der Behalten-Punkte, Liste solcher Masken (eine je Klick) oder None.
        remove: Bool-Maske der Entfernen-Punkte oder None.

    Returns:
        Neues RGBA-Bild mit kombiniertem Alpha-Kanal (noch ohne clean_alpha).
    """
    # scipy kommt mit rembg und wird hier lazy importiert, damit das Modul ohne rembg lädt.
    from scipy import ndimage

    pixels = np.array(base.convert("RGBA"))
    alpha = pixels[..., 3]
    if keep is not None:
        parts = [np.asarray(part, dtype=bool) for part in keep] if isinstance(keep, list) else [np.asarray(keep, dtype=bool)]
        # Welche Klicks hat u2net schon als Hintergrund entfernt? (vor dem Zuschneiden prüfen)
        motif = alpha > 128
        recovered = [
            part for part in parts if part.any() and (motif & part).sum() / part.sum() < RECOVER_MAX_OVERLAP
        ] if isinstance(keep, list) else []
        union = np.logical_or.reduce(parts)
        grown = ndimage.binary_dilation(union, iterations=SELECTION_GROW_PX)
        alpha[~grown] = 0
        for part in recovered:
            alpha[part] = 255
    if remove is not None:
        alpha[np.asarray(remove, dtype=bool)] = 0
    return Image.fromarray(pixels, mode="RGBA")
