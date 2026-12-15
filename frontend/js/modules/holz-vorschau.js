/**
 * LaserFlow – holz-vorschau.js (Vorschau "Auf Holz", US05 Erweiterung)
 *
 * Zeigt grob, wie das Motiv auf einer Holzplatte aussehen könnte. Alles läuft im Browser, auf
 * dem Canvas der Seite. Die echte Gravur-Aufbereitung für den Laser ist US06 und hat damit nichts
 * zu tun: Diese Vorschau ist nur eine Annäherung, kein Produktionsergebnis.
 *
 * Ablauf von renderWoodPreview:
 *   1. Holzbild (img/vorschau/holz.webp, 1600 x 1120, Foto unserer echten Platte) und Motiv laden.
 *   2. Holz als Hintergrund zeichnen.
 *   3. Das Motiv klein auf eine Zwischenfläche zeichnen und die Pixel mit burnPixels umrechnen
 *      (dunkle Stellen brennen dunkler ein).
 *   4. Die Zwischenfläche mit "multiply" über das Holz legen, damit die Maserung sichtbar bleibt.
 *
 * Die reinen Rechnungen (burnPixels, fitRect) sind ohne DOM testbar.
 */

/** Holzbild der Vorschau (1600 x 1120): Foto unserer echten Holzplatte, gerade geschnitten und Licht ausgeglichen. */
export const WOOD_URL = "img/vorschau/holz.webp";
/** Abstand des Motivs zum Plattenrand, als Anteil der Plattengröße auf jeder Seite. */
const MARGIN = 0.08;
/**
 * Farbe der Gravur: dunkles Braun wie verbranntes Holz. Fest im Code, weil es kein Teil des
 * Designsystems ist, sondern die Farbe des Holzes beim Brennen.
 */
const BURN_COLOR = [60, 35, 18];
const ARIA_LABEL = "Vorschau: so ungefähr sieht die Gravur auf Holz aus";
const MSG_FAILED = "Die Holz-Vorschau konnte nicht erstellt werden.";

/**
 * Rechnet die Pixel des Motivs für die Gravur um. Die Farbe ist immer BURN_COLOR; nur die
 * Deckkraft hängt von der Helligkeit ab.
 *
 * Warum: Der Laser brennt dunkle Stellen stärker ein, helle Stellen bleiben als Holz stehen.
 * Schwarz wird also voll deckend, Weiß bleibt unsichtbar. Transparente Pixel bleiben unsichtbar.
 *
 * @param {Uint8ClampedArray|number[]} data RGBA-Pixel des Motivs (4 Werte je Pixel), wird nicht verändert
 * @returns {Uint8ClampedArray} neues Array gleicher Länge mit der Gravur-Farbe und neuem Alpha-Wert
 */
export function burnPixels(data) {
  const out = new Uint8ClampedArray(data.length);
  for (let i = 0; i < data.length; i += 4) {
    const brightness = (0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]) / 255;
    out[i] = BURN_COLOR[0];
    out[i + 1] = BURN_COLOR[1];
    out[i + 2] = BURN_COLOR[2];
    out[i + 3] = Math.round(data[i + 3] * (1 - brightness));
  }
  return out;
}

/**
 * Rechteck, in das das Motiv mit Rand passt: zentriert, Seitenverhältnis bleibt.
 *
 * @param {number} srcW Breite des Motivs
 * @param {number} srcH Höhe des Motivs
 * @param {number} boxW Breite der Fläche (z. B. des Holzes)
 * @param {number} boxH Höhe der Fläche
 * @param {number} margin Rand auf jeder Seite als Anteil der Fläche (0,08 = 8 %)
 * @returns {{x: number, y: number, width: number, height: number}} Lage und Größe in der Fläche;
 *   bei ungültigen Maßen (0 oder kleiner) alle Werte 0.
 */
export function fitRect(srcW, srcH, boxW, boxH, margin) {
  if (!(srcW > 0 && srcH > 0 && boxW > 0 && boxH > 0)) {
    return { x: 0, y: 0, width: 0, height: 0 };
  }
  const availableW = boxW * (1 - 2 * margin);
  const availableH = boxH * (1 - 2 * margin);
  const scale = Math.min(availableW / srcW, availableH / srcH);
  const width = srcW * scale;
  const height = srcH * scale;
  return { x: (boxW - width) / 2, y: (boxH - height) / 2, width, height };
}

/**
 * Zeichnet die Holz-Vorschau in den Container (ersetzt dessen Inhalt durch ein Canvas).
 * Fehlt eines der Bilder, steht dort ein kurzer Hinweis statt des Canvas.
 *
 * @param {HTMLElement} container leeres Element, z. B. der Platz in der Ansicht "Auf Holz"
 * @param {string} imageUrl Adresse des Motivs (Freistellbild oder Original)
 * @param {string} [woodUrl=WOOD_URL] Adresse des Holzbildes
 * @returns {Promise<void>}
 */
export async function renderWoodPreview(container, imageUrl, woodUrl = WOOD_URL) {
  try {
    const [wood, motif] = await Promise.all([loadImage(woodUrl), loadImage(imageUrl)]);

    const canvas = document.createElement("canvas");
    canvas.width = wood.naturalWidth;
    canvas.height = wood.naturalHeight;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", ARIA_LABEL);
    const ctx = canvas.getContext("2d");
    ctx.drawImage(wood, 0, 0, canvas.width, canvas.height);

    const place = fitRect(motif.naturalWidth, motif.naturalHeight, canvas.width, canvas.height, MARGIN);
    // Das Motiv nur in der Größe rechnen, in der es später erscheint: spart Speicher bei Handyfotos.
    const layer = document.createElement("canvas");
    layer.width = Math.max(1, Math.round(place.width));
    layer.height = Math.max(1, Math.round(place.height));
    const layerCtx = layer.getContext("2d");
    layerCtx.drawImage(motif, 0, 0, layer.width, layer.height);
    const pixels = layerCtx.getImageData(0, 0, layer.width, layer.height);
    pixels.data.set(burnPixels(pixels.data));
    layerCtx.putImageData(pixels, 0, 0);

    ctx.globalCompositeOperation = "multiply";
    ctx.drawImage(layer, place.x, place.y, place.width, place.height);
    ctx.globalCompositeOperation = "source-over";

    container.replaceChildren(canvas);
  } catch {
    const note = document.createElement("p");
    note.className = "bild-vorschau-note";
    note.textContent = MSG_FAILED;
    container.replaceChildren(note);
  }
}

/**
 * Lädt ein Bild. Schlägt es fehl, wird der Fehler weitergegeben (renderWoodPreview zeigt dann den Hinweis).
 * @param {string} url
 * @returns {Promise<HTMLImageElement>}
 */
function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Bild nicht geladen: ${url}`));
    img.src = url;
  });
}
