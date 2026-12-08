/**
 * Tests für js/modules/produkt-upload.js (Upload-Bereich auf der Produktseite, US04 Task 4)
 *
 * Geprüft werden die Texte ohne DOM. Den Ablauf im Browser (Anmeldefenster, Ladeanzeige,
 * Ergebnis) wurde im Browser mit nachgestelltem Backend geprüft (Arbeitsprotokoll 08.12.2026).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MSG_SUITABLE, MSG_SUITABLE_WITH_HINTS, RETENTION_NOTE, resultTexts, sizeHint,
} from "../js/modules/produkt-upload.js";

test("sizeHint: empfohlene Pixel für den Gravurbereich plus Löschfrist", () => {
  const hint = sizeHint({ engraving_width_mm: 80, engraving_height_mm: 60 });
  assert.match(hint, /^Ideal: mindestens \d+ × \d+ Pixel\. /);
  assert.ok(hint.endsWith(RETENTION_NOTE));
});

test("sizeHint: ohne Gravurbereich nur die Löschfrist", () => {
  assert.equal(sizeHint({}), RETENTION_NOTE);
  assert.equal(sizeHint(null), RETENTION_NOTE);
});

test("resultTexts: ohne Warnungen eignet sich das Bild", () => {
  assert.deepEqual(resultTexts({ quality_warnings: [], needs_upscale: false }),
    { success: MSG_SUITABLE, warnings: [], upscale: false });
});

test("resultTexts: Warnungen und Vergrößerung werden ehrlich angezeigt", () => {
  const texts = resultTexts({ quality_warnings: ["Das Bild ist etwas unscharf."], needs_upscale: true });
  assert.equal(texts.success, MSG_SUITABLE_WITH_HINTS);
  assert.deepEqual(texts.warnings, ["Das Bild ist etwas unscharf."]);
  assert.equal(texts.upscale, true);
});

test("resultTexts: fehlende Felder sind keine Warnungen", () => {
  assert.deepEqual(resultTexts(undefined), { success: MSG_SUITABLE, warnings: [], upscale: false });
});
