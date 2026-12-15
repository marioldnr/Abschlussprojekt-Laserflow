/**
 * LaserFlow – laser-cursor.js (Laserpunkt als Mauszeiger mit Lichtschein, Startseite und Über uns)
 *
 * Benutzung auf einer Seite: css/laser-cursor.css einbinden und
 *   import { initLaserCursor } from "./modules/laser-cursor.js"; initLaserCursor();
 *
 * Nur mit Maus (pointer: fine) und ohne "Bewegung reduzieren". Auf Touch-Geräten und bei
 * reduzierter Bewegung passiert nichts, der normale Zeiger bleibt.
 * Der Punkt sitzt genau an der Maus, der Ring folgt weich (lerp), der Lichtschein liegt über
 * der ganzen Seite. Über Links, Buttons und dem Regler wird der Ring größer.
 */

/** Elemente, über denen der Ring größer wird. */
export const HOVER_SELECTOR = "a, button, input, select, textarea, label, [data-tilt], .gift-stack";

/**
 * Nächste Position des Rings: ein Stück (factor) auf das Ziel zu.
 * @param {number} current
 * @param {number} target
 * @param {number} [factor=0.18]
 * @returns {number}
 */
export function follow(current, target, factor = 0.18) {
  return current + (target - current) * factor;
}

/**
 * Darf der Laserzeiger laufen?
 * @param {(query: string) => {matches: boolean}} matchMedia
 * @returns {boolean}
 */
export function laserCursorWanted(matchMedia = globalThis.matchMedia?.bind(globalThis)) {
  if (!matchMedia) return false;
  return matchMedia("(pointer: fine)").matches && !matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Baut Punkt, Ring und Lichtschein und verbindet sie mit der Maus. */
export function initLaserCursor({ doc = globalThis.document, win = globalThis.window } = {}) {
  if (!doc || !laserCursorWanted()) return false;
  const root = doc.documentElement;
  const make = (className) => {
    const node = doc.createElement("div");
    node.className = className;
    node.setAttribute("aria-hidden", "true");
    doc.body.append(node);
    return node;
  };
  make("laser-glow");
  const ring = make("laser-ring");
  make("laser-dot");
  root.classList.add("has-laser-cursor");

  let x = -100;
  let y = -100;
  let rx = -100;
  let ry = -100;

  function frame() {
    rx = follow(rx, x);
    ry = follow(ry, y);
    ring.style.setProperty("--rx", `${rx}px`);
    ring.style.setProperty("--ry", `${ry}px`);
    win.requestAnimationFrame(frame);
  }

  doc.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    x = event.clientX;
    y = event.clientY;
    root.style.setProperty("--lx", `${x}px`);
    root.style.setProperty("--ly", `${y}px`);
    root.classList.add("laser-active");
    root.classList.toggle("laser-hover", Boolean(event.target.closest?.(HOVER_SELECTOR)));
  });
  doc.addEventListener("pointerdown", () => root.classList.add("laser-press"));
  doc.addEventListener("pointerup", () => root.classList.remove("laser-press"));
  // Maus verlässt das Fenster: Punkt ausblenden
  doc.addEventListener("mouseleave", () => root.classList.remove("laser-active"));
  doc.documentElement.addEventListener("mouseleave", () => root.classList.remove("laser-active"));

  win.requestAnimationFrame(frame);
  return true;
}
