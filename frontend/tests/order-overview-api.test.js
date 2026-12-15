/**
 * Tests für js/modules/order-overview-api.js (Bestellübersicht, US11)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  OVERVIEW_FILTERS, addressLines, formatDateTime, getOverview, orderCountLabel, orderStatusClass, overviewPath,
  productionState, summaryText,
} from "../js/modules/order-overview-api.js";

test("overviewPath: Filter als Query, leer = alle", () => {
  assert.equal(overviewPath(), "/employee/orders?status=open");
  assert.equal(overviewPath("shipped"), "/employee/orders?status=shipped");
  assert.equal(overviewPath(""), "/employee/orders?status=all");
});

test("OVERVIEW_FILTERS: 'Offen' zuerst", () => {
  assert.deepEqual(OVERVIEW_FILTERS.map((f) => f.value), ["open", "shipped", "cancelled", "all"]);
});

test("formatDateTime: Datum mit Uhrzeit, ungültig = leer", () => {
  assert.equal(formatDateTime("2026-12-03T10:05:00"), "3. Dezember 2026, 10:05 Uhr");
  assert.equal(formatDateTime(""), "");
  assert.equal(formatDateTime("kaputt"), "");
});

test("orderCountLabel und summaryText", () => {
  assert.equal(orderCountLabel(1), "1 Bestellung");
  assert.equal(orderCountLabel(3), "3 Bestellungen");
  assert.equal(summaryText([{ order_count: 2 }, { order_count: 1 }]), "3 Bestellungen von 2 Kunden");
  assert.equal(summaryText([{ order_count: 1 }]), "1 Bestellung von 1 Kunden");
});

test("addressLines: Anrede nur wenn vorhanden", () => {
  assert.deepEqual(
    addressLines({ salutation: "Frau", first_name: "Anna", last_name: "Muster", street: "Musterstraße 12a",
      postal_code: "90402", city: "Nürnberg", country: "Deutschland" }),
    ["Frau Anna Muster", "Musterstraße 12a", "90402 Nürnberg", "Deutschland"],
  );
  assert.deepEqual(addressLines({ salutation: "", first_name: "Ben", last_name: "Holz", street: "A 1",
    postal_code: "90762", city: "Fürth" }), ["Ben Holz", "A 1", "90762 Fürth"]);
  assert.deepEqual(addressLines(null), []);
});

test("productionState: kein Auftrag, wartend, bereit", () => {
  assert.match(productionState(null).label, /Noch kein/);
  const waiting = productionState({ status_label: "Dateien werden noch erzeugt", files: [], package_url: null });
  assert.match(waiting.hint, /US08/);
  const ready = productionState({ status_label: "Dateien bereit", files: [{ id: 1, label: "SVG", url: "/x" }],
    package_url: "/p" });
  assert.equal(ready.hint, "");
  assert.equal(ready.packageUrl, "/p");
});

test("orderStatusClass", () => {
  assert.equal(orderStatusClass("paid"), "is-paid");
  assert.equal(orderStatusClass("?"), "");
});

test("getOverview ruft den richtigen Pfad", async () => {
  const calls = [];
  await getOverview("cancelled", { request: async (path) => { calls.push(path); return {}; } });
  assert.deepEqual(calls, ["/employee/orders?status=cancelled"]);
});
