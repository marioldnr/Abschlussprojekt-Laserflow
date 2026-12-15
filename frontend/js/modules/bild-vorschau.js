/**
 * LaserFlow – bild-vorschau.js (Vorschau des Freistellens, US05 Task 4, Auswahl per Klick und Pinsel)
 *
 * Zeigt das Kundenbild in bis zu vier Ansichten:
 *   - "Freigestellt": das PNG ohne Hintergrund, auf einem Schachbrett (zeigt die Transparenz)
 *   - "Original": das hochgeladene Bild
 *   - "Auf Holz": grobe Vorschau, wie das Motiv auf Holz aussehen könnte (holz-vorschau.js).
 *     Sie zeigt die gewählte Variante (Freigestellt oder Original).
 *   - "Auswählen" (nur mit Freistellbild): Der Kunde markiert, was graviert werden soll (Modus
 *     "Behalten") oder weg soll (Modus "Entfernen"). Zwei Werkzeuge:
 *       · "Antippen": jeder Tipp setzt einen Punkt (SAM sucht das Objekt darunter).
 *       · "Pinsel": Mit dem Finger oder der Maus malt der Kunde über die Stellen. Drei Größen (S, M, L).
 *     Jede Änderung schickt die ganze Auswahl (Punkte und Striche) an den Server; die Antwort ist das
 *     neue Freistellbild. "Rückgängig" nimmt die letzte Aktion zurück, "Zurücksetzen" alles.
 *
 * Nur Freigestellt und Original speichern eine Wahl (onVariantChange). Auf Holz ist nur eine Ansicht.
 * Auswählen speichert über onSelectionChange, der Aufrufer liefert das neue Bild zurück.
 * Gibt es kein Freistellbild, zeigt die Vorschau nur Original und Auf Holz, die Auswahl fehlt.
 *
 * Der Baustein erzeugt seine Elemente selbst (nur Text über textContent, keine Eingaben aus HTML).
 * Die Gestaltung steht in css/bild-vorschau.css; die reinen Rechnungen (relativePoint, addPoint,
 * addStroke, thinStroke, undoLast, previewModes, activeVariant) sind ohne DOM testbar.
 *
 * Verwendung:
 *   renderPreview(document.getElementById("bild-vorschau"), image, {
 *     onVariantChange: async (variant) => { ...speichern...; return true; },   // false = zurückspringen
 *     onSelectionChange: async ({points, strokes}) => { ...speichern...; return neuesBild; }, // null = Auswahl verwerfen
 *   });
 * Ansicht und Auswahl hält die Vorschau selbst. Nach einer Auswahl zeichnet sie sich mit dem
 * zurückgegebenen Bild neu, Ansicht und Auswahl bleiben.
 */

import { renderWoodPreview } from "./holz-vorschau.js";

/** Ansichten in der Reihenfolge der Umschalter. */
export const VIEW_BACKGROUND_REMOVED = "background_removed";
export const VIEW_ORIGINAL = "original";
export const VIEW_WOOD = "wood";
export const VIEW_SELECT = "select";

/** Werkzeuge der Auswahl. */
export const TOOL_TAP = "tap";
export const TOOL_BRUSH = "brush";

/** Höchstzahl der Klicks. Muss zu MAX_POINTS in app/images/selection.py passen. */
export const MAX_POINTS = 20;
/** Höchstzahl der Pinselstriche. Muss zu MAX_STROKES in app/images/selection.py passen. */
export const MAX_STROKES = 30;
/** Höchstzahl der Punkte je Strich. Muss zu MAX_STROKE_POINTS in app/images/selection.py passen. */
export const MAX_STROKE_POINTS = 500;

/**
 * Pinseldicke je Größe, relativ zur Bildbreite. Muss zu den Grenzen in app/images/schemas.py passen
 * (größer als 0, höchstens 0,2).
 */
export const BRUSH_SIZES = { S: 0.02, M: 0.05, L: 0.1 };

/** Beschriftung der Umschalter (Deutsch). */
const LABELS = {
  [VIEW_BACKGROUND_REMOVED]: "Freigestellt",
  [VIEW_ORIGINAL]: "Original",
  [VIEW_WOOD]: "Auf Holz",
  [VIEW_SELECT]: "Auswählen",
};

