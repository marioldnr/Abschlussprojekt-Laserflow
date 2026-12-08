/**
 * LaserFlow – cart-drawer.js (Warenkorb als Seitenleiste)
 *
 * Wie im Wireframe "Warenkorb ansehen und bearbeiten": Ein Klick auf das
 * Warenkorb-Icon im Kopfbereich öffnet rechts eine Leiste mit allen Artikeln,
 * Menge ändern (− / +), Artikel entfernen und Gesamtbetrag.
 *
 * Seit US07 Task 2 liegt der Warenkorb im Kundenkonto (Backend /api/cart, siehe cart-api.js),
 * nicht mehr im Browser. Er ist damit nach erneuter Anmeldung und auf jedem Gerät derselbe.
 * Ohne Anmeldung gibt es keinen Warenkorb: Ein Klick auf das Icon oder auf
 * "In den Warenkorb" öffnet das Anmeldefenster (US03).
 *
 * Benutzung in einem Seiten-Skript:
 *   import { initCartDrawer, addToCart } from "./modules/cart-drawer.js";
 *   initCartDrawer();            // einmal pro Seite
 *   addToCart(productId, menge); // legt in den Warenkorb und öffnet die Leiste
 *
 * Die Leiste wird per JavaScript erzeugt. Dadurch muss der Kopfbereich in
 * vorlage.html nicht geändert werden. Seiten ohne dieses Modul zeigen am
 * Warenkorb-Icon weiter "0" (siehe docs/module/katalog.md, Bekannte Grenzen).
 */
import { MAX_QUANTITY, STORAGE_KEY } from "./cart.js";
import { EMPTY_CART, addCartItem, getCart, isLoggedOut, minusAction, removeCartItem, setCartQuantity } from "./cart-api.js";
import { requireLogin } from "./auth-gate.js";
import { UNREACHABLE_MESSAGE } from "./api-client.js";
import { formatPrice } from "./products.js";

/** Bild, wenn ein Produkt keins hat. */
const PLACEHOLDER_IMAGE = "img/produkte/gravurplatte-platzhalter.svg";

let cart = EMPTY_CART;
let loggedIn = false;
let drawer;
let overlay;
let lastFocus = null;

/** Baut die Leiste einmal auf und verbindet das Warenkorb-Icon. */
export function initCartDrawer() {
  forgetBrowserCart();

  overlay = document.createElement("div");
  overlay.className = "cart-overlay";
  overlay.addEventListener("click", closeCart);

  drawer = document.createElement("aside");
  drawer.className = "cart-drawer";
  drawer.setAttribute("role", "dialog");
  drawer.setAttribute("aria-modal", "true");
  drawer.setAttribute("aria-labelledby", "cart-title");
  drawer.setAttribute("aria-hidden", "true");
  drawer.innerHTML = `
    <div class="cart-head">
      <h2 id="cart-title">Warenkorb</h2>
      <button class="icon-button" type="button" data-cart-close aria-label="Warenkorb schließen">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
    </div>
    <p class="alert alert-error" data-cart-error role="alert" hidden></p>
    <ul class="cart-list" data-cart-list></ul>
    <div class="cart-empty" data-cart-empty>
      <p>Dein Warenkorb ist noch leer.</p>
      <a href="katalog.html" class="button button-ghost">Zum Katalog</a>
    </div>
    <div class="cart-foot" data-cart-foot>
      <div class="cart-total"><span>Gesamt</span><strong data-cart-total></strong></div>
      <p class="cart-note">inkl. MwSt., zzgl. Versand</p>
      <button class="button button-block" type="button" aria-disabled="true" title="Bestellung abschließen folgt mit US07 Task 4">Zur Kasse</button>
    </div>
  `;

  document.body.append(overlay, drawer);
  drawer.querySelector("[data-cart-close]").addEventListener("click", closeCart);
  drawer.querySelector("[data-cart-list]").addEventListener("click", handleListClick);

  document.querySelectorAll(".header .cart").forEach((link) => {
    link.addEventListener("click", async (event) => {
      event.preventDefault();
      if (!loggedIn) {
        if (!(await requireLogin())) return; // Anmeldefenster ist offen
        await refresh(); // inzwischen angemeldet (z. B. in einem anderen Tab)
      }
      openCart();
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer.classList.contains("is-open")) closeCart();
  });

  // Zurück auf die Seite (anderer Tab, anderes Gerät): Warenkorb neu vom Server holen
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refresh();
  });

  render();
  refresh();
}

/** Holt den Warenkorb vom Server. Nicht angemeldet → leerer Warenkorb ohne Fehlermeldung. */
async function refresh() {
  try {
    cart = await getCart();
    loggedIn = true;
    showError(null);
  } catch (error) {
    cart = EMPTY_CART;
    loggedIn = false;
    if (!isLoggedOut(error)) showError(UNREACHABLE_MESSAGE);
  }
  render();
}

/**
 * Führt eine Änderung am Server aus und zeigt danach den neuen Warenkorb.
 * Bei einem Fehler bleibt der alte Stand stehen und die Meldung des Servers erscheint.
 * @param {() => Promise<object|null>} change liefert den neuen Warenkorb (oder null → neu laden)
 * @returns {Promise<boolean>} true, wenn es geklappt hat
 */
async function apply(change) {
  try {
    const next = await change();
    if (next) {
      cart = next;
      loggedIn = true;
      render();
    } else {
      await refresh();
    }
    showError(null);
    return true;
  } catch (error) {
    if (isLoggedOut(error)) {
      loggedIn = false;
      cart = EMPTY_CART;
      render();
      requireLogin();
    } else {
      showError(error.message || UNREACHABLE_MESSAGE);
    }
    return false;
  }
}

