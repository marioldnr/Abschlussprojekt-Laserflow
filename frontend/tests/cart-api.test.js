/**
 * Tests für js/modules/cart-api.js (Warenkorb im Kundenkonto, US07 Task 2)
 *
 * Der Server wird durch eine Ersatzfunktion ersetzt, die die Aufrufe aufzeichnet.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  EMPTY_CART, addCartItem, getCart, isLoggedOut, minusAction, removeCartItem, setCartQuantity,
} from "../js/modules/cart-api.js";
import { ApiError } from "../js/modules/api-client.js";

/** Ersatz für requestJson: zeichnet auf und liefert eine feste Antwort. */
function fakeRequest(answer = { items: [], item_count: 0, total_cent: 0 }) {
  const calls = [];
  const request = async (path, options) => {
    calls.push(options === undefined ? { path } : { path, options });
    return answer;
  };
  return { calls, request };
}

test("getCart: GET /cart", async () => {
  const fake = fakeRequest();
  await getCart({ request: fake.request });
  assert.deepEqual(fake.calls, [{ path: "/cart" }]);
});

test("addCartItem: POST /cart mit Produkt und Menge", async () => {
  const answer = { items: [{ id: 1 }], item_count: 2, total_cent: 4980 };
  const fake = fakeRequest(answer);
  const cart = await addCartItem(3, 2, { request: fake.request });
  assert.equal(cart, answer);
  assert.deepEqual(fake.calls, [{ path: "/cart", options: { method: "POST", body: { product_id: 3, quantity: 2 } } }]);
});

test("addCartItem: Menge ist standardmäßig 1", async () => {
  const fake = fakeRequest();
  await addCartItem(3, undefined, { request: fake.request });
  assert.equal(fake.calls[0].options.body.quantity, 1);
});

test("addCartItem: mit eigenem Bild wird customer_image_id mitgeschickt", async () => {
  const fake = fakeRequest();
  await addCartItem(4, 1, { customerImageId: 8, request: fake.request });
  assert.deepEqual(fake.calls[0].options.body, { product_id: 4, quantity: 1, customer_image_id: 8 });
});

test("addCartItem: ohne Bild kein customer_image_id im Body", async () => {
  const fake = fakeRequest();
  await addCartItem(3, 1, { request: fake.request });
  assert.equal("customer_image_id" in fake.calls[0].options.body, false);
});

test("setCartQuantity: PATCH /cart/{id} mit neuer Menge", async () => {
  const fake = fakeRequest();
  await setCartQuantity(7, 5, { request: fake.request });
  assert.deepEqual(fake.calls, [{ path: "/cart/7", options: { method: "PATCH", body: { quantity: 5 } } }]);
});

test("removeCartItem: DELETE /cart/{id}", async () => {
  const fake = fakeRequest(null);
  await removeCartItem(7, { request: fake.request });
  assert.deepEqual(fake.calls, [{ path: "/cart/7", options: { method: "DELETE" } }]);
});

test("minusAction: ab Menge 2 verringern, bei Menge 1 entfernen", () => {
  assert.deepEqual(minusAction({ id: 1, quantity: 3 }), { action: "set", quantity: 2 });
  assert.deepEqual(minusAction({ id: 1, quantity: 2 }), { action: "set", quantity: 1 });
  assert.deepEqual(minusAction({ id: 1, quantity: 1 }), { action: "remove" });
});

test("isLoggedOut: nur bei 401", () => {
  assert.equal(isLoggedOut(new ApiError("Bitte melde dich an.", 401)), true);
  assert.equal(isLoggedOut(new ApiError("ausverkauft", 409)), false);
  assert.equal(isLoggedOut(new ApiError("nicht erreichbar", 0)), false);
  assert.equal(isLoggedOut(new Error("x")), false);
});

test("EMPTY_CART: leer und unveränderlich", () => {
  assert.deepEqual(EMPTY_CART, { items: [], item_count: 0, total_cent: 0 });
  assert.equal(Object.isFrozen(EMPTY_CART), true);
});
