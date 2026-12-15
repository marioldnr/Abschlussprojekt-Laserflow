"""Hintergrund entfernen (US05): Hauptmotiv erkennen und freistellen, lokal per KI.

Das Modul nutzt das vortrainierte Modell u2net über das Paket ``rembg``. Es läuft auf dem
eigenen Server, Bilder gehen an keinen externen Dienst (Akzeptanzkriterium 6 von US05).

Ablauf (siehe ``remove_background``):
    1. Bild laut EXIF drehen (wie in quality.open_image) und auf die Arbeitsgröße verkleinern
       (``work_px``, siehe ``work_px_for``), damit Original und Freistellung gleich ausgerichtet sind.
    2. KI-Modell berechnet eine Transparenzmaske (Alpha-Kanal). Die Maske wird pro Bild gemerkt,
       damit weitere Klicks bei der Auswahl nicht noch einmal u2net rechnen.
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
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
from PIL import Image

from app.images import quality, selection

# uvicorn zeigt im Terminal nur seine eigenen Logger an (Stufe INFO). Ein Kind-Logger von
# "uvicorn.error" erscheint dort ohne Änderung an app/main.py.
logger = logging.getLogger("uvicorn.error.laserflow")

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
# Arbeitsgröße (längste Seite) für Produkte mit kleinem Gravurbereich. Warum 1200: Die Gravur
# braucht z. B. 80 x 60 mm = 780 x 580 px, 1200 px lassen Reserve. Kleiner rechnet das Modell
# schneller, und das PNG wird kleiner (ca. 1,8 MB statt 5,6 MB bei 2000 px, Kodierung 0,7 s
# statt 1,6 s, gemessen). Das Original bleibt unverändert gespeichert.
DEFAULT_WORK_PX = 1200
# Obergrenze der Arbeitsgröße. Warum: Handyfotos haben oft 4000 px und mehr; größere
# Gravurbereiche bekommen bis zu diesem Wert mehr Pixel, damit nicht hochskaliert werden muss.
MAX_WORK_PX = 2000

# Wie viele Masken (u2net-Ergebnisse) im Arbeitsspeicher bleiben (je etwa 4 MB bei 1200 px)
MASK_CACHE_SIZE = 8

# --------------------------------------------------------------------------- Modell (lazy)

_session = None
_remove = None
# Verhindert, dass zwei gleichzeitige erste Anfragen das Modell doppelt laden (je ~176 MB).
_session_lock = threading.Lock()

# Masken aus u2net (Schlüssel "<Speicherpfad>@<work_px>", Wert RGBA-Bild), zuletzt genutzte zuletzt.
# Warum: Die Maske hängt nur vom Bild ab, nicht von den Klicks. Ein Klick braucht dann nur den
# SAM-Decoder (~0,1 s) statt u2net neu (etwa 1,6 s und mehr).
_mask_cache: "OrderedDict[str, Image.Image]" = OrderedDict()
_mask_cache_lock = threading.Lock()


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


def warm_up() -> None:
    """Lädt beide KI-Modelle (u2net und SAM) vorab in den Speicher.

    Warum: Das Laden dauert einige Sekunden. Läuft es beim Hochladen im Hintergrund (siehe
    service._start_warm_up), muss der erste Klick des Kunden nicht darauf warten. Fehler
    werden nur protokolliert: Ohne Vorwärmen funktioniert alles wie vorher, nur der erste
    Klick ist langsamer.
    """
    try:
        _get_session()
        selection._get_session()
    except Exception as error:  # noqa: BLE001 - Vorwärmen darf nie etwas kaputt machen
        logger.info("Vorwärmen der Bildmodelle übersprungen: %s", error)


def clear_caches() -> None:
    """Leert die Zwischenspeicher für Masken und Embeddings (für Tests)."""
    with _mask_cache_lock:
        _mask_cache.clear()
    with selection._cache_lock:
        selection._cache.clear()


def forget(cache_key: str) -> None:
    """Entfernt alle gemerkten Masken und Embeddings zu einem Bild (Datenschutz).

    Wird bei der Löschfrist aufgerufen: Nach dem Löschen eines Kundenbildes soll nichts davon
    mehr im Arbeitsspeicher liegen. Einträge zu allen Arbeitsgrößen werden entfernt.

    Args:
        cache_key: Speicherpfad des Originals (wie beim Freistellen als Schlüssel verwendet).
    """
    prefix = _key_prefix(cache_key)
    with _mask_cache_lock:
        for key in [key for key in _mask_cache if key.startswith(prefix)]:
            del _mask_cache[key]
    with selection._cache_lock:
        for key in [key for key in selection._cache if key.startswith(prefix)]:
            del selection._cache[key]


def _key_prefix(cache_key: str) -> str:
    """Präfix aller Cache-Schlüssel zu einem Bild (ein Eintrag je Arbeitsgröße)."""
    return f"{cache_key}@"


def _cache_key(cache_key: str, work_px: int) -> str:
    """Schlüssel für Masken und Embeddings: Bild plus Arbeitsgröße.

    Warum die Arbeitsgröße dazu gehört: Ein Embedding oder eine Maske passt nur zu genau der
    Größe, mit der sie berechnet wurde. Bei anderer Größe würde die Auswahl nicht mehr passen.
    """
    return f"{_key_prefix(cache_key)}{work_px}"


# --------------------------------------------------------------------------- Ergebnis


@dataclass
class BackgroundResult:
    """Ergebnis des Freistellens.

    Attributes:
        png: Freigestelltes Bild als PNG-Bytes, None wenn kein eindeutiges Motiv erkannt wurde.
        motif_found: True, wenn ein Freistellbild erzeugt wurde.
        motif_share: Anteil der deckenden Pixel (0.0 bis 1.0), Grundlage der Entscheidung.
        seconds: gemessene Dauer in Sekunden inklusive PNG-Kodierung (Akzeptanzkriterium: höchstens 10 s).
    """

    png: bytes | None
    motif_found: bool
    motif_share: float
    seconds: float


# --------------------------------------------------------------------------- Einzelne Schritte


def work_px_for(target: tuple[int, int] | None) -> int:
    """Arbeitsgröße (längste Seite in Pixeln) für einen Gravurbereich.

    Warum: Große Gravurbereiche brauchen mehr Pixel. Ist das Bild zu klein, würde die Gravur
    hochskaliert. Die Obergrenze MAX_WORK_PX begrenzt Rechenzeit und Dateigröße.

    Args:
        target: Zielgröße (Breite, Höhe) in Pixeln, z. B. aus quality.target_size, oder None.

    Returns:
        DEFAULT_WORK_PX bei None oder kleinem Ziel, sonst die größere Zielseite, höchstens MAX_WORK_PX.
    """
    if target is None:
        return DEFAULT_WORK_PX
    return min(MAX_WORK_PX, max(DEFAULT_WORK_PX, max(target)))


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


def remove_background(content: bytes, cache_key: str | None = None, work_px: int = DEFAULT_WORK_PX) -> BackgroundResult:
    """Erkennt das Hauptmotiv und entfernt den Hintergrund (automatisch, ohne Auswahl).

    Args:
        content: Bild-Bytes (Typ und Größe sind vorher schon geprüft).
        cache_key: Schlüssel, unter dem die Maske gemerkt wird (der Speicherpfad des Originals).
            None: nichts wird gemerkt.
        work_px: Arbeitsgröße (längste Seite), siehe work_px_for.

    Returns:
        BackgroundResult. Bei kein eindeutigem Motiv ist ``png`` None und ``motif_found`` False.

    Raises:
        Alles, was das Modell wirft (z. B. ImportError, wenn rembg fehlt). Die Aufrufer
        (service.remove_background_for) fangen das und antworten mit 503.
    """
    return _cut_out(content, cache_key=cache_key, points=[], work_px=work_px)


def remove_background_with_selection(
    content: bytes,
    cache_key: str,
    points: list[selection.SelectionPoint],
    work_px: int = DEFAULT_WORK_PX,
    strokes: list[selection.Stroke] | None = None,
) -> BackgroundResult:
    """Freistellen wie remove_background, aber nur das, was der Kunde ausgewählt hat (US05, Auswahl).

    Die Klicks werden mit dem u2net-Ergebnis kombiniert (siehe selection.apply_selection), die
    Pinselstriche danach angewendet (siehe selection.apply_strokes): Der Pinsel hat das letzte Wort.
    Anders als bei der Automatik zählt hier nur die untere Grenze: Ist nach der Auswahl
    weniger als MIN_SELECTION_SHARE übrig, gibt es kein Ergebnis (``motif_found`` False). Die
    obere Grenze gilt nicht, weil der Kunde bewusst gewählt hat und es sonst zu einem
    Ergebnis ohne Auswahl zurückfiele.

    Args:
        content: Bild-Bytes.
        cache_key: Schlüssel für die gemerkte Maske und das SAM-Embedding (der Speicherpfad des Originals).
        points: Klicks des Kunden (höchstens selection.MAX_POINTS). Leere Liste: keine Klicks.
        work_px: Arbeitsgröße (längste Seite), siehe work_px_for.
        strokes: Pinselstriche des Kunden (höchstens selection.MAX_STROKES). Nur Striche ohne
            Klicks: Basis ist das u2net-Ergebnis. Leere Liste oder None: keine Striche.

    Returns:
        BackgroundResult wie bei remove_background.

    Raises:
        Alles, was ein Modell wirft (ImportError, Laufzeitfehler). Die Aufrufer fangen das (503).
    """
    return _cut_out(content, cache_key=cache_key, points=points, work_px=work_px, strokes=strokes or [])


def _model_mask(cache_key: str | None, work_px: int, rotated: Image.Image, use_cache: bool) -> tuple[Image.Image, float, bool]:
    """Liefert die u2net-Maske: aus dem Speicher, wenn erlaubt und vorhanden, sonst neu berechnet.

    Args:
        cache_key: Bildschlüssel, None bedeutet: nicht merken.
        work_px: Arbeitsgröße, Teil des Schlüssels.
        rotated: Bild in Arbeitsgröße (gedreht und verkleinert).
        use_cache: True nur bei Klicks. Bei der Automatik wird immer neu gerechnet, das Ergebnis
            wird aber trotzdem gemerkt, damit der erste Klick danach es nutzen kann.

    Returns:
        Tupel (Maske als RGBA-Bild, Dauer des Modells in Sekunden, True wenn aus dem Speicher).
    """
    key = None if cache_key is None else _cache_key(cache_key, work_px)
    if use_cache and key is not None:
        with _mask_cache_lock:
            cached = _mask_cache.get(key)
            if cached is not None:
                _mask_cache.move_to_end(key)
                # Die Maske wird nie verändert: apply_selection und clean_alpha kopieren das Bild.
                return cached, 0.0, True

    buffer = io.BytesIO()
    rotated.save(buffer, format="PNG", compress_level=0)  # nur intern, Tempo vor Größe
    began = time.perf_counter()
    raw = _run_model(buffer.getvalue())
    model_seconds = time.perf_counter() - began

    if key is not None:
        with _mask_cache_lock:
            _mask_cache[key] = raw
            _mask_cache.move_to_end(key)
            while len(_mask_cache) > MASK_CACHE_SIZE:
                _mask_cache.popitem(last=False)  # die am längsten nicht genutzte Maske fliegt raus
    return raw, model_seconds, False


# Heißt bewusst nicht _remove: so heißt in diesem Modul die rembg-Funktion (siehe _get_session).
def _cut_out(
    content: bytes,
    cache_key: str | None,
    points: list[selection.SelectionPoint],
    work_px: int,
    strokes: list[selection.Stroke] | None = None,
) -> BackgroundResult:
    """Gemeinsamer Ablauf für Automatik (ohne Auswahl) und Auswahl (mit Klicks und/oder Pinsel).

    Das Bild wird genau einmal gedreht. Die Drehung gilt auch für SAM, damit Klicke
    und Maske zu derselben Ausrichtung gehören wie das u2net-Ergebnis.

    Reihenfolge bei einer Auswahl: u2net, dann SAM-Klicks, dann Pinselstriche. Die Striche
    stehen am Ende, damit der Kunde mit dem Pinsel auch das korrigieren kann, was SAM falsch
    getroffen hat. Gibt es Klicks oder Striche, gilt die Untergrenze MIN_SELECTION_SHARE.

    Am Ende steht genau eine Zeile im Log mit den Einzelzeiten (Stoppuhr). So sieht man im
    Terminal, wo die Zeit bleibt. Bei einer Maske aus dem Speicher steht "(gemerkt)" dahinter.
    """
    started = time.perf_counter()
    # Gleiche Drehung wie bei der Qualitätsprüfung, dann auf die Arbeitsgröße verkleinern.
    rotated = quality.open_image(content)
    rotated.thumbnail((work_px, work_px), Image.LANCZOS)  # nur verkleinern, Seitenverhältnis bleibt
    prepared = time.perf_counter() - started

    edited = bool(points or strokes)
    raw, model_seconds, from_cache = _model_mask(cache_key, work_px, rotated, use_cache=edited)

    selection_seconds = 0.0
    if edited:
        began = time.perf_counter()
        combined = raw
        if points:
            sel_key = None if cache_key is None else _cache_key(cache_key, work_px)
            keep, remove = selection.selection_masks(sel_key, rotated, points, separate_keep=True)
            combined = selection.apply_selection(combined, keep, remove)
        if strokes:
            combined = selection.apply_strokes(combined, rotated.convert("RGB"), strokes)
        cleaned = clean_alpha(combined)
        selection_seconds = time.perf_counter() - began
        share = motif_share(cleaned)
        found = share >= MIN_SELECTION_SHARE  # mit dieser Auswahl bleibt nichts übrig, wenn False
    else:
        cleaned = clean_alpha(raw)
        share = motif_share(cleaned)
        found = is_motif_share_ok(share)

    png = None
    png_seconds = 0.0
    if found:
        began = time.perf_counter()
        output = io.BytesIO()
        cleaned.save(output, format="PNG", optimize=False)
        png = output.getvalue()
        png_seconds = time.perf_counter() - began

    seconds = time.perf_counter() - started
    logger.info(
        "Freistellen %dx%d px: vorbereiten %.2f s, u2net %.2f s%s, Auswahl %.2f s, PNG %.2f s (%.1f MB), gesamt %.2f s",
        rotated.size[0],
        rotated.size[1],
        prepared,
        model_seconds,
        " (gemerkt)" if from_cache else "",
        selection_seconds,
        png_seconds,
        len(png or b"") / (1024 * 1024),
        seconds,
    )
    return BackgroundResult(png=png, motif_found=found, motif_share=share, seconds=seconds)
