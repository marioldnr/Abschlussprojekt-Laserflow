/**
 * Tests für js/modules/upload.js (Hilfsfunktionen für "Dein Bild hochladen", US04 Task 4)
 *
 * Die Produkte sind in der Form, wie products.js sie nach toViewProduct() liefert.
 * Dateien werden durch einfache Objekte mit type und size ersetzt; die Funktionen brauchen nur diese Felder.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  IMAGE_READY_EVENT,
  MAX_UPLOAD_BYTES,
  PRODUCT_PARAM,
  UPLOAD_PAGE,
  checkFileBeforeUpload,
  imageReadyDetail,
  selectedProductId,
  targetPixels,
  uploadPageUrl,
  uploadableProducts,
} from "../js/modules/upload.js";

const PRODUCTS = [
  { id: 1, name: "X-Wing", has_customer_image: false, is_sold_out: false, engraving_width_mm: null, engraving_height_mm: null },
  { id: 2, name: "Gravurplatte", has_customer_image: true, is_sold_out: false, engraving_width_mm: 80, engraving_height_mm: 60 },
  { id: 3, name: "Platte ausverkauft", has_customer_image: true, is_sold_out: true, engraving_width_mm: 80, engraving_height_mm: 60 },
  { id: 4, name: "Große Platte", has_customer_image: true, is_sold_out: false, engraving_width_mm: 200, engraving_height_mm: 150 },
];

test("uploadPageUrl: ohne Produkt nur die Seite, mit Produkt der Parameter", () => {
  assert.equal(uploadPageUrl(), UPLOAD_PAGE);
  assert.equal(uploadPageUrl(null), UPLOAD_PAGE);
  assert.equal(uploadPageUrl(3), "bild-hochladen.html?produkt=3");
  assert.equal(UPLOAD_PAGE, "bild-hochladen.html");
  assert.equal(PRODUCT_PARAM, "produkt");
});

test("uploadableProducts: nur Produkte mit eigenem Bild, die nicht ausverkauft sind", () => {
  assert.deepEqual(uploadableProducts(PRODUCTS).map((p) => p.id), [2, 4]);
  assert.deepEqual(uploadableProducts([]), []);
});

test("uploadableProducts: Eingabeliste bleibt unverändert", () => {
  const before = PRODUCTS.length;
  uploadableProducts(PRODUCTS);
  assert.equal(PRODUCTS.length, before);
});

test("targetPixels: 80 × 60 mm ergeben 780 × 580 Pixel (Rand 1 mm, 10 Pixel pro mm)", () => {
  assert.deepEqual(targetPixels(80, 60), { width: 780, height: 580 });
});

test("targetPixels: fehlende oder zu kleine Maße ergeben null", () => {
  assert.equal(targetPixels(null, null), null);
  assert.equal(targetPixels(80, null), null);
  assert.equal(targetPixels(undefined, 60), null);
  assert.equal(targetPixels(0, 60), null);
  assert.equal(targetPixels(2, 60), null, "nach Abzug des Randes bleibt nichts");
});

test("checkFileBeforeUpload: JPEG und PNG passen", () => {
  assert.equal(checkFileBeforeUpload({ type: "image/jpeg", size: 1000 }), null);
  assert.equal(checkFileBeforeUpload({ type: "image/png", size: 1000 }), null);
});

test("checkFileBeforeUpload: keine Datei gibt eine Meldung", () => {
  assert.equal(checkFileBeforeUpload(null), "Bitte wähle ein Bild aus.");
  assert.equal(checkFileBeforeUpload(undefined), "Bitte wähle ein Bild aus.");
});

test("checkFileBeforeUpload: andere Formate werden abgelehnt", () => {
  const message = "Bitte wähle ein Bild im Format JPEG oder PNG.";
  for (const type of ["image/webp", "image/gif", "image/svg+xml", "application/pdf", ""]) {
    assert.equal(checkFileBeforeUpload({ type, size: 1000 }), message, type);
  }
});

test("checkFileBeforeUpload: genau 5 MB erlaubt, 5 MB + 1 Byte abgelehnt", () => {
  assert.equal(MAX_UPLOAD_BYTES, 5 * 1024 * 1024);
  assert.equal(checkFileBeforeUpload({ type: "image/jpeg", size: MAX_UPLOAD_BYTES }), null);
  assert.equal(
    checkFileBeforeUpload({ type: "image/jpeg", size: MAX_UPLOAD_BYTES + 1 }),
    "Das Bild darf höchstens 5 MB groß sein.",
  );
});

test("selectedProductId: liest eine gültige ID aus der Adresse", () => {
  assert.equal(selectedProductId("?produkt=2", PRODUCTS), 2);
  assert.equal(selectedProductId("?produkt=4", PRODUCTS), 4);
});

test("selectedProductId: unbekannte, ausverkaufte oder fremde IDs ergeben null", () => {
  assert.equal(selectedProductId("?produkt=999", PRODUCTS), null, "unbekannt");
  assert.equal(selectedProductId("?produkt=3", PRODUCTS), null, "ausverkauft");
  assert.equal(selectedProductId("?produkt=1", PRODUCTS), null, "ohne eigenes Bild");
});

test("selectedProductId: kein oder kaputter Parameter ergibt null", () => {
  for (const search of ["", "?", "?produkt=", "?produkt=abc", "?produkt=2.5", "?produkt=-2", "?produkt=2<script>", "?andere=2"]) {
    assert.equal(selectedProductId(search, PRODUCTS), null, search);
  }
});

test("IMAGE_READY_EVENT: Name des Ereignisses für den Warenkorb", () => {
  assert.equal(IMAGE_READY_EVENT, "laserflow:image-ready");
});

test("imageReadyDetail: Bild-ID, Produkt, gewählte Variante und Basispreis", () => {
  const product = { id: 2, price_cent: 2990 };
  assert.deepEqual(imageReadyDetail({ id: 7, chosen_variant: "background_removed" }, product), {
    imageId: 7,
    productId: 2,
    variant: "background_removed",
    priceCent: 2990,
  });
});

test("imageReadyDetail: ohne gewählte Variante ist variant null", () => {
  const product = { id: 2, price_cent: 2990 };
  assert.equal(imageReadyDetail({ id: 7, chosen_variant: undefined }, product).variant, null);
  assert.equal(imageReadyDetail({ id: 7, chosen_variant: null }, product).variant, null);
});
