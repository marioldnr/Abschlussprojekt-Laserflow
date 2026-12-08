/**
 * LaserFlow – Kasse und Bestellung (US07 Task 4 und 5)
 *
 * Verbindung zu den Endpunkten unter /api/orders (app/orders/order_router.py) und
 * Hilfsfunktionen ohne DOM, damit sie testbar sind (tests/order-api.test.js).
 *
 * Feldnamen im Kassenformular = Feldnamen in den Fehlermeldungen des Backends:
 *   ship_salutation, ship_first_name, ship_last_name, ship_street, ship_house_number,
 *   ship_postal_code, ship_city
 *   bill_… (dieselben Felder für eine abweichende Rechnungsadresse)
 *   billing_same (Checkbox), save_address (Checkbox: Lieferadresse ins Konto übernehmen),
 *   payment_method (Radio: "paypal" | "bank_transfer")
 * So landet jede Meldung des Servers ohne Umbenennen unter dem richtigen Feld.
 */
import { requestJson } from "./api-client.js";
import { city, houseNumber, personName, postalCode, required, streetName } from "./validation.js";

/** Zahlungsarten, wie das Backend sie kennt (order_service.PAYMENT_METHODS). */
export const PAYMENT_METHODS = Object.freeze({ paypal: "PayPal", bank_transfer: "Banküberweisung" });

/** Anreden, wie das Backend sie kennt (order_service.SALUTATIONS). Entscheidung 08.12.2026. */
export const SALUTATIONS = Object.freeze({ frau: "Frau", herr: "Herr", divers: "Divers", keine: "Keine Angabe" });

/** Meldung, wenn keine Anrede gewählt ist (wie order_service.MSG_SALUTATION_MISSING). */
export const SALUTATION_MISSING = "Bitte wähle eine Anrede.";

/** Regel für die Anrede. */
export function salutation(value) {
  return Object.hasOwn(SALUTATIONS, value) ? null : SALUTATION_MISSING;
}

/** Teile einer Adresse in der Reihenfolge des Formulars. */
export const ADDRESS_FIELDS = Object.freeze(["salutation", "first_name", "last_name", "street", "house_number", "postal_code", "city"]);

/** Prüfregeln pro Adressfeld; außer der Anrede dieselben wie bei Registrierung und „Mein Konto“. */
const ADDRESS_RULES = {
  salutation: [salutation],
  first_name: [required, personName],
  last_name: [required, personName],
  street: [required, streetName],
  house_number: [required, houseNumber],
  postal_code: [required, postalCode],
  city: [required, city],
};

/** Meldung, wenn keine Zahlungsart gewählt ist (wie order_service.MSG_PAYMENT_MISSING). */
export const PAYMENT_MISSING = "Bitte wähle eine Zahlungsart.";

/** Regel für die Zahlungsart. */
export function paymentMethod(value) {
  return Object.hasOwn(PAYMENT_METHODS, value) ? null : PAYMENT_MISSING;
}

/**
 * Prüfschema für das Kassenformular. Die Rechnungsadresse wird nur geprüft,
 * wenn sie von der Lieferadresse abweicht.
 * @param {boolean} billingSame true = Rechnungsadresse wie Lieferadresse
 * @returns {Record<string, Array<Function>>}
 */
export function checkoutSchema(billingSame) {
  const schema = {};
  for (const field of ADDRESS_FIELDS) schema[`ship_${field}`] = ADDRESS_RULES[field];
  if (!billingSame) {
    for (const field of ADDRESS_FIELDS) schema[`bill_${field}`] = ADDRESS_RULES[field];
  }
  schema.payment_method = [paymentMethod];
  return schema;
}

/**
 * Formularwerte für die Vorbelegung aus „Mein Konto“ (GET /api/account).
 * @param {object|null} account Antwort von getAccount()
 * Die Anrede steht im Konto erst, wenn sie einmal an der Kasse gespeichert wurde; sonst bleibt
 * die Auswahl auf „Bitte wählen“.
 * @returns {Record<string, string>} z. B. { ship_first_name: "Anna", … }
 */
export function prefillFromAccount(account) {
  const values = {};
  for (const field of ADDRESS_FIELDS) {
    const value = account?.[field] ?? "";
    values[`ship_${field}`] = field === "salutation" && !Object.hasOwn(SALUTATIONS, value) ? "" : value;
  }
  return values;
}

