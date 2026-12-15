/**
 * LaserFlow – product-form.js (Formular "Produkt anlegen / bearbeiten", US14)
 *
 * Reine Funktionen ohne DOM (getestet in tests/product-form.test.js) plus das Senden des
 * Formulars. Dateien gehen als JSON mit Base64-Inhalt mit ({ name, data }), damit das
 * Backend kein zusätzliches Paket für Formulare (python-multipart) braucht. Die Prüfregeln sind dieselben wie im Backend
 * (app/catalog/admin_service.py); das Backend prüft trotzdem selbst.
 */
import { API_BASE, ApiError, UNREACHABLE_MESSAGE, extractErrorMessage } from "./api-client.js";

export const PRODUCT_TYPES = Object.freeze([
  { value: "customer_image", label: "Mit Kundenbild" },
  { value: "finished", label: "Fertiges Produkt" },
]);

export const LIMITS = Object.freeze({
  nameMax: 150, descriptionMax: 5000, settingsMax: 2000, sizeMax: 2000, depthMax: 500,
  priceMaxCent: 1_000_000, maxImages: 8, imageMb: 5, fileMb: 10,
});

export const IMAGE_EXTENSIONS = Object.freeze([".png", ".jpg", ".jpeg", ".webp"]);
export const CAD_EXTENSIONS = Object.freeze([".svg", ".dxf"]);
export const PROGRAM_EXTENSIONS = Object.freeze([".lbrn", ".lbrn2", ".gcode", ".gc", ".nc", ".svg", ".dxf", ".zip"]);

export const MESSAGES = Object.freeze({
  name: `Bitte einen Namen mit 2 bis ${LIMITS.nameMax} Zeichen eingeben.`,
  description: `Bitte eine Beschreibung eingeben (höchstens ${LIMITS.descriptionMax} Zeichen).`,
  size: `Bitte eine ganze Zahl zwischen 1 und ${LIMITS.sizeMax} mm eingeben.`,
  depth: `Bitte leer lassen oder eine ganze Zahl zwischen 1 und ${LIMITS.depthMax} mm eingeben.`,
  price: "Bitte einen Preis zwischen 0,01 € und 10.000 € eingeben.",
  type: "Bitte die Produktart wählen.",
  engraving: "Bitte den Gravurbereich angeben (ganze Zahl in mm).",
  engravingTooBig: "Der Gravurbereich darf nicht größer als das Produkt sein.",
  settings: `Bitte die Lasereinstellungen eingeben (höchstens ${LIMITS.settingsMax} Zeichen).`,
  cadMissing: "Bitte eine CAD-Vorlage hochladen (SVG oder DXF).",
  cadType: "Die CAD-Vorlage muss eine SVG- oder DXF-Datei sein.",
  programMissing: "Bitte das Laserprogramm hochladen.",
  programType: "Erlaubt sind LightBurn (.lbrn, .lbrn2), G-Code (.gcode, .gc, .nc), SVG, DXF oder ZIP.",
  fileTooBig: `Die Datei darf höchstens ${LIMITS.fileMb} MB groß sein.`,
  imagesMissing: "Bitte mindestens ein Produktbild hochladen.",
  imagesTooMany: `Höchstens ${LIMITS.maxImages} Produktbilder.`,
  imageType: "Produktbilder müssen PNG, JPG oder WebP sein.",
  imageTooBig: `Ein Produktbild darf höchstens ${LIMITS.imageMb} MB groß sein.`,
});

/**
 * Euro-Eingabe → Cent. "29,90", "29.90", "29", "1.299,00 €" → 2990 / 2990 / 2900 / 129900.
 * @returns {number|null} null bei ungültiger Eingabe
 */
export function parseEuro(text) {
  let value = String(text ?? "").replace(/[€\s]/g, "");
  if (!value) return null;
  if (value.includes(",")) value = value.replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(value)) return null;
  return Math.round(Number(value) * 100);
}

/** Cent → Text fürs Eingabefeld, z. B. 2990 → "29,90". */
export function centToInput(cent) {
  if (cent === null || cent === undefined) return "";
  return (cent / 100).toFixed(2).replace(".", ",");
}

function wholeNumber(text, low, high) {
  const value = String(text ?? "").trim();
  if (!/^\d+$/.test(value)) return null;
  const number = Number(value);
  return number >= low && number <= high ? number : null;
}

export function extensionOf(name) {
  const match = /\.[^.]+$/.exec(String(name ?? "").toLowerCase());
  return match ? match[0] : "";
}

const MB = 1024 * 1024;

/**
 * Prüft das Formular wie das Backend.
 * @param {object} values Textfelder (name, description, width_mm, height_mm, depth_mm, price, product_type,
 *   engraving_width_mm, engraving_height_mm, laser_settings)
 * @param {{ images?: {name:string,size:number}[], cad?: {name,size}|null, program?: {name,size}|null,
 *   keptImages?: number, hasCad?: boolean, hasProgram?: boolean }} files
 * @returns {Record<string,string>} Feld → Fehlermeldung (leer = alles gut)
 */
