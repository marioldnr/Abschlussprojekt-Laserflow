/**
 * LaserFlow – kasse.js (Seite „Bestellung abschließen“, US07 Task 4 und 5)
 *
 * Ablauf:
 *   1. Nur mit Anmeldung (sonst Anmeldefenster aus US03, danach zurück auf die Kasse).
 *   2. Lieferadresse aus „Mein Konto“ (GET /api/account) vorausfüllen, Artikel und
 *      Gesamtbetrag aus dem Warenkorb (GET /api/cart) anzeigen.
 *   3. Beim Absenden: Felder prüfen (Meldungen unter den Feldern). Bei PayPal erst das
 *      simulierte Bezahlfenster, bei Banküberweisung direkt weiter.
 *   4. POST /api/orders speichert die Bestellung und leert den Warenkorb.
 *      Danach Weiterleitung auf die Bestellbestätigung (bestellung.html?id=…&neu=1).
 *
 * Hinweis zur Zahlungsart: readValues() und enableLiveValidation() aus form.js können
 * keine Radio-Knöpfe (readValues liest immer den letzten Knopf). Die Zahlungsart wird
 * deshalb hier separat gelesen und angezeigt.
 */
import { getAccount } from "./modules/account-api.js";
import { requireLogin } from "./modules/auth-gate.js";
import { getCart, isLoggedOut } from "./modules/cart-api.js";
import { initCartDrawer, openCart } from "./modules/cart-drawer.js";
import { enableLiveValidation, focusFirstError, readValues, setBusy, setFieldError, showAlert, showErrors } from "./modules/form.js";
import {
  buildOrderPayload, checkoutSchema, hasUnavailableItems, orderFieldErrors,
  placeOrder, prefillFromAccount,
} from "./modules/order-api.js";
import { formatPrice } from "./modules/products.js";
import { validateAll } from "./modules/validation.js";

/** Bild, wenn ein Produkt keins hat (wie in der Warenkorb-Leiste). */
const PLACEHOLDER_IMAGE = "img/produkte/gravurplatte-platzhalter.svg";

const form = document.getElementById("checkout-form");
const state = document.getElementById("checkout-state");
const billingSame = document.getElementById("billing_same");
const billingFields = document.getElementById("billing-fields");
const paymentOptions = document.getElementById("payment-options");
const paymentError = document.getElementById("payment_method-error");
const submitButton = document.getElementById("submit-order");
const paypalDialog = document.getElementById("paypal-dialog");

let cart = null;

initCartDrawer();
start();

/** Prüft die Anmeldung, lädt Konto und Warenkorb und zeigt das Formular. */
async function start() {
  if (!(await requireLogin("kasse.html"))) {
    showState("Bitte melde dich an, um deine Bestellung abzuschließen.", { href: "anmelden.html?weiter=kasse.html", label: "Anmelden" });
    return;
  }
  try {
    const [account, loadedCart] = await Promise.all([getAccount(), getCart()]);
    cart = loadedCart;
    fillForm(prefillFromAccount(account));
  } catch (error) {
    if (isLoggedOut(error)) {
      requireLogin("kasse.html");
      return;
    }
    showState(error.message);
    return;
  }
  if (cart.items.length === 0) {
    showState("Dein Warenkorb ist leer. Such dir zuerst etwas aus.", { href: "katalog.html", label: "Zum Katalog" });
    return;
  }
  state.hidden = true;
  form.hidden = false;
  renderSummary();
}

/** Zeigt statt des Formulars einen Hinweis (optional mit Button). */
function showState(message, link = null) {
  form.hidden = true;
  state.hidden = false;
  state.replaceChildren();
  const text = document.createElement("p");
  text.textContent = message;
  state.append(text);
  if (link) {
    const anchor = document.createElement("a");
    anchor.className = "button";
    anchor.href = link.href;
    anchor.textContent = link.label;
    state.append(anchor);
  }
}

/** Trägt Werte in die Formularfelder ein. */
function fillForm(values) {
  for (const [name, value] of Object.entries(values)) {
    const input = form.elements.namedItem(name);
    if (input) input.value = value;
  }
}

/* ---------- Zusammenfassung rechts ---------- */

function renderSummary() {
  const list = document.getElementById("summary-items");
  list.replaceChildren(...cart.items.map(renderSummaryItem));
  document.getElementById("summary-count").textContent = String(cart.item_count);
  document.getElementById("summary-total").textContent = formatPrice(cart.total_cent);
  document.getElementById("paypal-amount").textContent = formatPrice(cart.total_cent);

  const blocked = hasUnavailableItems(cart);
  document.getElementById("summary-unavailable").hidden = !blocked;
  submitButton.disabled = blocked;
}

/** Eine Zeile der Zusammenfassung. Texte nur per textContent. */
function renderSummaryItem(item) {
  const li = document.createElement("li");
  li.className = `summary-item${item.is_available ? "" : " is-unavailable"}`;
  li.innerHTML = `
    <img class="summary-item-image" alt="">
    <div class="summary-item-body">
      <span class="summary-item-name"></span>
      <span class="summary-item-meta"></span>
    </div>
    <strong class="summary-item-sum"></strong>
  `;
  li.querySelector("img").src = item.image || PLACEHOLDER_IMAGE;
  li.querySelector(".summary-item-name").textContent = item.name;
  li.querySelector(".summary-item-meta").textContent = item.is_available
    ? `${item.quantity} × ${formatPrice(item.price_cent)}`
    : "nicht mehr bestellbar";
  li.querySelector(".summary-item-sum").textContent = formatPrice(item.line_total_cent);
  return li;
}