/**
 * Baut aus den Formularwerten den Body für POST /api/orders.
 * @param {Record<string, string|boolean>} values Ergebnis von readValues(form)
 * @returns {{ shipping: object, billing_same_as_shipping: boolean, billing: object|null,
 *   payment_method: string, save_address: boolean }}
 */
export function buildOrderPayload(values) {
  const address = (prefix) =>
    Object.fromEntries(ADDRESS_FIELDS.map((field) => [field, String(values[`${prefix}${field}`] ?? "").trim()]));
  const billingSame = values.billing_same !== false;
  return {
    shipping: address("ship_"),
    billing_same_as_shipping: billingSame,
    billing: billingSame ? null : address("bill_"),
    payment_method: String(values.payment_method ?? ""),
    save_address: values.save_address === true,
  };
}

/**
 * Holt die Feldfehler aus einer 422-Antwort von POST /api/orders.
 * @param {*} error ApiError
 * @returns {Record<string, string>} Feldname im Formular → Meldung
 */
export function orderFieldErrors(error) {
  const errors = {};
  const detail = error?.details?.detail;
  if (!Array.isArray(detail)) return errors;
  for (const item of detail) {
    const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : null;
    if (typeof field === "string" && item.msg) errors[field] = item.msg;
  }
  return errors;
}

/**
 * Erste Zeile einer Anschrift, z. B. "Frau Anna Muster". Das Backend liefert die Anrede schon
 * als Anzeigetext und leer bei „Divers“, „Keine Angabe“ und alten Bestellungen.
 * @param {{ salutation?: string, first_name: string, last_name: string }} address
 * @returns {string}
 */
export function addressName(address) {
  return [address?.salutation, address?.first_name, address?.last_name].filter(Boolean).join(" ");
}

/**
 * true, wenn der Warenkorb Artikel enthält, die nicht mehr bestellbar sind.
 * @param {{ items: Array<{ is_available: boolean }> }} cart
 */
export function hasUnavailableItems(cart) {
  return (cart?.items ?? []).some((item) => item.is_available === false);
}

/**
 * Datum für die Anzeige, z. B. "Dienstag, 8. Dezember 2026".
 * @param {string} isoDate "JJJJ-MM-TT" vom Backend
 * @returns {string}
 */
export function formatDeliveryDate(isoDate) {
  const [year, month, day] = String(isoDate).split("-").map(Number);
  if (!year || !month || !day) return "–";
  // Mittags statt Mitternacht, damit keine Zeitzone den Tag verschiebt
  const date = new Date(year, month - 1, day, 12);
  return date.toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

/**
 * Adresse der Rechnung als PDF (US09 Task 3).
 * Ohne download öffnet der Browser das PDF (ansehen und drucken), mit download wird es gespeichert.
 * @param {number|string} orderId
 * @param {{ download?: boolean }} [options]
 * @returns {string} z. B. "/api/orders/42/invoice" oder "/api/orders/42/invoice?download=true"
 */
export function invoiceUrl(orderId, { download = false } = {}) {
  const base = `/api/orders/${encodeURIComponent(orderId)}/invoice`;
  return download ? `${base}?download=true` : base;
}

/**
 * Bestellung abschließen.
 * @param {object} payload Ergebnis von buildOrderPayload()
 * @param {{ request?: Function }} [options] nur für Tests austauschbar
 * @returns {Promise<object>} die gespeicherte Bestellung
 * @throws {ApiError} 401 nicht angemeldet, 409 Warenkorb leer/Artikel nicht bestellbar, 422 Feldfehler
 */
export function placeOrder(payload, { request = requestJson } = {}) {
  return request("/orders", { method: "POST", body: payload });
}

/**
 * Eine eigene Bestellung laden (Bestellbestätigung).
 * @param {number|string} orderId
 * @param {{ request?: Function }} [options]
 * @returns {Promise<object>}
 * @throws {ApiError} 401 nicht angemeldet, 404 gibt es nicht oder fremd
 */
export function getOrder(orderId, { request = requestJson } = {}) {
  return request(`/orders/${encodeURIComponent(orderId)}`);
}