export function validateProductForm(values, files = {}) {
  const errors = {};
  const name = String(values.name ?? "").trim();
  if (name.length < 2 || name.length > LIMITS.nameMax) errors.name = MESSAGES.name;
  const description = String(values.description ?? "").trim();
  if (!description || description.length > LIMITS.descriptionMax) errors.description = MESSAGES.description;

  const width = wholeNumber(values.width_mm, 1, LIMITS.sizeMax);
  const height = wholeNumber(values.height_mm, 1, LIMITS.sizeMax);
  if (width === null) errors.width_mm = MESSAGES.size;
  if (height === null) errors.height_mm = MESSAGES.size;
  if (String(values.depth_mm ?? "").trim() && wholeNumber(values.depth_mm, 1, LIMITS.depthMax) === null) {
    errors.depth_mm = MESSAGES.depth;
  }
  const cent = parseEuro(values.price);
  if (cent === null || cent < 1 || cent > LIMITS.priceMaxCent) errors.price = MESSAGES.price;

  const type = values.product_type;
  if (type === "customer_image") {
    for (const [field, size] of [["engraving_width_mm", width], ["engraving_height_mm", height]]) {
      const value = wholeNumber(values[field], 1, LIMITS.sizeMax);
      if (value === null) errors[field] = MESSAGES.engraving;
      else if (size !== null && value > size) errors[field] = MESSAGES.engravingTooBig;
    }
    const settings = String(values.laser_settings ?? "").trim();
    if (!settings || settings.length > LIMITS.settingsMax) errors.laser_settings = MESSAGES.settings;
    if (files.cad) {
      if (!CAD_EXTENSIONS.includes(extensionOf(files.cad.name))) errors.cad_template = MESSAGES.cadType;
      else if (files.cad.size > LIMITS.fileMb * MB) errors.cad_template = MESSAGES.fileTooBig;
    } else if (!files.hasCad) {
      errors.cad_template = MESSAGES.cadMissing;
    }
  } else if (type === "finished") {
    if (files.program) {
      if (!PROGRAM_EXTENSIONS.includes(extensionOf(files.program.name))) errors.laser_program = MESSAGES.programType;
      else if (files.program.size > LIMITS.fileMb * MB) errors.laser_program = MESSAGES.fileTooBig;
    } else if (!files.hasProgram) {
      errors.laser_program = MESSAGES.programMissing;
    }
  } else {
    errors.product_type = MESSAGES.type;
  }

  const images = files.images ?? [];
  const total = (files.keptImages ?? 0) + images.length;
  if (total === 0) errors.images = MESSAGES.imagesMissing;
  else if (total > LIMITS.maxImages) errors.images = MESSAGES.imagesTooMany;
  else {
    const bad = images.find((file) => !IMAGE_EXTENSIONS.includes(extensionOf(file.name)) || file.size > LIMITS.imageMb * MB);
    if (bad) errors.images = IMAGE_EXTENSIONS.includes(extensionOf(bad.name)) ? MESSAGES.imageTooBig : MESSAGES.imageType;
  }
  return errors;
}

/** Feldnamen des Backends → Feldnamen im Formular (nur "price_cent" heißt anders). */
export function formFieldFor(backendField) {
  return backendField === "price_cent" ? "price" : backendField;
}

/**
 * Datei → { name, data } mit dem Inhalt als Base64 (für den JSON-Körper).
 * @param {Blob & {name?: string}} file
 */
export async function fileToUpload(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  const chunk = 0x8000; // in Stücken, sonst wird String.fromCharCode bei großen Dateien zu lang
  for (let index = 0; index < bytes.length; index += chunk) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunk));
  }
  return { name: file.name ?? "", data: btoa(binary) };
}

/**
 * Schickt das Formular. Antwort: das gespeicherte Produkt.
 * Bei 422 hat der ApiError zusätzlich ``fields`` (Feld → Meldung).
 * @param {string} path z. B. "/products" oder "/products/5"
 * @param {"POST"|"PUT"} method
 * @param {object} payload Textfelder plus images / cad_template / laser_program (siehe fileToUpload)
 */
export async function sendProductForm(path, method, payload, { fetchImpl = fetch } = {}) {
  let response;
  try {
    response = await fetchImpl(`${API_BASE}${path}`, {
      method,
      body: JSON.stringify(payload),
      credentials: "same-origin",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
    });
  } catch {
    throw new ApiError(UNREACHABLE_MESSAGE, 0);
  }
  const body = await response.json().catch(() => null);
  if (response.ok) return body;
  const detail = body?.detail;
  const message = (detail && typeof detail === "object" && !Array.isArray(detail) ? detail.message : null)
    ?? extractErrorMessage(body) ?? "Das Produkt konnte nicht gespeichert werden.";
  const error = new ApiError(message, response.status);
  error.fields = detail?.fields ?? {};
  throw error;
}
