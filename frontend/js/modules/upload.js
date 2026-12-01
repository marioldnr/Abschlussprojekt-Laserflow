/**
 * LaserFlow – upload.js (Hilfsfunktionen für "Dein Bild hochladen", US04 Task 4)
 *
 * Reine Funktionen ohne DOM und ohne Netzwerk, damit sie in tests/upload.test.js laufen.
 * Die Seite selbst steckt in js/bild-hochladen.js; der eigentliche Upload geht über
 * requestJson() aus api-client.js (POST /api/images).
 *
 * Die Meldungen und die Grenze von 5 MB sind dieselben wie im Backend
 * (app/images/service.py). Die Zielgröße entspricht app/images/quality.py.
 */

/** Seite, auf der man ein eigenes Bild hochlädt. */
export const UPLOAD_PAGE = "bild-hochladen.html";

/** Name des Parameters in der Adresse, z. B. bild-hochladen.html?produkt=3. */
export const PRODUCT_PARAM = "produkt";

/** Höchstgröße laut US04, genau 5 MB sind erlaubt (wie MAX_BYTES im Backend). */
export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

/** Erlaubte Dateitypen (wie im Backend: JPEG oder PNG, kein WebP). */
const ALLOWED_TYPES = ["image/jpeg", "image/png"];

/** Rand, der nicht graviert wird, und Pixel pro mm (wie app/images/quality.py). */
const MARGIN_MM = 1;
const PIXELS_PER_MM = 10;

/**
 * Adresse der Upload-Seite, optional mit dem gewählten Produkt.
 * @param {number|null} [productId]
 * @returns {string} "bild-hochladen.html" oder "bild-hochladen.html?produkt=3"
 */
export function uploadPageUrl(productId = null) {
  if (productId == null) return UPLOAD_PAGE;
  return `${UPLOAD_PAGE}?${new URLSearchParams({ [PRODUCT_PARAM]: String(productId) })}`;
}

/**
 * Nur Produkte, auf die ein Kunde ein eigenes Bild hochladen kann:
 * Produktart "customer_image" (has_customer_image) und nicht ausverkauft.
 * @param {object[]} products Produkte aus PRODUCTS (Form aus products.js)
 * @returns {object[]} neue Liste, die Eingabe bleibt unverändert
 */
export function uploadableProducts(products) {
  return products.filter((product) => product.has_customer_image && !product.is_sold_out);
}

/**
 * Zielgröße in Pixeln für einen Gravurbereich, z. B. 80 × 60 mm → 780 × 580 Pixel.
 * Formel wie in app/images/quality.py: (Maß − 2 × Rand) × Pixel pro mm.
 * Die Seite zeigt diese Zahl als Empfehlung; geprüft wird im Backend.
 * @param {number|null} widthMm
 * @param {number|null} heightMm
 * @returns {{width: number, height: number}|null} null, wenn kein Gravurbereich vorhanden ist
 */
export function targetPixels(widthMm, heightMm) {
  if (!widthMm || !heightMm) return null;
  const width = (widthMm - 2 * MARGIN_MM) * PIXELS_PER_MM;
  const height = (heightMm - 2 * MARGIN_MM) * PIXELS_PER_MM;
  if (width <= 0 || height <= 0) return null;
  return { width, height };
}

/**
 * Prüft die Datei im Browser, bevor sie hochgeladen wird. Das ist nur eine Vorprüfung
 * für schnelle Meldungen; das Backend prüft trotzdem alles noch einmal.
 * @param {File|null|undefined} file
 * @returns {string|null} Meldung für den Kunden oder null, wenn die Datei passt
 */
export function checkFileBeforeUpload(file) {
  if (!file) return "Bitte wähle ein Bild aus.";
  if (!ALLOWED_TYPES.includes(file.type)) return "Bitte wähle ein Bild im Format JPEG oder PNG.";
  if (file.size > MAX_UPLOAD_BYTES) return "Das Bild darf höchstens 5 MB groß sein.";
  return null;
}

/**
 * Liest das vorausgewählte Produkt aus der Adresse (?produkt=3).
 * Nur eine ganze Zahl, die zu einem hochladbaren Produkt gehört, zählt; sonst null.
 * Warum nicht einfach Number(): Number("") ist 0 und Number("2.5") ist keine ganze Zahl.
 * @param {string} search Adressteil ab dem Fragezeichen, z. B. window.location.search
 * @param {object[]} products Produkte aus PRODUCTS
 * @returns {number|null}
 */
export function selectedProductId(search, products) {
  const raw = new URLSearchParams(search).get(PRODUCT_PARAM);
  if (raw === null || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return uploadableProducts(products).some((product) => product.id === id) ? id : null;
}

/**
 * Name des Ereignisses, mit dem die Seite meldet, dass ein Bild für den Warenkorb bereit ist
 * (US07, Absprache mit Sita). Es wird auf `document` ausgelöst, nach dem Freistellen (oder
 * dem Fallback auf das Original) und nach jedem Wechsel der Variante.
 */
export const IMAGE_READY_EVENT = "laserflow:image-ready";

/**
 * Inhalt des Ereignisses `laserflow:image-ready` (`event.detail`).
 * @param {{id: number, chosen_variant: string|null}} image Bild aus der API (ImageResponse)
 * @param {{id: number, price_cent: number}} product Produkt aus PRODUCTS
 * @returns {{imageId: number, productId: number, variant: string|null, priceCent: number}}
 */
export function imageReadyDetail(image, product) {
  return {
    imageId: image.id,
    productId: product.id,
    variant: image.chosen_variant ?? null,
    priceCent: product.price_cent,
  };
}
