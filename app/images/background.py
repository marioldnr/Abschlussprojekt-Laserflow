"""Hintergrund entfernen (US05): Hauptmotiv erkennen und freistellen, lokal per KI.

Das Modul nutzt das vortrainierte Modell u2net über das Paket ``rembg``. Es läuft auf dem
eigenen Server, Bilder gehen an keinen externen Dienst (Akzeptanzkriterium 6 von US05).

Ablauf (siehe ``remove_background``):
    1. Bild laut EXIF drehen (wie in quality.open_image), damit Original und Freistellung
       gleich ausgerichtet sind.
    2. KI-Modell berechnet eine Transparenzmaske (Alpha-Kanal).
    3. Schwache Alpha-Werte werden auf 0 gesetzt (Randreste, die sonst mitgraviert würden).
    4. Anteil der deckenden Pixel prüfen: liegt er außerhalb der Grenzen, gibt es kein
       eindeutiges Motiv und es wird kein Freistellbild erzeugt.

Das Modul kennt weder Datenbank noch Bildspeicher. Es bekommt Bild-Bytes und gibt ein
Ergebnis zurück. Aufgerufen wird es aus app/images/service.py.

Das Modell wird erst beim ersten Freistellen geladen (ca. 176 MB Download nach ~/.u2net)
und danach im Speicher gehalten. Der Import von ``rembg`` steht nur in ``_get_session``,
damit die App und die Tests ohne installiertes Modell starten.
"""

import io
import threading
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image

from app.images import quality, selection

# --------------------------------------------------------------------------- Grenzwerte

MODEL_NAME = "u2net"  # vortrainiertes Modell aus rembg, läuft lokal auf dem Server
# Alpha-Werte unter diesem Wert werden 0 (Randreste des Modells, 0–255)
ALPHA_CUTOFF = 20
# Anteil der deckenden Pixel (Alpha > 128) am Bild. Darunter oder darüber gibt es kein
# eindeutiges Motiv: kein Freistellbild, der Kunde arbeitet mit dem Original weiter.
MIN_MOTIF_SHARE = 0.02
MAX_MOTIF_SHARE = 0.98
# Untergrenze bei der Auswahl per Klick. Kleiner als MIN_MOTIF_SHARE, weil der Kunde bewusst
# auch kleine Dinge wählen darf (z. B. nur ein Gesicht oder eine Blume). Darunter ist praktisch
# nichts übrig.
MIN_SELECTION_SHARE = 0.002
OPAQUE_ALPHA = 128
# Längste Seite, mit der freigestellt wird. Warum: Handyfotos haben oft 4000 px und mehr.
# Die Gravur braucht nur (Gravurbereich - 2 mm) x 10 px/mm, z. B. 780 x 580 px. Größere Bilder
# kosten nur Zeit und erzeugen PNG-Dateien von 8 MB und mehr, die bei jedem Klick über das
# Netz zum Bildspeicher (Neon) und zurück in den Browser müssen. 2000 px lassen Reserve für
# größere Produkte. Das Original bleibt unverändert gespeichert.
MAX_WORK_PX = 2000

# --------------------------------------------------------------------------- Modell (lazy)

_session = None
_remove = None
# Verhindert, dass zwei gleichzeitige erste Anfragen das Modell doppelt laden (je ~176 MB).
_session_lock = threading.Lock()


def _get_session():
    """Lädt das Modell beim ersten Aufruf und merkt sich die Sitzung.

    Der Import von ``rembg`` steht absichtlich nur hier: Ohne installiertes Paket starten
    App und Tests trotzdem. Zusammen mit der Sitzung wird die Funktion ``rembg.remove``
    gemerkt, damit ``_run_model`` sie ohne eigenen Import aufrufen kann.

    Returns:
        Die rembg-Sitzung mit dem Modell MODEL_NAME.

    Raises:
        ImportError: rembg ist nicht installiert (siehe requirements.txt).
    """
    global _session, _remove
    with _session_lock:
        if _session is None:
            import rembg  # einziger Import von rembg im Modul

            _session = rembg.new_session(MODEL_NAME)
            _remove = rembg.remove
    return _session


def _run_model(content: bytes) -> Image.Image:
    """Führt das KI-Modell aus und liefert das Bild mit Transparenz (RGBA).

    Diese Funktion wird in den Tests durch einen Fake ersetzt (monkeypatch), damit kein
    echtes Modell nötig ist.

    Args:
        content: Bild als PNG-Bytes.

    Returns:
        PIL-Bild im Modus RGBA, dessen Alpha-Kanal die Maske des Motivs ist.
    """
    session = _get_session()
    # rembg bekommt ein Pillow-Bild statt Bytes und gibt dann auch ein Pillow-Bild zurück.
    # Warum: Bei Bytes kodiert rembg das Ergebnis selbst als PNG, das kostet bei großen
    # Handyfotos über eine Sekunde, nur um es danach wieder zu öffnen.
    output = _remove(Image.open(io.BytesIO(content)), session=session)
    return output.convert("RGBA")


# --------------------------------------------------------------------------- Ergebnis


@dataclass
class BackgroundResult:
    """Ergebnis des Freistellens.

    Attributes:
        png: Freigestelltes Bild als PNG-Bytes, None wenn kein eindeutiges Motiv erkannt wurde.
        motif_found: True, wenn ein Freistellbild erzeugt wurde.
        motif_share: Anteil der deckenden Pixel (0.0 bis 1.0), Grundlage der Entscheidung.
        seconds: gemessene Dauer in Sekunden (Akzeptanzkriterium: höchstens 10 s).
    """

    png: bytes | None
    motif_found: bool
    motif_share: float
    seconds: float


# --------------------------------------------------------------------------- Einzelne Schritte


