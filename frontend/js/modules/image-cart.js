/**
 * LaserFlow – image-cart.js (US07 Task 3: Produkt mit eigenem Bild in den Warenkorb)
 *
 * Wird zusätzlich auf bild-hochladen.html eingebunden. bild-hochladen.js (Mario) bleibt
 * unverändert; die beiden Module reden nur über ein Ereignis miteinander:
 *
 *   document → "laserflow:image-ready" mit detail { imageId, productId, variant, priceCent }
 *
 * Es kommt jedes Mal, wenn ein Bild fertig geprüft ist oder der Kunde zwischen
 * "Freigestellt" und "Original" umschaltet (variant steht auch in customer_images.chosen_variant).
 * Für den Warenkorb zählen nur imageId und productId.
 *
 * Ablauf: Ereignis kommt → Button "In den Warenkorb" (#add-image-to-cart) wird sichtbar →
 * Klick → addToCart(productId, 1, imageId) aus cart-drawer.js → Warenkorb-Leiste öffnet sich.
 *
 * Zum Testen ohne Upload in der Browser-Konsole:
 *   document.dispatchEvent(new CustomEvent("laserflow:image-ready",
 *     { detail: { imageId: 1, productId: 4, variant: "original", priceCent: 1290 } }))
 */
import { addToCart, initCartDrawer } from "./cart-drawer.js";

/** Name des Ereignisses, das bild-hochladen.js schickt (Absprache mit Mario, 01.12.2026). */
export const IMAGE_READY_EVENT = "laserflow:image-ready";
/** ID des Buttons in bild-hochladen.html (im Ergebnisbereich ganz unten). */
export const BUTTON_ID = "add-image-to-cart";

/**
 * Liest aus dem Ereignis, was in den Warenkorb soll. Unvollständige Daten → null.
 * @param {*} detail event.detail
 * @returns {{ imageId: number, productId: number } | null}
 */
export function cartSelection(detail) {
  const imageId = Number(detail?.imageId);
  const productId = Number(detail?.productId);
  if (!Number.isInteger(imageId) || imageId <= 0) return null;
  if (!Number.isInteger(productId) || productId <= 0) return null;
  return { imageId, productId };
}

/**
 * Verbindet Button und Ereignis.
 * @param {object} [options] nur für Tests austauschbar
 * @param {Document} [options.doc]
 * @param {Function} [options.add] Standard: addToCart aus cart-drawer.js
 * @returns {{ current: () => ({ imageId: number, productId: number } | null) }}
 */
export function initImageCart({ doc = globalThis.document, add = addToCart } = {}) {
  const button = doc.getElementById(BUTTON_ID);
  let selection = null;
  if (!button) return { current: () => selection };

  doc.addEventListener(IMAGE_READY_EVENT, (event) => {
    selection = cartSelection(event.detail);
    button.hidden = selection === null;
  });

  button.addEventListener("click", async () => {
    if (!selection) return;
    button.disabled = true;
    try {
      await add(selection.productId, 1, selection.imageId);
    } finally {
      button.disabled = false;
    }
  });

  return { current: () => selection };
}

// Im Browser: Warenkorb-Leiste auf dieser Seite aufbauen und Button verbinden.
if (globalThis.document?.getElementById) {
  initCartDrawer();
  initImageCart();
}
