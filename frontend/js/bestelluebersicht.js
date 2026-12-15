/**
 * LaserFlow – bestelluebersicht.js (Seite "Bestellübersicht", nur Mitarbeiter und Admins, US11)
 *
 * 1. Lädt die Bestellungen (GET /api/employee/orders?status=…). 401/403 → Hinweis statt Liste.
 * 2. Filter: Offen (Standard), Versendet, Storniert, Alle.
 * 3. Pro Kunde eine Gruppe mit Anzahl; jede Bestellung ist ein <details> zum Auffächern
 *    mit Artikeln, Adresse, Zahlung und Produktionsdateien (Download, sobald US08 sie erzeugt).
 * Alle Texte aus der Datenbank kommen per textContent auf die Seite, nie als HTML.
 */
import {
  OVERVIEW_FILTERS, addressLines, formatDateTime, getOverview, orderCountLabel, orderStatusClass, productionState,
  summaryText,
} from "./modules/order-overview-api.js";
import { accessMessage } from "./modules/customer-api.js";
import { formatDate } from "./modules/orders.js";
import { formatPrice } from "./modules/products.js";

const panel = document.getElementById("overview-panel");
const access = document.getElementById("overview-access");
const filterBox = document.getElementById("overview-filters");
const groupsBox = document.getElementById("overview-groups");
const empty = document.getElementById("overview-empty");
const summary = document.getElementById("overview-summary");

let status = "open";

/** Kleines Element mit Klasse und Text. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFilters(counts) {
  filterBox.replaceChildren(
    ...OVERVIEW_FILTERS.map((filter) => {
      const button = el("button", "overview-filter");
      button.type = "button";
      button.setAttribute("aria-pressed", String(filter.value === status));
      button.append(filter.label, el("span", "overview-filter-count", String(counts?.[filter.count] ?? 0)));
      button.addEventListener("click", () => {
        status = filter.value;
        load();
      });
      return button;
    }),
  );
}

function downloadLink(href, text) {
  const link = el("a", "button button-ghost overview-download", text);
  link.href = href;
  link.setAttribute("download", "");
  return link;
}

function itemsBlock(order) {
  const block = el("div", "overview-block");
  block.append(el("h3", "overview-block-title", "Artikel"));
  const list = el("ul", "overview-items");
  for (const item of order.items) {
    const li = el("li", "overview-item");
    if (item.image_url) {
      const link = el("a", "overview-thumb");
      link.href = item.image_url;
      link.target = "_blank";
      link.rel = "noopener";
      link.title = "Kundenbild in voller Größe öffnen";
      const img = el("img");
      img.src = item.image_url;
      img.alt = `Kundenbild für ${item.name}`;
      img.loading = "lazy";
      link.append(img);
      li.append(link);
    } else {
      li.append(el("span", "overview-thumb is-empty", "–"));
    }
    const text = el("div", "overview-item-text");
    text.append(el("strong", "", item.name));
    text.append(el("span", "", `${item.quantity} × ${formatPrice(item.unit_price_cent)}${item.image_url ? " · mit Kundenbild" : ""}`));
    li.append(text, el("span", "overview-item-total", formatPrice(item.line_total_cent)));
    list.append(li);
  }
  block.append(list);
  const total = el("p", "overview-total");
  total.append("Gesamt ", el("strong", "", formatPrice(order.total_cent)));
  block.append(total);
  return block;
}

function addressBlock(order) {
  const block = el("div", "overview-block");
  if (order.address_hidden) {
    block.append(el("h3", "overview-block-title", "Lieferadresse"));
    block.append(el("p", "overview-muted", "Nicht mehr angezeigt: Konto gelöscht und Bestellung abgeschlossen."));
    return block;
  }
  block.append(el("h3", "overview-block-title", "Lieferadresse"));
  const ship = el("address", "overview-address");
  addressLines(order.shipping).forEach((line, index) => {
    if (index) ship.append(document.createElement("br"));
    ship.append(line);
  });
  block.append(ship);
  block.append(el("h3", "overview-block-title", "Rechnungsadresse"));
  if (order.billing_same_as_shipping) {
    block.append(el("p", "overview-muted", "wie Lieferadresse"));
  } else {
    const bill = el("address", "overview-address");
    addressLines(order.billing).forEach((line, index) => {
      if (index) bill.append(document.createElement("br"));
      bill.append(line);
    });
    block.append(bill);
  }
  const facts = el("dl", "overview-facts");
  facts.append(el("dt", "", "Zahlung"), el("dd", "", order.payment_label));
  facts.append(el("dt", "", "Lieferung bis"), el("dd", "", order.expected_delivery ? formatDate(order.expected_delivery) : "–"));
  block.append(facts);
  return block;
}

function productionBlock(order) {
  const state = productionState(order.production);
  const block = el("div", "overview-block");
  block.append(el("h3", "overview-block-title", "Produktion"));
  block.append(el("p", "overview-production-status", state.label));
  const actions = el("div", "overview-downloads");
  for (const file of state.files) actions.append(downloadLink(file.url, `Datei ${file.label}`));
  if (state.packageUrl) actions.append(downloadLink(state.packageUrl, "Produktionspaket"));
  if (actions.childElementCount) block.append(actions);
  if (state.hint) block.append(el("p", "overview-muted", state.hint));
  return block;
}

function orderDetails(order) {
  const details = el("details", "overview-order");
  const head = el("summary", "overview-order-head");
  head.append(
    el("span", "overview-order-number", order.order_number),
    el("span", "overview-order-date", formatDateTime(order.ordered_at)),
    el("span", `overview-badge ${orderStatusClass(order.status)}`, order.status_label),
    el("span", "overview-order-count", order.item_count === 1 ? "1 Artikel" : `${order.item_count} Artikel`),
    el("span", "overview-order-sum", formatPrice(order.total_cent)),
  );
  const body = el("div", "overview-order-body");
  body.append(itemsBlock(order), addressBlock(order), productionBlock(order));
  details.append(head, body);
  return details;
}

function renderGroups(groups) {
  groupsBox.replaceChildren(
    ...groups.map((group) => {
      const section = el("section", `overview-group${group.account_deleted ? " is-deleted" : ""}`);
      const head = el("header", "overview-group-head");
      const title = el("div", "overview-group-title");
      title.append(el("h2", "", group.name));
      title.append(el("span", "overview-customer-number", group.customer_number));
      if (group.account_deleted) title.append(el("span", "overview-badge is-cancelled", "Konto gelöscht"));
      head.append(title, el("span", "overview-group-count", orderCountLabel(group.order_count)));
      section.append(head, ...group.orders.map(orderDetails));
      return section;
    }),
  );
  empty.hidden = groups.length > 0;
  summary.textContent = groups.length ? `${summaryText(groups)} · älteste zuerst` : "";
}

async function load() {
  try {
    const data = await getOverview(status);
    access.hidden = true;
    panel.hidden = false;
    renderFilters(data.counts);
    renderGroups(data.groups);
  } catch (error) {
    panel.hidden = true;
    access.textContent = accessMessage(error).replace("Kundenliste", "Bestellübersicht");
    if (error.status === 401) {
      const link = el("a", "text-link", " Zur Anmeldung");
      link.href = "anmelden.html?weiter=bestelluebersicht.html";
      access.append(link);
    }
    access.hidden = false;
  }
}

load();
