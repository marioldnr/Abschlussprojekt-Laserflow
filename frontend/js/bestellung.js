/**
 * LaserFlow – bestellung.js (Bestellbestätigung, US07 Task 5)
 *
 * Aufruf: bestellung.html?id=<Bestellnummer intern>[&neu=1]
 * „neu=1“ setzt die Kasse direkt nach dem Bestellen; dann steht oben „Danke für deine Bestellung!“.
 * Die Seite lässt sich später erneut öffnen (gleiche Daten, aus GET /api/orders/{id}).
 * Fremde oder unbekannte Bestellungen: Hinweis statt Daten (Backend antwortet 404).
 */
import { requireLogin } from "./modules/auth-gate.js";
import { isLoggedOut } from "./modules/cart-api.js";
import { initCartDrawer } from "./modules/cart-drawer.js";
import { addressName, formatDeliveryDate, getOrder, invoiceUrl } from "./modules/order-api.js";
import { formatPrice } from "./modules/products.js";

const PLACEHOLDER_IMAGE = "img/produkte/gravurplatte-platzhalter.svg";

const params = new URLSearchParams(window.location.search);
const orderId = params.get("id");
const isNew = params.get("neu") === "1";
const state = document.getElementById("order-state");
const view = document.getElementById("order-view");

initCartDrawer(); // aktualisiert auch die Zahl am Warenkorb-Icon (jetzt 0)
start();

async function start() {
  if (!orderId) {
    showState("Es wurde keine Bestellung angegeben.");
    return;
  }
  try {
    showOrder(await getOrder(orderId));
  } catch (error) {
    if (isLoggedOut(error)) {
      showState("Bitte melde dich an, um deine Bestellung zu sehen.");
      requireLogin();
    } else {
      showState(error.message);
    }
  }
}

function showState(message) {
  view.hidden = true;
  state.hidden = false;
  state.replaceChildren();
  const text = document.createElement("p");
  text.textContent = message;
  const link = document.createElement("a");
  link.className = "button button-ghost";
  link.href = "katalog.html";
  link.textContent = "Zum Katalog";
  state.append(text, link);
}

/** Füllt die Seite. Alle Texte per textContent. */
function showOrder(order) {
  const set = (id, text) => { document.getElementById(id).textContent = text; };

  document.title = `Bestellung ${order.order_number} – LaserFlow`;
  set("order-eyebrow", isNew ? "Bestellung eingegangen" : "Bestellung");
  set("order-title", isNew ? "Danke für deine Bestellung!" : `Bestellung vom ${new Date(order.ordered_at).toLocaleDateString("de-DE")}`);
  set("order-number", order.order_number);
  set("order-status", order.status_label);
  set("order-delivery", formatDeliveryDate(order.expected_delivery));
  set("order-total", formatPrice(order.total_cent));

  fillAddress("order-shipping", order.shipping);
  if (order.billing_same_as_shipping) {
    set("order-billing", "wie Lieferadresse");
  } else {
    fillAddress("order-billing", order.billing);
  }

  if (order.payment_method === "bank_transfer") {
    set("order-payment", "Banküberweisung – bitte überweise den Betrag mit den Daten oben.");
    set("transfer-amount", formatPrice(order.total_cent));
    set("transfer-reference", order.order_number);
    document.getElementById("order-transfer").hidden = false;
  } else {
    set("order-payment", `${order.payment_label} – bezahlt (Simulation)`);
  }

  // Rechnung (US09): Nummer RE-… passt zur Bestellnummer LF-…
  set("invoice-number", order.order_number.replace(/^LF-/, "RE-"));
  document.getElementById("invoice-view").href = invoiceUrl(order.id);
  document.getElementById("invoice-download").href = invoiceUrl(order.id, { download: true });

  const list = document.getElementById("order-items");
  list.replaceChildren(...order.items.map(renderItem));

  state.hidden = true;
  view.hidden = false;
}

function fillAddress(id, address) {
  const element = document.getElementById(id);
  const lines = [
    addressName(address), // mit Anrede, z. B. "Frau Anna Muster"
    address.street,
    `${address.postal_code} ${address.city}`,
    address.country,
  ];
  element.replaceChildren(...lines.flatMap((line, index) => (index ? [document.createElement("br"), line] : [line])));
}

function renderItem(item) {
  const li = document.createElement("li");
  li.className = "summary-item";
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
  li.querySelector(".summary-item-meta").textContent = `${item.quantity} × ${formatPrice(item.unit_price_cent)}`;
  li.querySelector(".summary-item-sum").textContent = formatPrice(item.line_total_cent);
  return li;
}