/** Hinweis unter der Holz-Vorschau: Sie ist eine Annäherung. */
const NOTE_WOOD = "Vorschau: Dunkle Stellen werden eingebrannt. Die echte Gravur kann etwas abweichen.";
const HINT_SELECT =
  "Tippe auf alles, was graviert werden soll. Fehlt noch ein Teil einer Person (z. B. nur die Brille), tippe zusätzlich auf Oberkörper oder Haare.";
const HINT_BRUSH = "Male über alles, was graviert werden soll (Behalten) oder weg soll (Entfernen).";
const MSG_CUTTING = "Unsere KI schneidet aus …";
const MSG_MAX_POINTS = `Mehr als ${MAX_POINTS} Punkte sind nicht möglich. Mit „Zurücksetzen“ fängst du neu an.`;
const MSG_MAX_STROKES = `Mehr als ${MAX_STROKES} Striche sind nicht möglich. Mit „Rückgängig“ oder „Zurücksetzen“ machst du Platz.`;

/**
 * Farben der Auswahl auf dem Overlay (halbtransparent, damit man das Bild darunter noch sieht).
 * Grün = behalten, Rot = entfernen. Fest im Code, weil es Markierungsfarben und keine Designfarben sind.
 */
const COLOR_KEEP = "rgba(34, 197, 94, 0.45)";
const COLOR_REMOVE = "rgba(239, 68, 68, 0.45)";

/**
 * Welche Ansichten es für ein Bild gibt.
 * Ohne Freistellbild (kein eindeutiges Motiv oder noch nicht geprüft) nur Original und Auf Holz.
 * @param {{background_removed_url?: string|null}} image Bild aus der API (ImageResponse)
 * @returns {string[]} z. B. ["background_removed", "original", "wood", "select"] oder ["original", "wood"]
 */
export function previewModes(image) {
  return image.background_removed_url
    ? [VIEW_BACKGROUND_REMOVED, VIEW_ORIGINAL, VIEW_WOOD, VIEW_SELECT]
    : [VIEW_ORIGINAL, VIEW_WOOD];
}

/**
 * Welche Variante gerade gewählt ist: die gespeicherte, aber nur, wenn es ein Freistellbild gibt.
 * @param {{chosen_variant?: string|null, background_removed_url?: string|null}} image
 * @returns {"background_removed"|"original"}
 */
export function activeVariant(image) {
  return image.chosen_variant === VIEW_BACKGROUND_REMOVED && image.background_removed_url
    ? VIEW_BACKGROUND_REMOVED
    : VIEW_ORIGINAL;
}

/**
 * Rechnet einen Klick in relative Bildkoordinaten (0 bis 1) um.
 *
 * Warum: Das Bild wird mit object-fit: contain eingepasst. Dann liegt es in der Mitte der Box,
 * mit Rändern links und rechts oder oben und unten. Die Ränder gehören nicht zum Bild, ein
 * Klick dort ist ungültig. Die Umrechnung nimmt das Seitenverhältnis des Bildes und nicht das
 * der Box, damit sie auch dann stimmt, wenn die Box größer ist als das Bild.
 *
 * @param {number} clickX Klick waagerecht, in Pixeln relativ zur linken Kante der Box
 * @param {number} clickY Klick senkrecht, in Pixeln relativ zur oberen Kante der Box
 * @param {number} boxWidth Breite der Box in Pixeln
 * @param {number} boxHeight Höhe der Box in Pixeln
 * @param {number} imageWidth natürliche Breite des Bildes (naturalWidth)
 * @param {number} imageHeight natürliche Höhe des Bildes (naturalHeight)
 * @returns {{x: number, y: number}|null} Lage 0..1 (Grenzen inklusive), null außerhalb des Bildes
 */
export function relativePoint(clickX, clickY, boxWidth, boxHeight, imageWidth, imageHeight) {
  if (!(boxWidth > 0 && boxHeight > 0 && imageWidth > 0 && imageHeight > 0)) return null;
  const scale = Math.min(boxWidth / imageWidth, boxHeight / imageHeight);
  const shownWidth = imageWidth * scale;
  const shownHeight = imageHeight * scale;
  const left = (boxWidth - shownWidth) / 2;
  const top = (boxHeight - shownHeight) / 2;
  const x = (clickX - left) / shownWidth;
  const y = (clickY - top) / shownHeight;
  if (x < 0 || x > 1 || y < 0 || y > 1) return null;
  return { x, y };
}