/** Zeigt eine Fehlermeldung oben in der Leiste (null blendet sie aus). */
function showError(message) {
  const box = drawer.querySelector("[data-cart-error]");
  box.textContent = message ?? "";
  box.hidden = !message;
}

/**
 * Alter Warenkorb aus der Zeit vor US07 (im Browser gespeichert) wird einmal gelöscht.
 * Er wird nicht übernommen (Entscheidung 01.12.2026: Warenkorb nur mit Anmeldung).
 */
function forgetBrowserCart() {
  try {
    globalThis.localStorage?.removeItem(STORAGE_KEY);
  } catch {
    // privater Modus o. Ä.: nichts zu löschen
  }
}

/**
 * Legt ein Produkt in den Warenkorb des Kontos und öffnet die Leiste.
 * Nicht angemeldet → Anmeldefenster, danach geht es auf dieser Seite weiter.
 * @param {number} productId
 * @param {number} [quantity=1]
 * @param {number|null} [customerImageId] eigenes Bild des Kunden (nur Produkte mit Kundenbild).
 *   Ohne diese ID lehnt das Backend solche Produkte ab (422), deshalb wird sie mitgeschickt.
 * @returns {Promise<boolean>} true, wenn das Produkt im Warenkorb liegt
 */
export async function addToCart(productId, quantity = 1, customerImageId = null) {
  if (!loggedIn && !(await requireLogin())) return false;
  const ok = await apply(() => addCartItem(productId, quantity, { customerImageId }));
  openCart();
  if (ok) bumpIcon();
  return ok;
}

/** Öffnet die Leiste und setzt den Fokus hinein (Tastaturbedienung). */
export function openCart() {
  lastFocus = document.activeElement;
  overlay.classList.add("is-open");
  drawer.classList.add("is-open");
  drawer.setAttribute("aria-hidden", "false");
  document.body.classList.add("cart-is-open");
  drawer.querySelector("[data-cart-close]").focus();
}

/** Schließt die Leiste und gibt den Fokus zurück. */
export function closeCart() {
  overlay.classList.remove("is-open");
  drawer.classList.remove("is-open");
  drawer.setAttribute("aria-hidden", "true");
  document.body.classList.remove("cart-is-open");
  if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
}

/** Klicks auf −, + und Entfernen (ein Listener für die ganze Liste). */
function handleListClick(event) {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const itemId = Number(button.closest("[data-item-id]").dataset.itemId);
  const item = cart.items.find((entry) => entry.id === itemId);
  if (!item) return;

  if (button.dataset.action === "plus") apply(() => setCartQuantity(item.id, item.quantity + 1));
  if (button.dataset.action === "remove") apply(() => removeCartItem(item.id));
  if (button.dataset.action === "minus") {
    const step = minusAction(item);
    apply(() => (step.action === "remove" ? removeCartItem(item.id) : setCartQuantity(item.id, step.quantity)));
  }
}

/** Zeichnet Liste, Summe und die Zahl am Icon neu. */
function render() {
  const list = drawer.querySelector("[data-cart-list]");
  list.replaceChildren(...cart.items.map(renderItem));

  const isEmpty = cart.items.length === 0;
  drawer.querySelector("[data-cart-empty]").hidden = !isEmpty;
  drawer.querySelector("[data-cart-foot]").hidden = isEmpty;
  drawer.querySelector("[data-cart-total]").textContent = formatPrice(cart.total_cent);

  const count = cart.item_count;
  document.querySelectorAll(".header .cart-count").forEach((badge) => {
    badge.textContent = String(count);
  });
  document.querySelectorAll(".header .cart").forEach((link) => {
    link.setAttribute("aria-label", `Warenkorb, ${count} Artikel`);
  });
}

/**
 * Eine Zeile im Warenkorb. Texte per textContent, nie per innerHTML,
 * damit später Daten aus dem Backend nicht als HTML ausgeführt werden.
 */
function renderItem(item) {
  const li = document.createElement("li");
  li.className = "cart-item";
  li.dataset.itemId = String(item.id);
  li.innerHTML = `
    <a class="cart-item-image"><img alt=""></a>
    <div class="cart-item-body">
      <a class="cart-item-name"></a>
      <span class="cart-item-price"></span>
      <div class="cart-item-actions">
        <div class="qty qty-small">
          <button type="button" data-action="minus" aria-label="Menge verringern">−</button>
          <span class="qty-value" aria-live="polite"></span>
          <button type="button" data-action="plus" aria-label="Menge erhöhen">+</button>
        </div>
        <button type="button" class="cart-item-remove" data-action="remove">Entfernen</button>
      </div>
    </div>
    <strong class="cart-item-sum"></strong>
  `;
  const href = `produkt.html?id=${item.product_id}`;
  li.querySelector(".cart-item-image").href = href;
  li.querySelector("img").src = item.image ?? PLACEHOLDER_IMAGE;
  li.querySelector(".cart-item-name").href = href;
  li.querySelector(".cart-item-name").textContent = item.name;
  li.querySelector(".cart-item-price").textContent = item.is_available
    ? `${formatPrice(item.price_cent)} / Stück`
    : "Zurzeit nicht verfügbar – bitte entfernen";
  li.querySelector(".qty-value").textContent = String(item.quantity);
  li.querySelector(".cart-item-sum").textContent = formatPrice(item.line_total_cent);
  li.querySelector('[data-action="plus"]').disabled = item.quantity >= MAX_QUANTITY || !item.is_available;
  return li;
}

/** Kurzes "Hüpfen" des Warenkorb-Icons als Rückmeldung. */
function bumpIcon() {
  document.querySelectorAll(".header .cart").forEach((link) => {
    link.classList.remove("is-bumped");
    void link.offsetWidth; // Animation neu starten
    link.classList.add("is-bumped");
  });
}
