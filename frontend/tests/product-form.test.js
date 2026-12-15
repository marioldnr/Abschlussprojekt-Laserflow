/**
 * Tests für js/modules/product-form.js (Produkt anlegen / bearbeiten, US14)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MESSAGES, centToInput, extensionOf, fileToUpload, formFieldFor, parseEuro, sendProductForm, validateProductForm,
} from "../js/modules/product-form.js";

const board = {
  name: "Holzbrett mit deinem Foto", description: "Dein Foto in Birke.", width_mm: "200", height_mm: "160",
  depth_mm: "6", price: "29,90", product_type: "customer_image", engraving_width_mm: "180",
  engraving_height_mm: "140", laser_settings: "40 %, 300 mm/s",
};
const png = { name: "foto.png", size: 1000 };

test("parseEuro und centToInput", () => {
  assert.equal(parseEuro("29,90"), 2990);
  assert.equal(parseEuro("29.90"), 2990);
  assert.equal(parseEuro("29"), 2900);
  assert.equal(parseEuro("1.299,00 €"), 129900);
  assert.equal(parseEuro("29,999"), null);
  assert.equal(parseEuro("abc"), null);
  assert.equal(parseEuro(""), null);
  assert.equal(centToInput(2990), "29,90");
  assert.equal(centToInput(null), "");
});

test("vollständiges Produkt mit Kundenbild ist gültig", () => {
  assert.deepEqual(validateProductForm(board, { images: [png], cad: { name: "v.svg", size: 10 } }), {});
});

test("fertiges Produkt braucht das Laserprogramm, keinen Gravurbereich", () => {
  const finished = { ...board, product_type: "finished", engraving_width_mm: "", laser_settings: "" };
  assert.deepEqual(validateProductForm(finished, { images: [png] }), { laser_program: MESSAGES.programMissing });
  assert.deepEqual(validateProductForm(finished, { images: [png], program: { name: "x.lbrn2", size: 5 } }), {});
  assert.deepEqual(validateProductForm(finished, { images: [png], program: { name: "x.pdf", size: 5 } }),
    { laser_program: MESSAGES.programType });
});

test("Pflichtfelder und Grenzen", () => {
  const errors = validateProductForm({ product_type: "customer_image" }, {});
  for (const field of ["name", "description", "width_mm", "height_mm", "price", "engraving_width_mm",
    "engraving_height_mm", "laser_settings", "cad_template", "images"]) {
    assert.ok(errors[field], field);
  }
  assert.equal(validateProductForm({ ...board, engraving_width_mm: "250" }, { images: [png], hasCad: true })
    .engraving_width_mm, MESSAGES.engravingTooBig);
  assert.equal(validateProductForm({ ...board, product_type: "" }, { images: [png] }).product_type, MESSAGES.type);
});

test("Bearbeiten: vorhandene Dateien und Bilder zählen", () => {
  assert.deepEqual(validateProductForm(board, { keptImages: 2, hasCad: true }), {});
  assert.equal(validateProductForm(board, { keptImages: 0, hasCad: true }).images, MESSAGES.imagesMissing);
  assert.equal(validateProductForm(board, { keptImages: 8, images: [png], hasCad: true }).images, MESSAGES.imagesTooMany);
  assert.equal(validateProductForm(board, { images: [{ name: "x.gif", size: 1 }], hasCad: true }).images, MESSAGES.imageType);
  assert.equal(validateProductForm(board, { images: [{ name: "x.png", size: 6 * 1024 * 1024 }], hasCad: true }).images,
    MESSAGES.imageTooBig);
});

test("extensionOf und formFieldFor", () => {
  assert.equal(extensionOf("Vorlage.SVG"), ".svg");
  assert.equal(extensionOf("ohne"), "");
  assert.equal(formFieldFor("price_cent"), "price");
  assert.equal(formFieldFor("name"), "name");
});

test("fileToUpload: Name und Base64", async () => {
  const file = new Blob([new Uint8Array([72, 97, 108, 108, 111])]);
  file.name = "gruss.txt";
  assert.deepEqual(await fileToUpload(file), { name: "gruss.txt", data: "SGFsbG8=" });
});

test("sendProductForm: JSON, Erfolg und Feldfehler", async () => {
  const calls = [];
  const ok = async (url, options) => { calls.push([url, options]); return { ok: true, status: 201, json: async () => ({ id: 5 }) }; };
  assert.deepEqual(await sendProductForm("/products", "POST", { name: "X" }, { fetchImpl: ok }), { id: 5 });
  assert.equal(calls[0][0], "/api/products");
  assert.equal(calls[0][1].headers["Content-Type"], "application/json");
  assert.equal(calls[0][1].body, JSON.stringify({ name: "X" }));
  const bad = async () => ({ ok: false, status: 422,
    json: async () => ({ detail: { message: "Bitte prüfe die markierten Felder.", fields: { name: "Zu kurz" } } }) });
  await assert.rejects(sendProductForm("/products", "POST", {}, { fetchImpl: bad }), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.message, "Bitte prüfe die markierten Felder.");
    assert.deepEqual(error.fields, { name: "Zu kurz" });
    return true;
  });
  const offline = async () => { throw new Error("offline"); };
  await assert.rejects(sendProductForm("/products", "POST", {}, { fetchImpl: offline }), { status: 0 });
});