/**
 * Hängt einen Klick an die Auswahl an.
 * @param {Array<{x: number, y: number, keep: boolean}>} points bisherige Punkte (wird nicht verändert)
 * @param {{x: number, y: number, keep: boolean}} point neuer Klick
 * @param {number} [max=MAX_POINTS] Höchstzahl
 * @returns {Array} neue Liste mit dem Punkt. Ist die Liste schon voll, kommt dieselbe Liste
 *   zurück (gleiche Referenz), damit der Aufrufer das erkennt.
 */
export function addPoint(points, point, max = MAX_POINTS) {
  if (points.length >= max) return points;
  return [...points, point];
}

/**
 * Hängt einen Pinselstrich an die Auswahl an (wie addPoint).
 * @param {Array<{points: number[][], size: number, keep: boolean}>} strokes bisherige Striche (wird nicht verändert)
 * @param {{points: number[][], size: number, keep: boolean}} stroke neuer Strich
 * @param {number} [maxStrokes=MAX_STROKES] Höchstzahl
 * @returns {Array} neue Liste mit dem Strich. Ist die Liste schon voll, kommt dieselbe Liste zurück.
 */
export function addStroke(strokes, stroke, maxStrokes = MAX_STROKES) {
  if (strokes.length >= maxStrokes) return strokes;
  return [...strokes, stroke];
}

/**
 * Dünnt die Punkte eines Pinselstrichs aus, damit die Anfrage klein bleibt.
 *
 * Warum: Beim Malen kommen sehr viele Punkte in kurzen Abständen. Der Server nimmt höchstens
 * MAX_STROKE_POINTS je Strich, und jeder Punkt kostet Übertragung. Punkte, die dicht am zuletzt
 * behaltenen liegen, bringen für den Strich nichts.
 *
 * @param {number[][]} points Punkte als [x, y] (0 bis 1), in Malreihenfolge
 * @param {number} [minDistance=0.004] Mindestabstand zum zuletzt behaltenen Punkt (relativ zur Bildbreite)
 * @param {number} [maxPoints=MAX_STROKE_POINTS] Höchstzahl (mindestens 2). Ist der Strich länger,
 *   werden gleichmäßig Punkte ausgewählt; der erste und der letzte bleiben immer.
 * @returns {number[][]} neue Liste; der letzte Punkt des Strichs ist immer dabei.
 */
export function thinStroke(points, minDistance = 0.004, maxPoints = MAX_STROKE_POINTS) {
  if (points.length === 0) return [];
  const kept = [points[0]];
  for (let i = 1; i < points.length - 1; i++) {
    const last = kept[kept.length - 1];
    if (Math.hypot(points[i][0] - last[0], points[i][1] - last[1]) >= minDistance) kept.push(points[i]);
  }
  if (points.length > 1) kept.push(points[points.length - 1]);

  if (kept.length > maxPoints) {
    const count = Math.max(2, maxPoints);
    const lastIndex = kept.length - 1;
    const chosen = Array.from({ length: count }, (_, k) => kept[Math.round((k * lastIndex) / (count - 1))]);
    return chosen.map(([x, y]) => [x, y]);
  }
  return kept.map(([x, y]) => [x, y]);
}

/**
 * Nimmt die letzte Aktion zurück. Der Verlauf enthält alle Klicks und Striche in der Reihenfolge,
 * in der sie gemacht wurden: {type: "point", point} oder {type: "stroke", stroke}.
 *
 * Warum aus dem Verlauf: Punkte und Striche ergeben sich aus dem Verlauf, ohne die letzte Aktion.
 * So kann nichts auseinanderlaufen.
 *
 * @param {Array<{type: "point", point: object}|{type: "stroke", stroke: object}>} history Verlauf (wird nicht verändert)
 * @returns {{points: object[], strokes: object[]}} Auswahl ohne die letzte Aktion (leer, wenn der Verlauf leer ist)
 */
