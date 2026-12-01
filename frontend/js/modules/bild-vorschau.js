/**
 * LaserFlow – bild-vorschau.js (Vorschau des Freistellens, US05 Task 4, Auswahl per Klick)
 *
 * Zeigt das Kundenbild in bis zu vier Ansichten:
 *   - "Freigestellt": das PNG ohne Hintergrund, auf einem Schachbrett (zeigt die Transparenz)
 *   - "Original": das hochgeladene Bild
 *   - "Vergleich": das Original stark abgedunkelt, darüber das Freigestellte. So sieht man auf
 *     einen Blick, was nicht graviert wird.
 *   - "Auswählen" (nur mit Freistellbild): Der Kunde tippt auf das, was graviert werden soll
 *     (Modus "Behalten") oder weg soll (Modus "Entfernen"). Jeder Tipp schickt alle Punkte an
 *     den Server; die Antwort ist das neue Freistellbild.
 *
 * Nur Freigestellt und Original speichern eine Wahl (onVariantChange). Vergleich ist nur eine
 * Ansicht. Auswählen speichert über onSelectionChange, der Aufrufer liefert das neue Bild zurück.
 * Gibt es kein Freistellbild, zeigt die Vorschau nur das Original und die Umschalter fehlen.
 *
 * Der Baustein erzeugt seine Elemente selbst (nur Text über textContent, keine Eingaben aus HTML).
 * Die Gestaltung steht in css/bild-vorschau.css; die reinen Rechnungen (relativePoint, addPoint,
 * previewModes, activeVariant) sind ohne DOM testbar.
 *
 * Verwendung:
 *   renderPreview(document.getElementById("bild-vorschau"), image, {
 *     onVariantChange: async (variant) => { ...speichern...; return true; },   // false = zurückspringen
 *     onSelectionChange: async (points) => { ...speichern...; return neuesBild; }, // null = Auswahl verwerfen
 *   });
 * Ansicht und Punkte hält die Vorschau selbst. Nach einer Auswahl zeichnet sie sich mit dem
 * zurückgegebenen Bild neu, Ansicht und Punkte bleiben.
 */

/** Ansichten in der Reihenfolge der Umschalter. */
export const VIEW_BACKGROUND_REMOVED = "background_removed";
export const VIEW_ORIGINAL = "original";
export const VIEW_COMPARE = "compare";
export const VIEW_SELECT = "select";

/** Höchstzahl der Klicks. Muss zu MAX_POINTS in app/images/selection.py passen. */
export const MAX_POINTS = 20;

/** Beschriftung der Umschalter (Deutsch). */
const LABELS = {
  [VIEW_BACKGROUND_REMOVED]: "Freigestellt",
  [VIEW_ORIGINAL]: "Original",
  [VIEW_COMPARE]: "Vergleich",
  [VIEW_SELECT]: "Auswählen",
};

/** Hinweis unter dem Vergleich, damit klar ist, was die abgedunkelten Bereiche bedeuten. */
const LEGEND = "Abgedunkelt = wird nicht graviert.";
const HINT_SELECT =
  "Tippe auf alles, was graviert werden soll. Fehlt noch ein Teil einer Person (z. B. nur die Brille), tippe zusätzlich auf Oberkörper oder Haare.";
const MSG_CUTTING = "Unsere KI schneidet aus …";
const MSG_MAX_POINTS = `Mehr als ${MAX_POINTS} Punkte sind nicht möglich. Mit „Zurücksetzen“ fängst du neu an.`;

/**
 * Welche Ansichten es für ein Bild gibt.
 * Ohne Freistellbild (kein eindeutiges Motiv oder noch nicht geprüft) nur das Original.
 * @param {{background_removed_url?: string|null}} image Bild aus der API (ImageResponse)
 * @returns {string[]} z. B. ["background_removed", "original", "compare", "select"] oder ["original"]
 */