/** Nach Änderungen in der Warenkorb-Leiste die Zusammenfassung neu laden. */
async function reloadCart() {
  try {
    cart = await getCart();
  } catch {
    return; // alte Anzeige bleibt; der Server prüft beim Bestellen ohnehin
  }
  if (cart.items.length === 0) {
    showState("Dein Warenkorb ist leer. Such dir zuerst etwas aus.", { href: "katalog.html", label: "Zum Katalog" });
    return;
  }
  renderSummary();
}

document.querySelectorAll("[data-open-cart]").forEach((button) => button.addEventListener("click", openCart));

// Wird die Warenkorb-Leiste geschlossen, kann sich der Warenkorb geändert haben.
// (cart-drawer.js setzt dabei aria-hidden="true" an der Leiste.)
const drawer = document.querySelector(".cart-drawer");
if (drawer) {
  new MutationObserver(() => {
    if (drawer.getAttribute("aria-hidden") === "true" && cart) reloadCart();
  }).observe(drawer, { attributeFilter: ["aria-hidden"] });
}

/* ---------- Rechnungsadresse ein- und ausblenden ---------- */

billingSame.addEventListener("change", () => {
  billingFields.hidden = billingSame.checked;
  if (billingSame.checked) {
    // ausgeblendete Felder sollen keine alten Fehlermeldungen behalten
    for (const name of Object.keys(checkoutSchema(false))) {
      if (name.startsWith("bill_")) setFieldError(form, name, null);
    }
  } else {
    form.elements.namedItem("bill_first_name").focus();
  }
});

/* ---------- Zahlungsart ---------- */

function selectedPayment() {
  return form.querySelector('input[name="payment_method"]:checked')?.value ?? "";
}

function showPaymentError(message) {
  paymentError.textContent = message ?? "";
  paymentError.hidden = !message;
  paymentOptions.classList.toggle("has-error", Boolean(message));
}

paymentOptions.addEventListener("change", () => showPaymentError(null));

/* ---------- Prüfen und absenden ---------- */

/** Schema ohne Zahlungsart (die wird separat angezeigt, siehe Dateikopf). */
function fieldSchema(withBilling) {
  const schema = checkoutSchema(!withBilling);
  delete schema.payment_method;
  return schema;
}

enableLiveValidation(form, fieldSchema(true));

/**
 * Zeigt Fehler an. Rückgabe true, wenn es Fehler gibt.
 * @param {Record<string, string>} errors
 */
function showAllErrors(errors) {
  showErrors(form, errors, fieldSchema(!billingSame.checked));
  showPaymentError(errors.payment_method ?? null);
  const hasErrors = Object.keys(errors).length > 0;
  if (hasErrors) {
    showAlert(form, "Bitte prüfe die markierten Angaben.");
    if (form.querySelector('[aria-invalid="true"]')) {
      focusFirstError(form);
    } else {
      form.querySelector('input[name="payment_method"]').focus();
    }
  }
  return hasErrors;
}

/** Öffnet das simulierte PayPal-Fenster. true = „Jetzt bezahlen“, false = abgebrochen. */
function payWithPaypal() {
  return new Promise((resolve) => {
    const confirm = document.getElementById("paypal-confirm");
    const cancel = document.getElementById("paypal-cancel");
    const finish = (paid) => {
      confirm.removeEventListener("click", onConfirm);
      cancel.removeEventListener("click", onCancel);
      paypalDialog.removeEventListener("cancel", onCancel);
      if (paypalDialog.open) paypalDialog.close();
      resolve(paid);
    };
    const onConfirm = () => finish(true);
    const onCancel = (event) => { event?.preventDefault?.(); finish(false); };
    confirm.addEventListener("click", onConfirm);
    cancel.addEventListener("click", onCancel);
    paypalDialog.addEventListener("cancel", onCancel); // Escape-Taste
    paypalDialog.showModal();
    confirm.focus();
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showAlert(form, null);

  const values = { ...readValues(form), payment_method: selectedPayment() };
  const errors = validateAll(values, checkoutSchema(values.billing_same));
  if (showAllErrors(errors)) return;

  if (values.payment_method === "paypal" && !(await payWithPaypal())) {
    showAlert(form, "Die Zahlung wurde abgebrochen. Deine Bestellung ist noch nicht abgeschlossen.", "info");
    return;
  }

  setBusy(form, true);
  try {
    const order = await placeOrder(buildOrderPayload(values));
    window.location.href = `bestellung.html?id=${encodeURIComponent(order.id)}&neu=1`;
  } catch (error) {
    setBusy(form, false);
    if (isLoggedOut(error)) {
      requireLogin("kasse.html");
    } else if (error.status === 422) {
      const fieldErrors = orderFieldErrors(error);
      if (Object.keys(fieldErrors).length > 0) {
        showAllErrors(fieldErrors);
      } else {
        showAlert(form, error.message);
      }
    } else {
      // z. B. 409: Warenkorb leer oder Artikel nicht mehr bestellbar
      showAlert(form, error.message);
      await reloadCart();
    }
  }
});
