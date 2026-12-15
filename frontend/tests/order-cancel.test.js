/**
 * Tests für js/modules/order-cancel.js (Kunde storniert, US12)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { canCustomerCancel, cancelOrder } from "../js/modules/order-cancel.js";

test("canCustomerCancel: nur solange eingegangen", () => {
  assert.equal(canCustomerCancel({ status: "ordered" }), true);
  assert.equal(canCustomerCancel({ status: "paid" }), true);
  for (const status of ["in_production", "finished", "shipped", "cancelled"]) {
    assert.equal(canCustomerCancel({ status }), false);
  }
  assert.equal(canCustomerCancel(null), false);
});

test("cancelOrder: POST auf /orders/{id}/cancel", async () => {
  const calls = [];
  await cancelOrder(7, { request: async (path, options) => { calls.push([path, options]); return {}; } });
  assert.deepEqual(calls, [["/orders/7/cancel", { method: "POST" }]]);
});