export function previewModes(image) {
  return image.background_removed_url
    ? [VIEW_BACKGROUND_REMOVED, VIEW_ORIGINAL, VIEW_COMPARE, VIEW_SELECT]
    : [VIEW_ORIGINAL];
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
 * Zeichnet die Vorschau in den Container neu und hält Ansicht und Auswahl.
 *
 * @param {HTMLElement} container leeres Element (z. B. #bild-vorschau); wird vollständig ersetzt
 * @param {{original_url: string, background_removed_url?: string|null, chosen_variant?: string|null}} image
 * @param {{
 *   onVariantChange?: (variant: string) => Promise<boolean>|boolean,
 *   onSelectionChange?: (points: Array<{x: number, y: number, keep: boolean}>) => Promise<object|null>|object|null
 * }} [options]
 *   onVariantChange wird nur für "background_removed" und "original" aufgerufen. Liefert es
 *   false, springt die Ansicht auf die vorige Wahl zurück.
 *   onSelectionChange bekommt alle Punkte. Es liefert das neue Bild aus der API (mit
 *   background_removed_url) oder null, dann gehen die Punkte zurück auf den vorigen Stand.
 */
export function renderPreview(container, image, { onVariantChange, onSelectionChange } = {}) {
  const state = {
    image,
    chosen: activeVariant(image), // gespeicherte Wahl
    view: activeVariant(image), // angezeigte Ansicht
    busy: false,
    removing: false, // Auswahl-Modus: false = Behalten, true = Entfernen
    points: [],
    notice: "", // Hinweis in der Auswahl (z. B. zu viele Punkte)
    version: 0, // steigt nach jeder neuen Freistellung, damit der Browser das neue Bild lädt
  };

  /** Adresse eines Bildes mit Versions-Zusatz nach einer Änderung (gleiche Adresse, neues Bild). */
  const src = (url) => versioned(url, state.version);

  /** Zeichnet alles aus dem Zustand neu. */
  function render() {
    const modes = previewModes(state.image);
    const children = [];

    if (modes.length > 1) {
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
    }

    const stage = el("div", "bild-vorschau-stage");
    stage.append(
      state.view === VIEW_SELECT
        ? buildSelectView()
        : buildView(state.view, state.image, src),
    );
    children.push(stage);

    if (state.view === VIEW_COMPARE) {
      children.push(el("p", "bild-vorschau-legend", LEGEND));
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

  /** Ein Klick auf das Originalbild in der Auswahl: Punkt setzen und an den Server schicken. */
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

    const next = addPoint(state.points, { ...point, keep: !state.removing });
    if (next === state.points) {
      state.notice = MSG_MAX_POINTS;
      render();
      return;
    }
    sendPoints(next);
  }

  /** Schickt alle Punkte an den Server und zeichnet das Ergebnis; scheitert es, gehen die Punkte zurück. */
  async function sendPoints(points) {
    const previous = state.points;
    state.points = points;
    state.notice = "";
    if (!onSelectionChange) {
      render();
      return;
    }
    state.busy = true;
    render();
    let updated = null;
    try {
      updated = await onSelectionChange(points);
    } catch {
      updated = null;
    }
    state.busy = false;
    if (updated) {
      state.image = updated;
      state.chosen = activeVariant(updated);
      state.version += 1;
    } else {
      state.points = previous;
    }
    render();
  }

  /** Baut die Auswahl-Ansicht: Original zum Anklicken, darüber das Freigestellte, dann die Punkte. */
  function buildSelectView() {
    const wrap = el("div", "bild-vorschau-select");
    wrap.classList.toggle("is-busy", state.busy);
    wrap.setAttribute("aria-busy", String(state.busy));

    const base = imageEl(state.image.original_url, "Originalbild zum Antippen", "is-select-base");
    base.draggable = false;
    const cutout = imageEl(src(state.image.background_removed_url), "Ergebnis der Auswahl", "is-select-overlay");
    cutout.setAttribute("aria-hidden", "true");
    wrap.append(base, cutout);

    for (const point of state.points) {
      const marker = el("span", point.keep ? "bild-vorschau-marker is-keep" : "bild-vorschau-marker is-remove");
      marker.style.left = `${point.x * 100}%`;
      marker.style.top = `${point.y * 100}%`;
      wrap.append(marker);
    }
    wrap.addEventListener("click", (event) => onSelectClick(event, base));
    return wrap;
  }

  /** Steuerleiste der Auswahl: Behalten/Entfernen, Zurücksetzen und der Hinweis. */
  function buildSelectControls() {
    const controls = el("div", "bild-vorschau-controls");

    const mode = el("div", "bild-vorschau-switch");
    mode.setAttribute("role", "group");
    mode.setAttribute("aria-label", "Modus der Auswahl");
    for (const [label, removing] of [["Behalten", false], ["Entfernen", true]]) {
      const button = el("button", "button button-ghost bild-vorschau-tab", label);
      button.type = "button";
      button.disabled = state.busy;
      button.setAttribute("aria-pressed", String(state.removing === removing));
      button.addEventListener("click", () => {
        state.removing = removing;
        render();
      });
      mode.append(button);
    }

    const reset = el("button", "button button-ghost bild-vorschau-tab", "Zurücksetzen");
    reset.type = "button";
    reset.disabled = state.busy || state.points.length === 0;
    reset.addEventListener("click", () => sendPoints([]));

    const hint = el("p", "bild-vorschau-hint", state.busy ? MSG_CUTTING : state.notice || HINT_SELECT);
    hint.setAttribute("role", "status");

    controls.append(mode, reset, hint);
    return controls;
  }

  render();
}

/**
 * Baut den Inhalt einer Ansicht (ein Bild, oder beim Vergleich zwei übereinander).
 * @returns {HTMLElement}
 */
function buildView(mode, image, src) {
  if (mode === VIEW_BACKGROUND_REMOVED) {
    const frame = el("div", "bild-vorschau-checker");
    frame.append(imageEl(src(image.background_removed_url), "Freigestelltes Bild ohne Hintergrund"));
    return frame;
  }
  if (mode === VIEW_COMPARE) {
    const layers = el("div", "bild-vorschau-compare");
    layers.append(
      imageEl(image.original_url, "Originalbild, nicht freigestellte Bereiche sind abgedunkelt", "is-dimmed"),
      imageEl(src(image.background_removed_url), "Freigestelltes Motiv", "is-overlay"),
    );
    return layers;
  }
  return imageEl(image.original_url, "Originalbild");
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
