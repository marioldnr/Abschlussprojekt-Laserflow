/**
 * Tests für js/modules/holz-vorschau.js (Vorschau "Auf Holz", US05 Erweiterung)
 *
 * Getestet werden nur die reinen Rechnungen (burnPixels, fitRect). renderWoodPreview() braucht
 * das DOM und wird in der Oberfläche von Hand geprüft.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { burnPixels, fitRect } from "../js/modules/holz-vorschau.js";

/** Ein Pixel als RGBA-Liste, damit die Tests lesbar bleiben. */
function pixel(r, g, b, a) {
  return [r, g, b, a];
}

test("burnPixels: schwarz und deckend wird voll deckend", () => {
  const out = burnPixels(Uint8ClampedArray.from(pixel(0, 0, 0, 255)));
  assert.equal(out[3], 255);
});

test("burnPixels: weiß wird unsichtbar (Holz bleibt)", () => {
  const out = burnPixels(Uint8ClampedArray.from(pixel(255, 255, 255, 255)));
  assert.equal(out[3], 0);
});

test("burnPixels: transparente Pixel bleiben unsichtbar, egal wie dunkel", () => {
  const out = burnPixels(Uint8ClampedArray.from(pixel(0, 0, 0, 0)));
  assert.equal(out[3], 0);
});

test("burnPixels: Farbe ist immer das Braun der Gravur", () => {
  const out = burnPixels(Uint8ClampedArray.from([...pixel(200, 10, 10, 255), ...pixel(5, 5, 5, 128)]));
  assert.deepEqual([...out.slice(0, 3)], [60, 35, 18]);
  assert.deepEqual([...out.slice(4, 7)], [60, 35, 18]);
});

test("burnPixels: Helligkeit in der Mitte, halb deckendes Motiv wird halb so stark", () => {
  // Grau 128 ist etwa halb hell: Alpha 255 * (1 - 0,5) ≈ 128
  const out = burnPixels(Uint8ClampedArray.from(pixel(128, 128, 128, 255)));
  assert.ok(Math.abs(out[3] - 127) <= 2, `Alpha ${out[3]} sollte etwa 127 sein`);
});

test("burnPixels: Eingabe bleibt unverändert, Ergebnis ist neues Array gleicher Länge", () => {
  const input = Uint8ClampedArray.from([...pixel(10, 20, 30, 255), ...pixel(250, 250, 250, 200)]);
  const copy = [...input];
  const out = burnPixels(input);
  assert.deepEqual([...input], copy);
  assert.notEqual(out, input);
  assert.equal(out.length, input.length);
});

test("fitRect: Querformat wird waagerecht voll eingepasst, mit Rand oben und unten", () => {
  // Motiv 200 x 100 in Fläche 1000 x 1000, 10 % Rand: verfügbar 800 x 800, Skalierung 4
  const rect = fitRect(200, 100, 1000, 1000, 0.1);
  assert.equal(rect.width, 800);
  assert.equal(rect.height, 400);
  assert.equal(rect.x, 100);
  assert.equal(rect.y, 300);
});

test("fitRect: Hochformat wird senkrecht eingepasst, zentriert", () => {
  // Motiv 100 x 200 in Fläche 1000 x 1000, 10 % Rand: Skalierung 4 in der Höhe
  const rect = fitRect(100, 200, 1000, 1000, 0.1);
  assert.equal(rect.height, 800);
  assert.equal(rect.width, 400);
  assert.equal(rect.y, 100);
  assert.equal(rect.x, 300);
});

test("fitRect: ohne Rand füllt das Motiv die Fläche in der engeren Richtung", () => {
  const rect = fitRect(1000, 500, 1200, 900, 0);
  assert.equal(rect.width, 1200);
  assert.equal(rect.height, 600);
  assert.equal(rect.y, 150);
});

test("fitRect: der Rand liegt auf jeder Seite (Motiv bleibt innerhalb der Fläche)", () => {
  const rect = fitRect(1200, 900, 1200, 900, 0.08);
  assert.ok(rect.x >= 1200 * 0.08 - 1e-9);
  assert.ok(rect.x + rect.width <= 1200 * 0.92 + 1e-9);
  assert.ok(rect.y >= 900 * 0.08 - 1e-9);
  assert.ok(rect.y + rect.height <= 900 * 0.92 + 1e-9);
});

test("fitRect: ungültige Maße ergeben alles 0", () => {
  assert.deepEqual(fitRect(0, 100, 1000, 1000, 0.1), { x: 0, y: 0, width: 0, height: 0 });
  assert.deepEqual(fitRect(100, 100, 0, 1000, 0.1), { x: 0, y: 0, width: 0, height: 0 });
});