def clean_alpha(image: Image.Image) -> Image.Image:
    """Setzt schwache Transparenzwerte auf 0.

    Warum: Das Modell lässt am Rand oft Pixel mit sehr kleiner Deckkraft stehen (Schatten,
    Halbtöne). Die würden bei der Gravur als feiner Schleier mitbrennen. Alles unter
    ALPHA_CUTOFF wird deshalb ganz transparent.

    Args:
        image: Bild mit Alpha-Kanal (wird nicht verändert).

    Returns:
        Neues RGBA-Bild mit bereinigtem Alpha-Kanal.
    """
    pixels = np.array(image.convert("RGBA"))
    alpha = pixels[..., 3]
    alpha[alpha < ALPHA_CUTOFF] = 0
    return Image.fromarray(pixels, mode="RGBA")


def motif_share(image: Image.Image) -> float:
    """Anteil der deckenden Pixel (Alpha größer als OPAQUE_ALPHA) am ganzen Bild.

    Args:
        image: Bild mit Alpha-Kanal.

    Returns:
        Wert zwischen 0.0 (nichts deckt) und 1.0 (alles deckt).
    """
    alpha = np.asarray(image.convert("RGBA"))[..., 3]
    return float((alpha > OPAQUE_ALPHA).mean())


def is_motif_share_ok(share: float) -> bool:
    """True, wenn der Anteil zwischen MIN_MOTIF_SHARE und MAX_MOTIF_SHARE liegt (Grenzen inklusive).

    Zu wenig deckend: das Modell hat kaum etwas gefunden. Zu viel deckend: es hat nichts
    entfernt, also gibt es keinen Hintergrund, der weg müsste.
    """
    return MIN_MOTIF_SHARE <= share <= MAX_MOTIF_SHARE


# --------------------------------------------------------------------------- Gesamtablauf


def remove_background(content: bytes) -> BackgroundResult:
    """Erkennt das Hauptmotiv und entfernt den Hintergrund (automatisch, ohne Auswahl).

    Args:
        content: Bild-Bytes (Typ und Größe sind vorher schon geprüft).

    Returns:
        BackgroundResult. Bei kein eindeutigem Motiv ist ``png`` None und ``motif_found`` False.

    Raises:
        Alles, was das Modell wirft (z. B. ImportError, wenn rembg fehlt). Die Aufrufer
        (service.remove_background_for) fangen das und antworten mit 503.
    """
    return _cut_out(content, cache_key=None, points=[])


def remove_background_with_selection(
    content: bytes, cache_key: str, points: list[selection.SelectionPoint]
) -> BackgroundResult:
    """Freistellen wie remove_background, aber nur das, was der Kunde angeklickt hat (US05, Auswahl).

    Die Auswahl wird mit dem u2net-Ergebnis kombiniert (siehe selection.apply_selection).
    Anders als bei der Automatik zählt hier nur die untere Grenze: Ist nach der Auswahl
    weniger als MIN_SELECTION_SHARE übrig, gibt es kein Ergebnis (``motif_found`` False). Die
    obere Grenze gilt nicht, weil der Kunde bewusst gewählt hat und es sonst zu einem
    Ergebnis ohne Auswahl zurückfiele.

    Args:
        content: Bild-Bytes.
        cache_key: Schlüssel für das gemerkte SAM-Embedding (der Speicherpfad des Originals).
        points: Klicks des Kunden (höchstens selection.MAX_POINTS). Leere Liste: wie automatisch.

    Returns:
        BackgroundResult wie bei remove_background.

    Raises:
        Alles, was ein Modell wirft (ImportError, Laufzeitfehler). Die Aufrufer fangen das (503).
    """
    return _cut_out(content, cache_key=cache_key, points=points)


# Heißt bewusst nicht _remove: so heißt in diesem Modul die rembg-Funktion (siehe _get_session).
def _cut_out(content: bytes, cache_key: str | None, points: list[selection.SelectionPoint]) -> BackgroundResult:
    """Gemeinsamer Ablauf für Automatik (ohne Punkte) und Auswahl (mit Punkten).

    Das Bild wird genau einmal gedreht. Die Drehung gilt auch für SAM, damit Klicke
    und Maske zu derselben Ausrichtung gehören wie das u2net-Ergebnis.
    """
    started = time.perf_counter()
    # Gleiche Drehung wie bei der Qualitätsprüfung, dann als PNG an das Modell.
    rotated = quality.open_image(content)
    rotated.thumbnail((MAX_WORK_PX, MAX_WORK_PX), Image.LANCZOS)  # nur verkleinern, Seitenverhältnis bleibt
    buffer = io.BytesIO()
    rotated.save(buffer, format="PNG", compress_level=0)  # nur intern, Tempo vor Größe
    raw = _run_model(buffer.getvalue())

    if points:
        keep, remove = selection.selection_masks(cache_key, rotated, points, separate_keep=True)
        cleaned = clean_alpha(selection.apply_selection(raw, keep, remove))
        share = motif_share(cleaned)
        seconds = time.perf_counter() - started
        if share < MIN_SELECTION_SHARE:  # mit dieser Auswahl bleibt nichts übrig
            return BackgroundResult(png=None, motif_found=False, motif_share=share, seconds=seconds)
    else:
        cleaned = clean_alpha(raw)
        share = motif_share(cleaned)
        seconds = time.perf_counter() - started
        if not is_motif_share_ok(share):
            return BackgroundResult(png=None, motif_found=False, motif_share=share, seconds=seconds)

    output = io.BytesIO()
    cleaned.save(output, format="PNG", optimize=False)
    return BackgroundResult(png=output.getvalue(), motif_found=True, motif_share=share, seconds=seconds)
