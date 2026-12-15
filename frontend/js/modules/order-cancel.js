/**
 * LaserFlow – Kunde storniert die eigene Bestellung (US12, Zusatz 15.12.2026).
 * Verbindung zu POST /api/orders/{id}/cancel (app/orders/cancel_router.py).
 * Der Server prüft alles selbst; canCustomerCancel blendet nur den Knopf ein oder aus.
 */
import { requestJson } from "./api-client.js";

/** Bis hierhin darf der Kunde selbst stornieren (wie status_service.CUSTOMER_CANCELLABLE). */
export const CUSTOMER_CANCELLABLE = Object.freeze(["ordered", "paid"]);

/** Zeigt die Seite "Bestellung stornieren" an? Nur bei "eingegangen". */
export function canCustomerCancel(order) {
  return CUSTOMER_CANCELLABLE.includes(order?.status);
}

/** Storniert die Bestellung. Antwort: { status, status_label, message } */
export function cancelOrder(orderId, { request = requestJson } = {}) {
  return request(`/orders/${encodeURIComponent(orderId)}/cancel`, { method: "POST" });
}
