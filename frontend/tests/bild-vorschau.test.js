/**
 * Tests für js/modules/bild-vorschau.js (Vorschau des Freistellens, US05 Task 4)
 *
 * Getestet werden nur die reinen Hilfsfunktionen. renderPreview() braucht das DOM und
 * wird in der Oberfläche von Hand geprüft.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  BRUSH_SIZES,
  MAX_POINTS,
  MAX_STROKES,
  MAX_STROKE_POINTS,
  VIEW_BACKGROUND_REMOVED,
  VIEW_ORIGINAL,
  VIEW_SELECT,
  VIEW_WOOD,
  activeVariant,
  addPoint,
  addStroke,
  previewModes,
  relativePoint,
  thinStroke,
  undoLast,
} from "../js/modules/bild-vorschau.js";

const WITH_CUTOUT = {
  id: 1,
  original_url: "/api/images/1/original",
  background_removed_url: "/api/images/1/background-removed",
  chosen_variant: "background_removed",
};
const WITHOUT_CUTOUT = {
  id: 2,
  original_url: "/api/images/2/original",
  background_removed_url: null,
  chosen_variant: "original",
};

test("previewModes: mit Freistellbild gibt es Freigestellt, Original, Auf Holz und Auswählen", () => {
  assert.deepEqual(previewModes(WITH_CUTOUT), [VIEW_BACKGROUND_REMOVED, VIEW_ORIGINAL, VIEW_WOOD, VIEW_SELECT]);
});

test("previewModes: Auswählen gibt es nur mit Freistellbild", () => {
  assert.equal(previewModes(WITHOUT_CUTOUT).includes(VIEW_SELECT), false);
});

test("previewModes: ohne Freistellbild nur Original und Auf Holz", () => {
  assert.deepEqual(previewModes(WITHOUT_CUTOUT), [VIEW_ORIGINAL, VIEW_WOOD]);
});

test("previewModes: fehlendes Feld zählt wie kein Freistellbild", () => {
  assert.deepEqual(previewModes({ original_url: "/x" }), [VIEW_ORIGINAL, VIEW_WOOD]);
});

test("activeVariant: gewählte Freistellung wird angezeigt, wenn es sie gibt", () => {
  assert.equal(activeVariant(WITH_CUTOUT), VIEW_BACKGROUND_REMOVED);
  assert.equal(activeVariant({ ...WITH_CUTOUT, chosen_variant: "original" }), VIEW_ORIGINAL);
});

test("activeVariant: ohne Freistellbild immer das Original, auch wenn so gewählt", () => {
  assert.equal(activeVariant({ ...WITHOUT_CUTOUT, chosen_variant: "background_removed" }), VIEW_ORIGINAL);
  assert.equal(activeVariant({ original_url: "/x" }), VIEW_ORIGINAL);
});

// --------------------------------------------------------------------------- relativePoint (Klick in Bildkoordinaten)

test("relativePoint: Bild füllt die Box, Klick in der Mitte ergibt 0,5 / 0,5", () => {
  assert.deepEqual(relativePoint(200, 100, 400, 200, 800, 400), { x: 0.5, y: 0.5 });
});

test("relativePoint: Ecken des Bildes ergeben 0 und 1 (Grenzen inklusive)", () => {
  assert.deepEqual(relativePoint(0, 0, 400, 200, 800, 400), { x: 0, y: 0 });
  assert.deepEqual(relativePoint(400, 200, 400, 200, 800, 400), { x: 1, y: 1 });
});

test("relativePoint: Box breiter als Bild (object-fit contain), Rand links und rechts zählt nicht", () => {
  // Box 600 x 200, Bild 400 x 200: das Bild bleibt 400 x 200 und sitzt mit 100 px Rand links und rechts
  assert.equal(relativePoint(50, 100, 600, 200, 400, 200), null);
  assert.equal(relativePoint(550, 100, 600, 200, 400, 200), null);
  assert.deepEqual(relativePoint(300, 100, 600, 200, 400, 200), { x: 0.5, y: 0.5 });
});

test("relativePoint: Box höher als Bild, Rand oben und unten zählt nicht", () => {
  // Box 200 x 400, Bild 200 x 100: das Bild bleibt 200 x 100 und sitzt mit 150 px Rand oben und unten
  assert.equal(relativePoint(100, 100, 200, 400, 200, 100), null);
  assert.deepEqual(relativePoint(100, 200, 200, 400, 200, 100), { x: 0.5, y: 0.5 });
});

test("relativePoint: Bild kleiner als Box wird hochskaliert, Umrechnung bleibt richtig", () => {
  // Bild 100 x 50 in Box 300 x 300: skaliert 300 x 150, Rand je 75 px oben und unten
  assert.deepEqual(relativePoint(150, 75 + 75, 300, 300, 100, 50), { x: 0.5, y: 0.5 });
});

test("relativePoint: außerhalb der Box ist null", () => {
  assert.equal(relativePoint(-1, 10, 400, 200, 800, 400), null);
  assert.equal(relativePoint(10, 201, 400, 200, 800, 400), null);
});

test("relativePoint: ohne geladenes Bild oder leere Box ist null (noch keine Größe bekannt)", () => {
  assert.equal(relativePoint(10, 10, 400, 200, 0, 0), null);
  assert.equal(relativePoint(10, 10, 0, 0, 800, 400), null);
});

// --------------------------------------------------------------------------- addPoint (Auswahl begrenzen)

test("addPoint: hängt den Punkt an und lässt die alte Liste unverändert", () => {
  const before = [{ x: 0.1, y: 0.1, keep: true }];
  const after = addPoint(before, { x: 0.5, y: 0.5, keep: false });
  assert.equal(after.length, 2);
  assert.deepEqual(after[1], { x: 0.5, y: 0.5, keep: false });
  assert.equal(before.length, 1);
});

test("addPoint: bei der Höchstzahl kommt dieselbe Liste zurück", () => {
  const full = Array.from({ length: MAX_POINTS }, (_, i) => ({ x: i / 100, y: 0.5, keep: true }));
  const result = addPoint(full, { x: 0.9, y: 0.9, keep: true });
  assert.equal(result, full);
});

test("addPoint: der letzte freie Platz wird noch belegt", () => {
  const almostFull = Array.from({ length: MAX_POINTS - 1 }, () => ({ x: 0.5, y: 0.5, keep: true }));
  assert.equal(addPoint(almostFull, { x: 0.1, y: 0.1, keep: true }).length, MAX_POINTS);
});

test("addPoint: Höchstzahl ist 20, wie im Server", () => {
  assert.equal(MAX_POINTS, 20);
});

// --------------------------------------------------------------------------- Pinsel: addStroke, thinStroke, undoLast

const STROKE = { points: [[0.1, 0.1], [0.2, 0.2]], size: 0.05, keep: true };

test("addStroke: hängt den Strich an und lässt die alte Liste unverändert", () => {
  const before = [STROKE];
  const after = addStroke(before, { ...STROKE, keep: false });
  assert.equal(after.length, 2);
  assert.equal(after[1].keep, false);
  assert.equal(before.length, 1);
});

test("addStroke: bei der Höchstzahl kommt dieselbe Liste zurück", () => {
  const full = Array.from({ length: MAX_STROKES }, () => STROKE);
  assert.equal(addStroke(full, STROKE), full);
});

test("addStroke: der letzte freie Platz wird noch belegt", () => {
  const almostFull = Array.from({ length: MAX_STROKES - 1 }, () => STROKE);
  assert.equal(addStroke(almostFull, STROKE).length, MAX_STROKES);
});

test("Pinsel-Grenzen und Größen stimmen mit dem Server überein", () => {
  assert.equal(MAX_STROKES, 30);
  assert.equal(MAX_STROKE_POINTS, 500);
  assert.deepEqual(BRUSH_SIZES, { S: 0.02, M: 0.05, L: 0.1 });
});

test("thinStroke: nahe beieinander liegende Punkte fallen weg", () => {
  const points = [[0.5, 0.5], [0.5001, 0.5], [0.5002, 0.5], [0.5, 0.5], [0.6, 0.5]];
  const thinned = thinStroke(points, 0.004);
  assert.deepEqual(thinned, [[0.5, 0.5], [0.6, 0.5]]);
});

test("thinStroke: der letzte Punkt bleibt immer, auch wenn er nah dran liegt", () => {
  const points = [[0.5, 0.5], [0.6, 0.5], [0.6001, 0.5]];
  const thinned = thinStroke(points, 0.004);
  assert.deepEqual(thinned.at(-1), [0.6001, 0.5]);
  assert.deepEqual(thinned[0], [0.5, 0.5]);
});

test("thinStroke: ein einzelner Punkt bleibt als einzelner Punkt (Tupfer)", () => {
  assert.deepEqual(thinStroke([[0.3, 0.4]]), [[0.3, 0.4]]);
});

test("thinStroke: leerer Strich ergibt leere Liste", () => {
  assert.deepEqual(thinStroke([]), []);
});

test("thinStroke: zu viele Punkte werden gleichmäßig verteilt, erster und letzter bleiben", () => {
  const points = Array.from({ length: 1000 }, (_, i) => [i / 1000, 0.5]);
  const thinned = thinStroke(points, 0, 500);
  assert.equal(thinned.length, 500);
  assert.deepEqual(thinned[0], [0, 0.5]);
  assert.deepEqual(thinned.at(-1), [0.999, 0.5]);
});

test("thinStroke: ändert die Eingabe nicht", () => {
  const points = [[0.1, 0.1], [0.2, 0.2], [0.3, 0.3]];
  const copy = JSON.parse(JSON.stringify(points));
  thinStroke(points, 0.5);
  assert.deepEqual(points, copy);
});

test("undoLast: nimmt die letzte Aktion zurück und lässt den Rest", () => {
  const point = { x: 0.2, y: 0.5, keep: true };
  const history = [
    { type: "point", point },
    { type: "stroke", stroke: STROKE },
    { type: "point", point: { x: 0.8, y: 0.5, keep: false } },
  ];
  const result = undoLast(history);
  assert.deepEqual(result.points, [point]);
  assert.deepEqual(result.strokes, [STROKE]);
});

test("undoLast: ein Strich als letzte Aktion fällt weg, Klicks bleiben", () => {
  const history = [{ type: "point", point: { x: 0.2, y: 0.5, keep: true } }, { type: "stroke", stroke: STROKE }];
  assert.deepEqual(undoLast(history), { points: [{ x: 0.2, y: 0.5, keep: true }], strokes: [] });
});

test("undoLast: leerer Verlauf ergibt leere Auswahl, Verlauf bleibt unverändert", () => {
  const history = [{ type: "stroke", stroke: STROKE }];
  assert.deepEqual(undoLast([]), { points: [], strokes: [] });
  undoLast(history);
  assert.equal(history.length, 1);
});
