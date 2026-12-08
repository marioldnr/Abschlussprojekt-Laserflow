/**
 * Tests für js/modules/order-api.js (Kasse und Bestellung, US07 Task 4 und 5)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { ApiError } from "../js/modules/api-client.js";
import { validateAll } from "../js/modules/validation.js";
import {
  PAYMENT_MISSING, SALUTATION_MISSING, addressName, buildOrderPayload, checkoutSchema, formatDeliveryDate,
  getOrder, hasUnavailableItems, orderFieldErrors, placeOrder, prefillFromAccount,
} from "../js/modules/order-api.js";

const SHIP = {
  ship_salutation: "frau", ship_first_name: "Anna", ship_last_name: "Muster", ship_street: "Musterstraße",
  ship_house_number: "12a", ship_postal_code: "90402", ship_city: "Nürnberg",
};

test("prefillFromAccount: Adresse aus „Mein Konto“ wird zur Lieferadresse", () => {
  const values = prefillFromAccount({ salutation: "frau", first_name: "Anna", last_name: "Muster", street: "Musterstraße",
    house_number: "12a", postal_code: "90402", city: "Nürnberg", email: "a@b.de" });
  assert.deepEqual(values, SHIP);
});

test("prefillFromAccount: fehlendes Konto ergibt leere Felder", () => {
  assert.equal(prefillFromAccount(null).ship_city, "");
});

test("buildOrderPayload: gleiche Rechnungsadresse schickt billing = null", () => {
  const payload = buildOrderPayload({ ...SHIP, ship_city: "  Nürnberg ", billing_same: true, payment_method: "paypal" });
  assert.equal(payload.shipping.city, "Nürnberg");
  assert.equal(payload.billing_same_as_shipping, true);
  assert.equal(payload.billing, null);
  assert.equal(payload.payment_method, "paypal");
});

test("buildOrderPayload: abweichende Rechnungsadresse wird mitgeschickt", () => {
  const payload = buildOrderPayload({ ...SHIP, billing_same: false, bill_first_name: "Ben", bill_city: "Fürth",
    payment_method: "bank_transfer" });
  assert.equal(payload.billing_same_as_shipping, false);
  assert.equal(payload.billing.first_name, "Ben");
  assert.equal(payload.billing.street, ""); // leer → Backend meldet das Feld
});

test("checkoutSchema: gültige Eingaben ohne Fehler", () => {
  assert.deepEqual(validateAll({ ...SHIP, payment_method: "paypal" }, checkoutSchema(true)), {});
});

test("checkoutSchema: Rechnungsadresse nur geprüft, wenn sie abweicht", () => {
  assert.ok(!("bill_city" in checkoutSchema(true)));
  const errors = validateAll({ ...SHIP, payment_method: "paypal" }, checkoutSchema(false));
  assert.equal(errors.bill_city, "Bitte fülle dieses Feld aus.");
});

test("checkoutSchema: ungültige Felder und fehlende Zahlungsart", () => {
  const errors = validateAll({ ...SHIP, ship_postal_code: "1010", ship_street: "Weg 5", payment_method: "" },
    checkoutSchema(true));
  assert.ok(errors.ship_postal_code); // nur deutsche PLZ (5 Ziffern)
  assert.ok(errors.ship_street);
  assert.equal(errors.payment_method, PAYMENT_MISSING);
  assert.equal(validateAll({ ...SHIP, payment_method: "kreditkarte" }, checkoutSchema(true)).payment_method,
    PAYMENT_MISSING);
});

test("orderFieldErrors: Meldungen des Backends pro Feld", () => {
  const error = new ApiError("x", 422, { detail: [
    { loc: ["body", "ship_postal_code"], msg: "PLZ falsch" },
    { loc: ["body", "payment_method"], msg: "Zahlungsart fehlt" },
  ] });
  assert.deepEqual(orderFieldErrors(error), { ship_postal_code: "PLZ falsch", payment_method: "Zahlungsart fehlt" });
  assert.deepEqual(orderFieldErrors(new ApiError("Warenkorb leer", 409, { detail: "Warenkorb leer" })), {});
  assert.deepEqual(orderFieldErrors(null), {});
});

test("hasUnavailableItems erkennt nicht mehr bestellbare Artikel", () => {
  assert.equal(hasUnavailableItems({ items: [{ is_available: true }] }), false);
  assert.equal(hasUnavailableItems({ items: [{ is_available: true }, { is_available: false }] }), true);
  assert.equal(hasUnavailableItems(null), false);
});

test("formatDeliveryDate: deutsches Datum mit Wochentag, ungültig → –", () => {
  assert.equal(formatDeliveryDate("2026-12-08"), "Dienstag, 8. Dezember 2026");
  assert.equal(formatDeliveryDate(""), "–");
  assert.equal(formatDeliveryDate(null), "–");
});

test("placeOrder und getOrder rufen die richtigen Endpunkte auf", async () => {
  const calls = [];
  const request = async (path, options) => { calls.push([path, options]); return { id: 7 }; };
  await placeOrder({ payment_method: "paypal" }, { request });
  await getOrder(7, { request });
  assert.deepEqual(calls[0], ["/orders", { method: "POST", body: { payment_method: "paypal" } }]);
  assert.deepEqual(calls[1], ["/orders/7", undefined]);
});

test("invoiceUrl: Rechnung ansehen und herunterladen (US09)", async () => {
  const { invoiceUrl } = await import("../js/modules/order-api.js");
  assert.equal(invoiceUrl(42), "/api/orders/42/invoice");
  assert.equal(invoiceUrl(42, { download: true }), "/api/orders/42/invoice?download=true");
});

/* ---------- Anrede und „Lieferadresse im Konto speichern“ (US07) ---------- */

