/**
 * Tests für js/modules/image-cart.js (US07 Task 3)
 *
 * Statt der echten Seite gibt es ein kleines Ersatz-Dokument mit Button und Ereignissen.
 * Der Warenkorb wird durch eine Ersatzfunktion ersetzt.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { BUTTON_ID, IMAGE_READY_EVENT, cartSelection, initImageCart } from "../js/modules/image-cart.js";

/** Ersatz-Dokument: ein Button, Ereignisse an document. */
function fakeDocument() {
  const listeners = {};
  const button = {
    hidden: true,
    disabled: false,
    handlers: [],
    addEventListener(type, fn) { if (type === "click") this.handlers.push(fn); },
    async click() { for (const fn of this.handlers) await fn(); },
  };
  return {
    button,
    getElementById: (id) => (id === BUTTON_ID ? button : null),
    addEventListener: (type, fn) => { (listeners[type] ??= []).push(fn); },
    send: (detail) => (listeners[IMAGE_READY_EVENT] ?? []).forEach((fn) => fn({ detail })),
  };
}

test("cartSelection: liest Bild und Produkt aus dem Ereignis", () => {
  assert.deepEqual(cartSelection({ imageId: 7, productId: 4, variant: "original", priceCent: 1290 }), { imageId: 7, productId: 4 });
});

test("cartSelection: fehlende oder ungültige Werte → null", () => {
  for (const detail of [null, {}, { imageId: 7 }, { productId: 4 }, { imageId: 0, productId: 4 }, { imageId: "abc", productId: 4 }]) {
    assert.equal(cartSelection(detail), null, JSON.stringify(detail));
  }
});

test("Button ist versteckt, bis ein Bild fertig ist", () => {
  const doc = fakeDocument();
  initImageCart({ doc, add: async () => true });
  assert.equal(doc.button.hidden, true);
  doc.send({ imageId: 7, productId: 4, variant: "original", priceCent: 1290 });
  assert.equal(doc.button.hidden, false);
});

test("Klick legt das zuletzt gemeldete Bild in den Warenkorb", async () => {
  const doc = fakeDocument();
  const calls = [];
  initImageCart({ doc, add: async (...args) => { calls.push(args); return true; } });
  doc.send({ imageId: 7, productId: 4, variant: "original" });
  doc.send({ imageId: 8, productId: 4, variant: "background_removed" }); // Kunde wechselt
  await doc.button.click();
  assert.deepEqual(calls, [[4, 1, 8]]);
  assert.equal(doc.button.disabled, false);
});

test("Ungültiges Ereignis blendet den Button wieder aus, Klick tut nichts", async () => {
  const doc = fakeDocument();
  const calls = [];
  initImageCart({ doc, add: async (...args) => calls.push(args) });
  doc.send({ imageId: 7, productId: 4 });
  doc.send({});
  assert.equal(doc.button.hidden, true);
  await doc.button.click();
  assert.equal(calls.length, 0);
});

test("Seite ohne Button: kein Absturz", () => {
  const doc = fakeDocument();
  doc.getElementById = () => null;
  assert.doesNotThrow(() => initImageCart({ doc, add: async () => true }));
});