export function undoLast(history) {
  const rest = history.slice(0, -1);
  return {
    points: rest.filter((action) => action.type === "point").map((action) => action.point),
    strokes: rest.filter((action) => action.type === "stroke").map((action) => action.stroke),
  };
}

/**
 * Zeichnet die Vorschau in den Container neu und hält Ansicht und Auswahl.
 *
 * @param {HTMLElement} container leeres Element (z. B. #bild-vorschau); wird vollständig ersetzt
 * @param {{original_url: string, background_removed_url?: string|null, chosen_variant?: string|null}} image
 * @param {{
 *   onVariantChange?: (variant: string) => Promise<boolean>|boolean,
 *   onSelectionChange?: (selection: {points: object[], strokes: object[]}) => Promise<object|null>|object|null
 * }} [options]
 *   onVariantChange wird nur für "background_removed" und "original" aufgerufen. Liefert es
 *   false, springt die Ansicht auf die vorige Wahl zurück.
 *   onSelectionChange bekommt alle Klicks ({x, y, keep}) und alle Striche ({points: [[x, y], ...], size, keep}).
 *   Es liefert das neue Bild aus der API (mit background_removed_url) oder null, dann gehen
 *   Klicks und Striche zurück auf den vorigen Stand.
 */
export function renderPreview(container, image, { onVariantChange, onSelectionChange } = {}) {
  const state = {
    image,
    chosen: activeVariant(image), // gespeicherte Wahl
    view: activeVariant(image), // angezeigte Ansicht
    busy: false,
    tool: TOOL_TAP, // Auswahl-Modus: "tap" oder "brush"
    brushSize: "M", // Schlüssel aus BRUSH_SIZES
    removing: false, // Auswahl-Modus: false = Behalten, true = Entfernen
    points: [], // Klicks
    strokes: [], // Pinselstriche
    history: [], // alle Klicks und Striche in Reihenfolge, für "Rückgängig"
    notice: "", // Hinweis in der Auswahl (z. B. zu viele Punkte)
    version: 0, // steigt nach jeder neuen Freistellung, damit der Browser das neue Bild lädt
    observer: null, // beobachtet die Größe des Bildes, damit das Overlay mitwächst
  };

  /** Adresse eines Bildes mit Versions-Zusatz nach einer Änderung (gleiche Adresse, neues Bild). */
  const src = (url) => versioned(url, state.version);

  /** Zeichnet alles aus dem Zustand neu. */
  function render() {
    state.observer?.disconnect();
    state.observer = null;

    const modes = previewModes(state.image);
    const children = [];

    const switcher = el("div", "bild-vorschau-switch");
    switcher.setAttribute("role", "group");
    switcher.setAttribute("aria-label", "Bildansicht wählen");
    for (const mode of modes) {
      const button = el("button", "button button-ghost bild-vorschau-tab", LABELS[mode]);
      button.type = "button";
      button.disabled = state.busy;
      button.setAttribute("aria-pressed", String(mode === state.view));
      button.addEventListener("click", () => choose(mode));
      switcher.append(button);
    }
    children.push(switcher);

    const stage = el("div", "bild-vorschau-stage");
    if (state.view === VIEW_SELECT) {
      stage.append(buildSelectView());
    } else if (state.view === VIEW_WOOD) {
      stage.append(buildWoodView());
    } else {
      stage.append(buildView(state.view, state.image, src));
    }
    children.push(stage);

    if (state.view === VIEW_WOOD) {
      children.push(el("p", "bild-vorschau-note", NOTE_WOOD));
    }
    if (state.view === VIEW_SELECT) {
      children.push(buildSelectControls());
    }
    container.replaceChildren(...children);
  }

  /** Umschalter geklickt: Ansicht zeigen, bei einer neuen Wahl Freigestellt/Original speichern lassen. */
  async function choose(mode) {
    if (state.busy) return;
    const saves = mode === VIEW_BACKGROUND_REMOVED || mode === VIEW_ORIGINAL;
    if (!saves || mode === state.chosen) {
      state.view = mode;
      render();
      return;
    }

    const previous = state.chosen;
    state.view = mode;
    if (!onVariantChange) {
      state.chosen = mode;
      render();
      return;
    }
    state.busy = true;
    render();
    let saved = false;
    try {
      saved = (await onVariantChange(mode)) !== false;
    } catch {
      saved = false;
    }
    state.busy = false;
    if (saved) {
      state.chosen = mode;
    } else {
      state.view = previous;
    }
    render();
  }

  /**
   * Speichert eine neue Auswahl (Klicks, Striche, Verlauf) und schickt sie an den Server.
   * Scheitert es, kommt der vorige Stand zurück (Klicks, Striche und Verlauf).
   * @param {{points: object[], strokes: object[], history: object[]}} next neuer Stand
   */
  async function commit(next) {
    const previous = { points: state.points, strokes: state.strokes, history: state.history };
    state.points = next.points;
    state.strokes = next.strokes;
    state.history = next.history;
    state.notice = "";
    if (!onSelectionChange) {
      render();
      return;
    }
    state.busy = true;
    render();
    let updated = null;
    try {
      updated = await onSelectionChange({ points: state.points, strokes: state.strokes });
    } catch {
      updated = null;
    }
    state.busy = false;
    if (updated) {
      state.image = updated;
      state.chosen = activeVariant(updated);
      state.version += 1;
    } else {
      Object.assign(state, previous);
    }
    render();
  }

  /** Ein Klick auf das Originalbild im Antippen-Werkzeug: Punkt setzen und speichern. */
  function onSelectClick(event, base) {
    if (state.busy) return;
    const rect = base.getBoundingClientRect();
    const point = relativePoint(
      event.clientX - rect.left,
      event.clientY - rect.top,
      rect.width,
      rect.height,
      base.naturalWidth,
      base.naturalHeight,
    );
    if (!point) return; // außerhalb des Bildes, z. B. im Rand bei object-fit

    const entry = { ...point, keep: !state.removing };
    const next = addPoint(state.points, entry);
    if (next === state.points) {
      state.notice = MSG_MAX_POINTS;
      render();
      return;
    }
    commit({ points: next, strokes: state.strokes, history: [...state.history, { type: "point", point: entry }] });
  }

  /** Ein fertig gemalter Strich: ausdünnen, anhängen und speichern. */
  function finishStroke(points) {
    const stroke = {
      points: thinStroke(points),
      size: BRUSH_SIZES[state.brushSize],
      keep: !state.removing,
    };
    const next = addStroke(state.strokes, stroke);
    if (next === state.strokes) {
      state.notice = MSG_MAX_STROKES;
      render();
      return;
    }
    commit({ points: state.points, strokes: next, history: [...state.history, { type: "stroke", stroke }] });
  }

  /** "Rückgängig": letzte Aktion zurücknehmen und die Auswahl neu schicken. */
  function undo() {
    if (state.busy || state.history.length === 0) return;
    commit({ ...undoLast(state.history), history: state.history.slice(0, -1) });
  }

  /** "Zurücksetzen": alle Klicks und Striche löschen, dann wieder die automatische Freistellung. */
  function reset() {
    commit({ points: [], strokes: [], history: [] });
  }

  /** Baut die Auswahl-Ansicht: Original zum Antippen oder Bemalen, darüber das Freigestellte, dann Markierungen. */
  function buildSelectView() {
    const wrap = el("div", "bild-vorschau-select");
    wrap.classList.toggle("is-busy", state.busy);
    wrap.classList.toggle("is-brush", state.tool === TOOL_BRUSH);
    wrap.setAttribute("aria-busy", String(state.busy));

    const base = imageEl(state.image.original_url, "Originalbild zum Antippen", "is-select-base");
    base.draggable = false;
    const cutout = imageEl(src(state.image.background_removed_url), "Ergebnis der Auswahl", "is-select-overlay");
    cutout.setAttribute("aria-hidden", "true");
    const canvas = el("canvas", "bild-vorschau-canvas");
    canvas.setAttribute("aria-hidden", "true");
    wrap.append(base, cutout, canvas);

    for (const point of state.points) {
      const marker = el("span", point.keep ? "bild-vorschau-marker is-keep" : "bild-vorschau-marker is-remove");
      marker.style.left = `${point.x * 100}%`;
      marker.style.top = `${point.y * 100}%`;
      wrap.append(marker);
    }

    // Der Strich, der gerade gemalt wird (nur im Pinsel-Werkzeug)
    let painting = null; // {pointerId, points}
    const redraw = () =>
      paintStrokes(
        canvas,
        state.strokes,
        painting && { points: painting.points, size: BRUSH_SIZES[state.brushSize], keep: !state.removing },
      );
    if (base.complete) redraw();
    else base.addEventListener("load", redraw);
    // Die Größe des Bildes ändert sich mit dem Fenster; das Overlay muss mitgehen.
    if (typeof ResizeObserver !== "undefined") {
      state.observer = new ResizeObserver(redraw);
      state.observer.observe(wrap);
    }

    if (state.tool === TOOL_BRUSH) {
      wrap.addEventListener("pointerdown", (event) => {
        if (state.busy || painting || event.button !== 0) return;
        const point = edgePoint(event, base);
        if (!point) return;
        painting = { pointerId: event.pointerId, points: [point] };
        wrap.setPointerCapture(event.pointerId);
        redraw();
      });
      wrap.addEventListener("pointermove", (event) => {
        if (!painting || event.pointerId !== painting.pointerId) return;
        const point = edgePoint(event, base);
        if (!point) return;
        painting.points.push(point);
        redraw();
      });
      const finish = (event) => {
        if (!painting || event.pointerId !== painting.pointerId) return;
        const finished = painting.points;
        painting = null;
        finishStroke(finished);
      };
      wrap.addEventListener("pointerup", finish);
      wrap.addEventListener("pointercancel", finish);
    } else {
      wrap.addEventListener("click", (event) => onSelectClick(event, base));
    }
    return wrap;
  }

  /** Holz-Ansicht: die gewählte Variante auf der Holzplatte (holz-vorschau.js). */
  function buildWoodView() {
    const holder = el("div", "bild-vorschau-wood");
    const cutout = state.chosen === VIEW_BACKGROUND_REMOVED && state.image.background_removed_url;
    const url = cutout ? src(state.image.background_removed_url) : state.image.original_url;
    // renderWoodPreview meldet Fehler selbst im Container und wirft nicht
    renderWoodPreview(holder, url);
    return holder;
  }

  /** Steuerleiste der Auswahl: Werkzeug, Größe, Modus, Rückgängig, Zurücksetzen und der Hinweis. */
  function buildSelectControls() {
    const controls = el("div", "bild-vorschau-controls");

    controls.append(
      choiceGroup(
        "Werkzeug",
        [
          ["Antippen", TOOL_TAP],
          ["Pinsel", TOOL_BRUSH],
        ],
        state.tool,
        (value) => {
          state.tool = value;
          render();
        },
        state.busy,
      ),
    );
    if (state.tool === TOOL_BRUSH) {
      controls.append(
        choiceGroup(
          "Pinselgröße",
          Object.keys(BRUSH_SIZES).map((size) => [size, size]),
          state.brushSize,
          (value) => {
            state.brushSize = value;
            render();
          },
          state.busy,
        ),
      );
    }
    controls.append(
      choiceGroup(
        "Modus der Auswahl",
        [
          ["Behalten", false],
          ["Entfernen", true],
        ],
        state.removing,
        (value) => {
          state.removing = value;
          render();
        },
        state.busy,
      ),
    );

    const undoButton = el("button", "button button-ghost bild-vorschau-tab", "Rückgängig");
    undoButton.type = "button";
    undoButton.disabled = state.busy || state.history.length === 0;
    undoButton.addEventListener("click", undo);

    const resetButton = el("button", "button button-ghost bild-vorschau-tab", "Zurücksetzen");
    resetButton.type = "button";
    resetButton.disabled = state.busy || (state.points.length === 0 && state.strokes.length === 0);
    resetButton.addEventListener("click", reset);

    const hint = el(
      "p",
      "bild-vorschau-hint",
      state.busy ? MSG_CUTTING : state.notice || (state.tool === TOOL_BRUSH ? HINT_BRUSH : HINT_SELECT),
    );
    hint.setAttribute("role", "status");

    controls.append(undoButton, resetButton, hint);
    return controls;
  }

  render();
}

