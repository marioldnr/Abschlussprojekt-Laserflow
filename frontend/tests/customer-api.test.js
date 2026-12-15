/**
 * Tests für js/modules/customer-api.js (Kundenliste für Mitarbeiter, USxx)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  STATUS_FILTERS, accessMessage, customersPath, detailRows, getCustomer, getCustomers, statusClass,
} from "../js/modules/customer-api.js";

test("customersPath: Suche und Filter als Query, leere Werte weglassen", () => {
  assert.equal(customersPath(), "/employee/customers");
  assert.equal(customersPath({ search: "  anna ", status: "active" }), "/employee/customers?suche=anna&status=active");
  assert.equal(customersPath({ search: "Müller & Co" }), "/employee/customers?suche=M%C3%BCller+%26+Co");
});

test("STATUS_FILTERS: vier Filter, 'Alle' zuerst", () => {
  assert.deepEqual(STATUS_FILTERS.map((filter) => filter.value), ["", "active", "unverified", "deleted"]);
});

test("detailRows: Stammdaten mit Anrede, Adresse in einer Zeile", () => {
  const rows = detailRows({
    customer_number: "K-000042", status: "active", status_label: "Aktiv", salutation: "Frau",
    first_name: "Anna", last_name: "Muster", email: "anna@example.de",
    street: "Musterstraße 12a", postal_code: "90402", city: "Nürnberg",
  });
  assert.deepEqual(rows, [
    ["Kundennummer", "K-000042"], ["Name", "Frau Anna Muster"], ["E-Mail", "anna@example.de"],
    ["Adresse", "Musterstraße 12a, 90402 Nürnberg"], ["Status", "Aktiv"],
  ]);
});

test("detailRows: fehlende Werte als Strich", () => {
  const rows = Object.fromEntries(detailRows({ customer_number: "K-1", status: "unverified", status_label: "x" }));
  assert.equal(rows.Name, "–");
  assert.equal(rows.Adresse, "–");
});

test("detailRows: gelöschtes Konto zeigt keine persönlichen Daten", () => {
  const rows = detailRows({ customer_number: "K-7", status: "deleted", status_label: "Konto gelöscht", first_name: "X" });
  assert.equal(rows.length, 3);
  assert.ok(!rows.flat().includes("X"));
});

test("statusClass und accessMessage", () => {
  assert.equal(statusClass("deleted"), "is-deleted");
  assert.equal(statusClass("?"), "");
  assert.match(accessMessage({ status: 401 }), /melde dich/);
  assert.match(accessMessage({ status: 403 }), /nur für Mitarbeiter/);
  assert.equal(accessMessage({ status: 500, message: "Kaputt" }), "Kaputt");
});

test("getCustomers und getCustomer rufen die richtigen Pfade", async () => {
  const calls = [];
  const request = async (path) => { calls.push(path); return {}; };
  await getCustomers({ status: "deleted" }, { request });
  await getCustomer(42, { request });
  assert.deepEqual(calls, ["/employee/customers?status=deleted", "/employee/customers/42"]);
});
