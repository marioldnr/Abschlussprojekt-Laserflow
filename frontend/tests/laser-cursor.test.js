/**
 * Tests für js/modules/laser-cursor.js (Laserpunkt als Mauszeiger)
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { follow, laserCursorWanted } from "../js/modules/laser-cursor.js";

test("follow: Ring geht ein Stück auf den Punkt zu", () => {
  assert.equal(follow(0, 100, 0.25), 25);
  assert.equal(follow(100, 100), 100);
});

test("laserCursorWanted: nur mit Maus und ohne 'Bewegung reduzieren'", () => {
  const media = (fine, reduce) => (query) => ({
    matches: query.includes("pointer") ? fine : reduce,
  });
  assert.equal(laserCursorWanted(media(true, false)), true);
  assert.equal(laserCursorWanted(media(false, false)), false); // Touch
  assert.equal(laserCursorWanted(media(true, true)), false); // Bewegung reduzieren
  assert.equal(laserCursorWanted(undefined), false);
});

test("initLaserCursor: ohne Dokument passiert nichts", async () => {
  const { initLaserCursor } = await import("../js/modules/laser-cursor.js");
  assert.equal(initLaserCursor({ doc: null }), false);
});