/**
 * Baut den Inhalt einer Ansicht mit einem Bild (Freigestellt oder Original).
 * @returns {HTMLElement}
 */
function buildView(mode, image, src) {
  if (mode === VIEW_BACKGROUND_REMOVED) {
    const frame = el("div", "bild-vorschau-checker");
    frame.append(imageEl(src(image.background_removed_url), "Freigestelltes Bild ohne Hintergrund"));
    return frame;
  }
  return imageEl(image.original_url, "Originalbild");
}

/**
 * Zeichnet alle Pinselstriche auf das Overlay. Koordinaten 0 bis 1 werden in Pixel des Overlays umgerechnet.
 * Das Overlay hat die Größe des Bildes (CSS), die Pixelgröße wird bei jedem Zeichnen neu gesetzt.
 *
 * @param {HTMLCanvasElement} canvas Overlay über dem Bild
 * @param {Array<{points: number[][], size: number, keep: boolean}>} strokes gespeicherte Striche
 * @param {{points: number[][], size: number, keep: boolean}|null} current Strich, der gerade gemalt wird
 */
function paintStrokes(canvas, strokes, current) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = width; // setzt das Overlay auch leer
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const all = current ? [...strokes, current] : strokes;
  for (const stroke of all) {
    const color = stroke.keep ? COLOR_KEEP : COLOR_REMOVE;
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = Math.max(1, stroke.size * width);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    const pixels = stroke.points.map(([x, y]) => [x * width, y * height]);
    ctx.beginPath();
    if (pixels.length === 1) {
      ctx.arc(pixels[0][0], pixels[0][1], ctx.lineWidth / 2, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.moveTo(pixels[0][0], pixels[0][1]);
      for (const [x, y] of pixels.slice(1)) ctx.lineTo(x, y);
      ctx.stroke();
    }
  }
}

