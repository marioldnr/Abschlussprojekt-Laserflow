/**
 * LaserFlow – bestellungen.js (Seite "Meine Bestellungen", US09 Task 2)
 *
 * Ablauf:
 *   1. Warenkorb-Leiste aufbauen (Icon im Kopfbereich).
 *   2. Nicht angemeldet → Anmeldefenster (US03), danach zurück auf diese Seite.
 *   3. Bestellungen über GET /api/orders laden und als Karten zeigen:
 *      Nummer, Datum, Statusleiste, Lieferdatum, Produkte, Summe, Zahlungsart.
 *   4. Keine Bestellungen → Hinweis mit Link zum Katalog.
 *
 * Texte nur über textContent, nie als rohes HTML; die Daten kommen vom Server.
 */
import { initCartDrawer } from "./modules/cart-drawer.js";
import { requireLogin } from "./modules/auth-gate.js";
import { formatPrice } from "./modules/products.js";
import {
  STATUS_STEPS, deliveryText, formatDate, getOrders, invoiceLinks, orderTitle, paymentLabel, stepStates,
} from "./modules/orders.js";
import { UNREACHABLE_MESSAGE } from "./modules/api-client.js";

const MSG_LOGIN = "Bitte melde dich an, um deine Bestellungen zu sehen.";
const PLACEHOLDER_IMAGE = "img/produkte/gravurplatte-platzhalter.svg";

const loading = document.getElementById("orders-loading");
const errorBox = document.getElementById("orders-error");
const empty = document.getElementById("orders-empty");
const list = document.getElementById("order-list");

initCartDrawer();
start();

async function start() {
  if (!(await requireLogin())) {
    showError(MSG_LOGIN);
    return;
  }
  try {
    const orders = await getOrders();
    loading.hidden = true;
    if (orders.length === 0) {
      empty.hidden = false;
      return;
    }
    list.replaceChildren(...orders.map(renderOrder));
  } catch (error) {
    showError(error.status === 401 ? MSG_LOGIN : error.message || UNREACHABLE_MESSAGE);
  }
}

function showError(message) {
  loading.hidden = true;
  errorBox.textContent = message;
  errorBox.hidden = false;
}

/** Kleiner Helfer: Element mit Klasse und Text. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** Eine Bestellung als Karte. */
function renderOrder(order) {
  const card = el("li", "order-card");
  if (order.status_step === 0) card.classList.add("is-cancelled");

  const head = el("div", "order-head");
  const title = el("h2", "order-title", orderTitle(order));
  const date = el("p", "order-date", `bestellt am ${formatDate(order.ordered_at)}`);
  const badge = el("span", "order-status", order.status_label);
  const titleBox = el("div");
  titleBox.append(title, date);
  head.append(titleBox, badge);

  card.append(head);
  if (order.status_step > 0) card.append(renderSteps(order.status_step));
  card.append(el("p", "order-delivery", deliveryText(order)));

  const items = el("ul", "order-items");
  order.items.forEach((item) => items.append(renderItem(item)));
  card.append(items);

  const foot = el("div", "order-foot");
  foot.append(
    el("span", "order-payment", `Zahlungsart: ${paymentLabel(order.payment_method)}`),
    el("strong", "order-total", `Gesamt ${formatPrice(order.total_cent)}`),
  );
  card.append(foot);
  card.append(renderActions(order));
  return card;
}

/** Links unter einer Bestellung: Details (Adressen) und Rechnung als PDF (US09 Task 3). */
function renderActions(order) {
  const actions = el("div", "order-actions");
  const details = el("a", "text-link", "Details ansehen");
  details.href = `bestellung.html?id=${encodeURIComponent(order.id)}`;
  actions.append(details);

  const invoice = invoiceLinks(order);
  if (invoice) {
    const view = el("a", "button button-ghost order-invoice-button", "Rechnung ansehen");
    view.href = invoice.view;
    view.target = "_blank";
    view.rel = "noopener";
    const download = el("a", "button button-ghost order-invoice-button", "PDF herunterladen");
    download.href = invoice.download;
    actions.append(view, download);
  }
  return actions;
}

/** Statusleiste: eingegangen → in Bearbeitung → versendet. */
function renderSteps(step) {
  const bar = el("ol", "order-steps");
  bar.setAttribute("aria-label", `Status: Schritt ${step} von ${STATUS_STEPS.length}`);
  stepStates(step).forEach((state, index) => {
    const li = el("li", `order-step is-${state}`, STATUS_STEPS[index]);
    if (state === "current" || (state === "done" && index + 1 === step)) li.setAttribute("aria-current", "step");
    bar.append(li);
  });
  return bar;
}

/** Eine Position der Bestellung. */
function renderItem(item) {
  const li = el("li", "order-item");
  const image = el("img", "order-item-image");
  image.src = item.image ?? PLACEHOLDER_IMAGE;
  image.alt = item.customer_image_id ? `Dein Motiv für ${item.name}` : "";
  const body = el("div", "order-item-body");
  body.append(
    el("span", "order-item-name", item.name),
    el("span", "order-item-qty", `${item.quantity} × ${formatPrice(item.unit_price_cent)}`),
  );
  li.append(image, body, el("strong", "order-item-sum", formatPrice(item.line_total_cent)));
  return li;
}
