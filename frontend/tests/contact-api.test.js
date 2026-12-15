/**
 * Tests für js/modules/contact-api.js (Kontaktformular, USxx)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { validateAll } from "../js/modules/validation.js";
import {
  MSG_CONSENT, MSG_MESSAGE_LENGTH, MSG_SUBJECT_LENGTH, buildContactPayload, contactSchema, senderLabel,
  sendContactMessage,
} from "../js/modules/contact-api.js";

const GUEST = { name: "Ben Holz", email: "ben@example.de", subject: "", message: "Geht auch Hochformat?", consent: true };

test("contactSchema: Gast braucht Name und E-Mail, angemeldet nicht", () => {
  assert.ok("name" in contactSchema(false) && "email" in contactSchema(false));
  assert.ok(!("name" in contactSchema(true)) && !("email" in contactSchema(true)));
});

test("contactSchema: gültige Eingaben ohne Fehler", () => {
  assert.deepEqual(validateAll(GUEST, contactSchema(false)), {});
});

test("contactSchema: Nachricht, Betreff und Einwilligung werden geprüft", () => {
  const errors = validateAll({ ...GUEST, message: "kurz", subject: "x".repeat(121), consent: false }, contactSchema(true));
  assert.equal(errors.message, MSG_MESSAGE_LENGTH);
  assert.equal(errors.subject, MSG_SUBJECT_LENGTH);
  assert.equal(errors.consent, MSG_CONSENT);
});

test("contactSchema: Gast mit falscher E-Mail", () => {
  assert.ok(validateAll({ ...GUEST, email: "ben@" }, contactSchema(false)).email);
});

test("buildContactPayload: angemeldet ohne Name und E-Mail, Text getrimmt", () => {
  const payload = buildContactPayload({ ...GUEST, message: "  Hallo zusammen  ", website: "" }, true);
  assert.deepEqual(payload, { name: "", email: "", subject: "", message: "Hallo zusammen", consent: true, website: "" });
  assert.equal(buildContactPayload(GUEST, false).email, "ben@example.de");
});

test("senderLabel: Name und Adresse, ohne Namen nur die Adresse", () => {
  assert.equal(senderLabel({ first_name: "Anna", last_name: "Muster", email: "a@b.de" }), "Anna Muster (a@b.de)");
  assert.equal(senderLabel({ email: "a@b.de" }), "a@b.de");
});

test("sendContactMessage: POST /contact", async () => {
  const calls = [];
  await sendContactMessage({ message: "x" }, { request: async (path, options) => { calls.push([path, options]); return {}; } });
  assert.deepEqual(calls, [["/contact", { method: "POST", body: { message: "x" } }]]);
});