/**
 * Lage eines Zeigers auf dem Bild, auf den Rand begrenzt: Ein Strich darf über den Bildrand laufen,
 * der Server nimmt aber nur Werte von 0 bis 1. Das Bild füllt seine Box ganz aus (die Box ist
 * nur so groß wie das Bild), darum reicht hier der Anteil an der Breite und Höhe.
 * @returns {number[]|null} [x, y] oder null, wenn das Bild noch keine Größe hat
 */
function edgePoint(event, base) {
  const rect = base.getBoundingClientRect();
  if (!(rect.width > 0 && rect.height > 0)) return null;
  const x = clamp01((event.clientX - rect.left) / rect.width);
  const y = clamp01((event.clientY - rect.top) / rect.height);
  return [x, y];
}

/** Begrenzt eine Zahl auf den Bereich 0 bis 1. */
function clamp01(value) {
  return Math.min(1, Math.max(0, value));
}

/**
 * Gruppe von Umschaltern (ein Knopf je Wahl), die aktive Wahl ist gedrückt.
 * @param {string} label Name der Gruppe für Hilfstechnik
 * @param {Array<[string, *]>} options Paare [Beschriftung, Wert]
 * @param {*} current aktuell gewählter Wert
 * @param {(value: *) => void} onPick wird mit dem gewählten Wert aufgerufen
 * @param {boolean} disabled true, solange gespeichert wird
 * @returns {HTMLElement}
 */
function choiceGroup(label, options, current, onPick, disabled) {
  const group = el("div", "bild-vorschau-switch");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", label);
  for (const [text, value] of options) {
    const button = el("button", "button button-ghost bild-vorschau-tab", text);
    button.type = "button";
    button.disabled = disabled;
    button.setAttribute("aria-pressed", String(value === current));
    button.addEventListener("click", () => onPick(value));
    group.append(button);
  }
  return group;
}

/** Hängt an eine Bildadresse einen Versions-Zusatz, sobald es ein neues Bild gibt. */
function versioned(url, version) {
  if (!url || !version) return url;
  return `${url}${url.includes("?") ? "&" : "?"}v=${version}`;
}

/** Bild-Element mit Alt-Text und optionaler CSS-Klasse. */
function imageEl(src, alt, className) {
  const img = document.createElement("img");
  img.src = src;
  img.alt = alt;
  if (className) img.className = className;
  return img;
}

/** Kleiner Helfer: Element mit Klasse und Text erzeugen. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
