/**
 * LaserFlow – Kundenliste für Mitarbeiter (US13), Verbindung zu /api/employee/customers
 * (app/accounts/customer_router.py). Hilfsfunktionen ohne DOM, getestet in tests/customer-api.test.js.
 */
import { requestJson } from "./api-client.js";

/** Filter in der Reihenfolge der Knöpfe. Schlüssel = Wert für ?status= und Feld in "counts". */
export const STATUS_FILTERS = Object.freeze([
  { value: "", count: "all", label: "Alle" },
  { value: "active", count: "active", label: "Aktiv" },
  { value: "unverified", count: "unverified", label: "Nicht bestätigt" },
  { value: "deleted", count: "deleted", label: "Konto gelöscht" },
]);

/**
 * Pfad für die Liste mit Suche und Filter.
 * @param {{ search?: string, status?: string }} [options]
 * @returns {string} z. B. "/employee/customers?suche=anna&status=active"
 */
export function customersPath({ search = "", status = "" } = {}) {
  const params = new URLSearchParams();
  if (search.trim()) params.set("suche", search.trim());
  if (status) params.set("status", status);
  const query = params.toString();
  return `/employee/customers${query ? `?${query}` : ""}`;
}

/** Liste holen: { customers: [...], counts: { all, active, unverified, deleted } } */
export function getCustomers(options, { request = requestJson } = {}) {
  return request(customersPath(options));
}

/** Stammdaten eines Kunden holen. */
export function getCustomer(id, { request = requestJson } = {}) {
  return request(`/employee/customers/${encodeURIComponent(id)}`);
}

/**
 * Zeilen für die Stammdaten in der Detailansicht. Leere Felder zeigen "–".
 * @param {object} detail Antwort von GET /employee/customers/{id}
 * @returns {Array<[string, string]>}
 */
export function detailRows(detail) {
  const dash = (value) => (value ? String(value) : "–");
  if (detail.status === "deleted") {
    return [
      ["Kundennummer", detail.customer_number],
      ["Status", detail.status_label],
      ["Persönliche Daten", "Gelöscht bzw. anonymisiert (Konto vom Kunden gelöscht)"],
    ];
  }
  const name = [detail.salutation, detail.first_name, detail.last_name].filter(Boolean).join(" ");
  const place = [detail.postal_code, detail.city].filter(Boolean).join(" ");
  return [
    ["Kundennummer", detail.customer_number],
    ["Name", dash(name)],
    ["E-Mail", dash(detail.email)],
    ["Adresse", detail.street || place ? [detail.street, place].filter(Boolean).join(", ") : "–"],
    ["Status", detail.status_label],
  ];
}

/** CSS-Klasse für das Status-Schild. */
export function statusClass(status) {
  return { active: "is-active", unverified: "is-unverified", deleted: "is-deleted" }[status] ?? "";
}

/**
 * Meldung, wenn die Liste nicht geladen werden kann.
 * @param {{ status?: number, message?: string }} error ApiError
 */
export function accessMessage(error) {
  if (error?.status === 401) return "Bitte melde dich mit deinem Mitarbeiterkonto an.";
  if (error?.status === 403) return "Die Kundenliste ist nur für Mitarbeiter und Admins.";
  return error?.message || "Die Kundenliste konnte nicht geladen werden.";
}
