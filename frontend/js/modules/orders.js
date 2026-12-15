/**
 * LaserFlow – Bestellhistorie im Frontend (US09 Task 2)
 *
 * Verbindung zu GET /api/orders (app/orders/history_router.py) und reine Hilfsfunktionen
 * für die Anzeige (ohne Seite, damit sie in Node getestet werden können).
 * Das Backend liefert den Status schon als Text (status_label) und als Schritt der
 * Statusleiste (status_step: 1 eingegangen, 2 in Bearbeitung, 3 versendet, 0 storniert).
 */
import { requestJson } from "./api-client.js";

/** Die Schritte der Statusleiste laut US09, seit US12 mit „Fertig“. */
export const STATUS_STEPS = ["eingegangen", "in Bearbeitung", "Fertig", "versendet"]; // "Fertig" seit US12

/**
 * Anzeige der Zahlungsarten. Der Bestellabschluss speichert "paypal" und "bank_transfer"
 * (order_service.PAYMENT_METHODS); "bank" bleibt für ältere Testdaten erhalten.
 */
export const PAYMENT_LABELS = { paypal: "PayPal", bank_transfer: "Banküberweisung", bank: "Banküberweisung" };

/**
 * Links zur Rechnung (US09 Task 3). Das Backend liefert invoice_url (z. B. "/api/orders/42/invoice").
 * @param {{ invoice_url?: string|null }} order
 * @returns {{ view: string, download: string } | null} null, wenn es (noch) keine Rechnung gibt
 */
export function invoiceLinks(order) {
  if (!order?.invoice_url) return null;
  return { view: order.invoice_url, download: `${order.invoice_url}?download=true` };
}

/**
 * Überschrift einer Bestellung: Bestellnummer wie in der Bestätigung (z. B. "LF-000042").
 * Fehlt sie (ältere Antwort), die interne Nummer.
 * @param {{ id: number, order_number?: string }} order
 * @returns {string}
 */
export function orderTitle(order) {
  return order.order_number ? `Bestellung ${order.order_number}` : `Bestellung Nr. ${order.id}`;
}

/**
 * Holt die Bestellungen des angemeldeten Kunden, neueste zuerst.
 * @param {{ request?: Function }} [options] nur für Tests austauschbar
 * @returns {Promise<object[]>}
 * @throws {ApiError} 401 = nicht angemeldet, 0 = Server nicht erreichbar
 */
export function getOrders({ request = requestJson } = {}) {
  return request("/orders");
}

/**
 * Datum lesbar auf Deutsch, z. B. "1. Dezember 2026".
 * Nur das Datum zählt: "2026-12-08" wird als Kalendertag gelesen, nicht als UTC-Zeitpunkt,
 * damit es in Deutschland nicht um einen Tag verrutscht.
 * @param {string|null} value ISO-Datum ("2026-12-08") oder Zeitpunkt ("2026-12-01T10:00:00")
 * @returns {string} leer, wenn kein Datum
 */
export function formatDate(value) {
  if (!value) return "";
  const [year, month, day] = String(value).slice(0, 10).split("-").map(Number);
  if (!year || !month || !day) return "";
  return new Date(year, month - 1, day).toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" });
}

/**
 * Zustand jedes Schritts der Statusleiste.
 * @param {number} step status_step der Bestellung (0 = storniert)
 * @returns {("done"|"current"|"todo")[]} je ein Eintrag pro STATUS_STEPS
 */
export function stepStates(step) {
  return STATUS_STEPS.map((_, index) => {
    const number = index + 1;
    if (number < step) return "done";
    if (number === step) return step === STATUS_STEPS.length ? "done" : "current";
    return "todo";
  });
}

/**
 * Text zur Lieferung, passend zum Status.
 * @param {{ status_step: number, expected_delivery: string|null }} order
 * @returns {string}
 */
export function deliveryText(order) {
  if (order.status_step === 0) return "Diese Bestellung wurde storniert.";
  if (order.status_step === STATUS_STEPS.length) return "Deine Bestellung ist unterwegs.";
  if (!order.expected_delivery) return "Das Lieferdatum steht noch nicht fest.";
  return `Voraussichtliche Lieferung: ${formatDate(order.expected_delivery)}`;
}

/**
 * Zahlungsart für die Anzeige.
 * @param {string|null} method
 * @returns {string}
 */
export function paymentLabel(method) {
  return PAYMENT_LABELS[method] ?? "–";
}