test("prefillFromAccount: Konto ohne Anrede lässt die Auswahl auf „Bitte wählen“", () => {
  assert.equal(prefillFromAccount({ first_name: "Anna", salutation: null }).ship_salutation, "");
  assert.equal(prefillFromAccount({ salutation: "unbekannt" }).ship_salutation, "");
  assert.equal(prefillFromAccount({ salutation: "divers" }).ship_salutation, "divers");
});

test("checkoutSchema: Anrede ist Pflicht, für Liefer- und abweichende Rechnungsadresse", () => {
  const errors = validateAll({ ...SHIP, ship_salutation: "", payment_method: "paypal" }, checkoutSchema(false));
  assert.equal(errors.ship_salutation, SALUTATION_MISSING);
  assert.equal(errors.bill_salutation, SALUTATION_MISSING);
  for (const value of ["frau", "herr", "divers", "keine"]) {
    assert.equal(validateAll({ ...SHIP, ship_salutation: value, payment_method: "paypal" },
      checkoutSchema(true)).ship_salutation, undefined, value);
  }
  assert.equal(validateAll({ ...SHIP, ship_salutation: "dr", payment_method: "paypal" },
    checkoutSchema(true)).ship_salutation, SALUTATION_MISSING);
});

test("buildOrderPayload: Anrede und save_address werden mitgeschickt", () => {
  const payload = buildOrderPayload({ ...SHIP, billing_same: false, bill_salutation: "herr", save_address: true,
    payment_method: "paypal" });
  assert.equal(payload.shipping.salutation, "frau");
  assert.equal(payload.billing.salutation, "herr");
  assert.equal(payload.save_address, true);
  assert.equal(buildOrderPayload({ ...SHIP, payment_method: "paypal" }).save_address, false);
});

test("addressName: Anrede nur, wenn das Backend eine liefert", () => {
  assert.equal(addressName({ salutation: "Frau", first_name: "Anna", last_name: "Muster" }), "Frau Anna Muster");
  assert.equal(addressName({ salutation: "", first_name: "Alex", last_name: "Neu" }), "Alex Neu");
  assert.equal(addressName({ first_name: "Alt", last_name: "Bestellung" }), "Alt Bestellung");
});
