/**
 * LaserFlow – Warenkorb im Kundenkonto (US07 Task 2)
 *
 * Verbindung zu den Endpunkten unter /api/cart (app/orders/cart_router.py).
 * Der Warenkorb gibt es nur mit Anmeldung (Entscheidung 01.12.2026): Wer nicht
 * angemeldet ist, bekommt 401 und sieht im Frontend das Anmeldefenster (US03).
 *
 * Alle Funktionen außer removeCartItem liefern den ganzen Warenkorb:
 *   { items: [{ id, product_id, name, price_cent, quantity, line_total_cent, image, is_available }],
 *     item_count, total_cent }
 */
import { ApiError, requestJson } from "./api-client.js";

/** Leerer Warenkorb, z. B. für Besucher ohne Anmeldung. */
export const EMPTY_CART = Object.freeze({ items: [], item_count: 0, total_cent: 0 });

/**
 * Warenkorb des angemeldeten Kunden.
 * @param {{ request?: Function }} [options] nur für Tests austauschbar
 * @returns {Promise<object>} der Warenkorb
 * @throws {ApiError} 401 = nicht angemeldet, 0 = Server nicht erreichbar
 */
export function getCart({ request = requestJson } = {}) {
  return request("/cart");
}

/**
 * Legt ein Produkt in den Warenkorb (gleiches Produkt nochmal: Menge wird erhöht, höchstens 20).
 * @param {number} productId
 * @param {number} [quantity=1]
 * @param {{ customerImageId?: number|null, request?: Function }} [options]
 *   customerImageId: nur bei Produkten mit eigenem Bild (ID aus POST /api/images, US07 Task 3)
 * @returns {Promise<object>} der Warenkorb danach
 * @throws {ApiError} 401, 404 Produkt fehlt, 409 ausverkauft, 422 Menge oder Bild passt nicht
 */
export function addCartItem(productId, quantity = 1, { customerImageId = null, request = requestJson } = {}) {
  const body = { product_id: productId, quantity };
  if (customerImageId !== null && customerImageId !== undefined) body.customer_image_id = customerImageId;
  return request("/cart", { method: "POST", body });
}

/**
 * Ändert die Menge einer Position (1 bis 20).
 * @param {number} itemId ID der Position (nicht des Produkts)
 * @param {number} quantity
 * @param {{ request?: Function }} [options]
 * @returns {Promise<object>} der Warenkorb danach
 */
export function setCartQuantity(itemId, quantity, { request = requestJson } = {}) {
  return request(`/cart/${encodeURIComponent(itemId)}`, { method: "PATCH", body: { quantity } });
}

/**
 * Entfernt eine Position.
 * @param {number} itemId
 * @param {{ request?: Function }} [options]
 * @returns {Promise<null>}
 */
export function removeCartItem(itemId, { request = requestJson } = {}) {
  return request(`/cart/${encodeURIComponent(itemId)}`, { method: "DELETE" });
}

/**
 * Was passiert, wenn der Kunde bei einer Position auf − drückt:
 * ab Menge 2 wird verringert, bei Menge 1 wird die Position entfernt.
 * @param {{ id: number, quantity: number }} item
 * @returns {{ action: "remove" } | { action: "set", quantity: number }}
 */
export function minusAction(item) {
  return item.quantity <= 1 ? { action: "remove" } : { action: "set", quantity: item.quantity - 1 };
}

/**
 * true, wenn der Fehler „nicht angemeldet“ bedeutet.
 * @param {*} error
 */
export function isLoggedOut(error) {
  return error instanceof ApiError && error.status === 401;
}
