/**
 * Tests für js/modules/orders.js (Meine Bestellungen, US09 Task 2)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { STATUS_STEPS, deliveryText, formatDate, getOrders, paymentLabel, stepStates } from "../js/modules/orders.js";

test("getOrders: GET /orders", async () => {
  const calls = [];
  const answer = [{ id: 1 }];
  const result = await getOrders({ request: async (path) => { calls.push(path); return answer; } });
  assert.equal(result, answer);
  assert.deepEqual(calls, ["/orders"]);
});

test("formatDate: Datum und Zeitpunkt auf Deutsch, ohne Verrutschen um einen Tag", () => {
  assert.equal(formatDate("2026-12-08"), "8. Dezember 2026");
  assert.equal(formatDate("2026-12-01T23:30:00"), "1. Dezember 2026");
  assert.equal(formatDate("2027-01-01"), "1. Januar 2027");
});

test("formatDate: leer oder kaputt → leerer Text", () => {
  assert.equal(formatDate(null), "");
  assert.equal(formatDate(""), "");
  assert.equal(formatDate("kein Datum"), "");
});

test("stepStates: vier Schritte (US09, seit US12 mit „Fertig“)", () => {
  assert.deepEqual(STATUS_STEPS, ["eingegangen", "in Bearbeitung", "Fertig", "versendet"]);
  assert.deepEqual(stepStates(1), ["current", "todo", "todo", "todo"]);
  assert.deepEqual(stepStates(2), ["done", "current", "todo", "todo"]);
  assert.deepEqual(stepStates(3), ["done", "done", "current", "todo"]);
  assert.deepEqual(stepStates(4), ["done", "done", "done", "done"]);
  assert.deepEqual(stepStates(0), ["todo", "todo", "todo", "todo"]);
});

test("deliveryText: passend zum Status", () => {
  assert.equal(deliveryText({ status_step: 1, expected_delivery: "2026-12-08" }), "Voraussichtliche Lieferung: 8. Dezember 2026");
  assert.equal(deliveryText({ status_step: 2, expected_delivery: null }), "Das Lieferdatum steht noch nicht fest.");
  assert.equal(deliveryText({ status_step: 3, expected_delivery: "2026-12-08" }), "Voraussichtliche Lieferung: 8. Dezember 2026");
  assert.equal(deliveryText({ status_step: 4, expected_delivery: "2026-12-08" }), "Deine Bestellung ist unterwegs.");
  assert.equal(deliveryText({ status_step: 0, expected_delivery: "2026-12-08" }), "Diese Bestellung wurde storniert.");
});

test("paymentLabel: PayPal, Banküberweisung, unbekannt", () => {
  assert.equal(paymentLabel("paypal"), "PayPal");
  assert.equal(paymentLabel("bank"), "Banküberweisung");
  assert.equal(paymentLabel(null), "–");
});

// --------------------------------------------------------------------------- US09 Task 3 (Rechnung)

import { invoiceLinks, orderTitle } from "../js/modules/orders.js";

test("paymentLabel: bank_transfer (gespeicherter Wert des Bestellabschlusses) ist Banküberweisung", () => {
  assert.equal(paymentLabel("bank_transfer"), "Banküberweisung");
  assert.equal(paymentLabel("paypal"), "PayPal");
});

test("invoiceLinks: Ansehen und Herunterladen aus invoice_url, ohne Rechnung null", () => {
  assert.deepEqual(invoiceLinks({ invoice_url: "/api/orders/42/invoice" }), {
    view: "/api/orders/42/invoice",
    download: "/api/orders/42/invoice?download=true",
  });
  assert.equal(invoiceLinks({ invoice_url: null }), null);
  assert.equal(invoiceLinks({}), null);
});

test("orderTitle: Bestellnummer, sonst interne Nummer", () => {
  assert.equal(orderTitle({ id: 42, order_number: "LF-000042" }), "Bestellung LF-000042");
  assert.equal(orderTitle({ id: 42 }), "Bestellung Nr. 42");
});
