/**
 * LaserFlow – Bestellübersicht für Mitarbeiter (US11), Verbindung zu /api/employee/orders
 * (app/orders/overview_router.py). Hilfsfunktionen ohne DOM, getestet in tests/order-overview-api.test.js.
 */
import { requestJson } from "./api-client.js";

/** Filter in der Reihenfolge der Knöpfe. value = ?status=, count = Feld in "counts". */
export const OVERVIEW_FILTERS = Object.freeze([
  { value: "open", count: "open", label: "Offen" },
  { value: "shipped", count: "shipped", label: "Versendet" },
  { value: "cancelled", count: "cancelled", label: "Storniert" },
  { value: "all", count: "all", label: "Alle" },
]);

/** Pfad für die Liste, z. B. "/employee/orders?status=open". */
export function overviewPath(status = "open") {
  return `/employee/orders?status=${encodeURIComponent(status || "all")}`;
}

/** Bestellungen holen: { groups: [...], counts: { open, shipped, cancelled, all } } */
export function getOverview(status, { request = requestJson } = {}) {
  return request(overviewPath(status));
}

/** "3. Dezember 2026, 10:05 Uhr" – mit Uhrzeit, damit die Reihenfolge nachvollziehbar ist. */
export function formatDateTime(value) {
  if (!value) return "";
  const match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
  if (!match) return "";
  const [, year, month, day, hour = "00", minute = "00"] = match;
  const date = new Date(Number(year), Number(month) - 1, Number(day));
  const text = date.toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" });
  return `${text}, ${hour}:${minute} Uhr`;
}

/** "1 Bestellung" / "3 Bestellungen" */
export function orderCountLabel(count) {
  return count === 1 ? "1 Bestellung" : `${count} Bestellungen`;
}

/** "4 Bestellungen von 3 Kunden" */
export function summaryText(groups) {
  const orders = groups.reduce((sum, group) => sum + group.order_count, 0);
  const customers = groups.length === 1 ? "1 Kunden" : `${groups.length} Kunden`;
  return `${orderCountLabel(orders)} von ${customers}`;
}

/** Adresse als Zeilen: ["Frau Anna Muster", "Musterstraße 12a", "90402 Nürnberg", "Deutschland"] */
export function addressLines(address) {
  if (!address) return [];
  const name = [address.salutation, address.first_name, address.last_name].filter(Boolean).join(" ");
  return [name, address.street, `${address.postal_code} ${address.city}`.trim(), address.country].filter(Boolean);
}

/**
 * Was zur Produktion angezeigt wird.
 * @param {object|null} production Feld "production" einer Bestellung
 * @returns {{label: string, files: Array, packageUrl: string|null, hint: string}}
 */
export function productionState(production) {
  if (!production) {
    return { label: "Noch kein Produktionsauftrag", files: [], packageUrl: null,
      hint: "Der Auftrag entsteht, sobald die Bestellung bezahlt ist." };
  }
  const ready = production.files.length > 0 || production.package_url;
  return {
    label: production.status_label,
    files: production.files,
    packageUrl: production.package_url,
    hint: ready ? "" : "Produktionsdatei und -paket erscheinen hier, sobald sie erzeugt sind (US08).",
  };
}

/** Status-Klasse für das Schild einer Bestellung. */
export function orderStatusClass(status) {
  return {
    ordered: "is-new", paid: "is-new", in_production: "is-production", finished: "is-finished", shipped: "is-shipped",
    cancelled: "is-cancelled",
  }[status] ?? "";
}

/** Höchstlänge des Stornogrunds (wie status_service.MAX_REASON_LENGTH). */
export const MAX_REASON_LENGTH = 500;

/**
 * Status einer Bestellung ändern (US12): PUT /employee/orders/{id}/status.
 * @param {string} [reason] Grund beim Stornieren (optional), steht in der E-Mail an den Kunden
 * @returns {Promise<{order: object, mail: "sent"|"not_sent"|"none", message: string}>}
 */
export function changeStatus(orderId, status, reason, { request = requestJson } = {}) {
  const body = reason && reason.trim() ? { status, reason: reason.trim() } : { status };
  return request(`/employee/orders/${encodeURIComponent(orderId)}/status`, { method: "PUT", body });
}

/** Knopftext für einen Status, z. B. "In Bearbeitung · E-Mail an Kunden". */
export function statusButtonText(option) {
  const label = option.label.charAt(0).toUpperCase() + option.label.slice(1);
  return option.sends_mail ? `${label} · E-Mail an Kunden` : label;
}
