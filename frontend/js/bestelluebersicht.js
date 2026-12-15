/**
 * LaserFlow – bestelluebersicht.js (Seite "Bestellübersicht", nur Mitarbeiter und Admins, US11)
 *
 * 1. Lädt die Bestellungen (GET /api/employee/orders?status=…). 401/403 → Hinweis statt Liste.
 * 2. Filter: Offen (Standard), Versendet, Storniert, Alle.
 * 3. Pro Kunde eine Gruppe mit Anzahl; jede Bestellung ist ein <details> zum Auffächern
 *    mit Artikeln, Adresse, Zahlung und Produktionsdateien (Download, sobald US08 sie erzeugt).
 * 4. US12: Status ändern (nur vorwärts) oder stornieren (mit Rückfrage). Bei "in Bearbeitung",
 *    "versendet" und "storniert" bekommt der Kunde eine E-Mail; die Antwort sagt, ob sie wirklich rausging.
 * Alle Texte aus der Datenbank kommen per textContent auf die Seite, nie als HTML.
 */
import {
  MAX_REASON_LENGTH, OVERVIEW_FILTERS, addressLines, changeStatus, formatDateTime, getOverview, orderCountLabel, orderStatusClass,
  productionState, statusButtonText, summaryText,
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

/** Rückfrage vor dem Stornieren (lässt sich nicht rückgängig machen). */
function cancelConfirm(order, option, block, cancelButton) {
  const box = el("div", "overview-cancel-confirm");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", "Stornieren bestätigen");
  box.append(el("p", "", `${order.order_number} wirklich stornieren? Der Kunde bekommt eine E-Mail. Das lässt sich nicht rückgängig machen.`));
  // Optionaler Grund, steht in der E-Mail an den Kunden
  const reasonId = `cancel-reason-${order.id}`;
  const label = el("label", "overview-cancel-label", "Grund für die Stornierung (optional, steht in der E-Mail an den Kunden)");
  label.htmlFor = reasonId;
  const reason = el("textarea", "input overview-cancel-reason");
  reason.id = reasonId;
  reason.rows = 2;
  reason.maxLength = MAX_REASON_LENGTH;
  reason.placeholder = "z. B. Das gewünschte Holz ist leider nicht mehr lieferbar.";
  box.append(label, reason);
  const yes = el("button", "button overview-status-button overview-cancel-yes", "Ja, stornieren");
  yes.type = "button";
  yes.addEventListener("click", () => saveStatus(order, option, block, reason.value));
  const no = el("button", "button button-ghost overview-status-button", "Abbrechen");
  no.type = "button";
  no.addEventListener("click", () => {
    box.remove();
    cancelButton.hidden = false;
    cancelButton.focus();
  });
  box.append(yes, no);
  cancelButton.hidden = true;
  cancelButton.after(box);
  reason.focus();
}

/** US12: Knöpfe für die nächsten Status und zum Stornieren, Meldung nach dem Speichern. */
function statusBlock(order, message) {
  const block = el("div", "overview-status");
  block.append(el("h3", "overview-block-title", "Status ändern"));
  if (!order.next_statuses.length) {
    block.append(el("p", "overview-muted", "Diese Bestellung ist abgeschlossen."));
  } else {
    const actions = el("div", "overview-status-actions");
    const forward = order.next_statuses.filter((option) => option.value !== "cancelled");
    const cancel = order.next_statuses.find((option) => option.value === "cancelled");
    forward.forEach((option, index) => {
      const button = el("button", `button${index ? " button-ghost" : ""} overview-status-button`, statusButtonText(option));
      button.type = "button";
      button.addEventListener("click", () => saveStatus(order, option, block));
      actions.append(button);
    });
    block.append(actions);
    if (cancel) {
      const cancelButton = el("button", "overview-cancel-button", "Bestellung stornieren");
      cancelButton.type = "button";
      cancelButton.addEventListener("click", () => cancelConfirm(order, cancel, block, cancelButton));
      block.append(cancelButton);
    }
  }
  const note = el("p", "overview-status-message");
  note.setAttribute("role", "status");
  if (message) {
    note.textContent = message.text;
    note.classList.add(message.ok ? "is-ok" : "is-error");
  }
  block.append(note);
  return block;
}

async function saveStatus(order, option, block, reason) {
  const buttons = block.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const result = await changeStatus(order.id, option.value, reason);
    const current = block.closest("details");
    const replacement = orderDetails(result.order, { text: result.message, ok: result.mail !== "not_sent" });
    replacement.open = true;
    current.replaceWith(replacement);
  } catch (error) {
    buttons.forEach((button) => { button.disabled = false; });
    const note = block.querySelector(".overview-status-message");
    note.textContent = error.message || "Der Status konnte nicht gespeichert werden.";
    note.className = "overview-status-message is-error";
  }
}

function orderDetails(order, message) {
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
  body.append(statusBlock(order, message), itemsBlock(order), addressBlock(order), productionBlock(order));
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
      section.append(head, ...group.orders.map((order) => orderDetails(order)));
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
