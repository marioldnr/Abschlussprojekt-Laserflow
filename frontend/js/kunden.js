/**
 * LaserFlow – kunden.js (Seite "Kunden", nur für Mitarbeiter und Admins, USxx)
 *
 * 1. Lädt die Liste (GET /api/employee/customers). 401/403 → Hinweis statt Liste.
 * 2. Suche (mit kurzer Verzögerung beim Tippen) und Statusfilter laden die Liste neu.
 * 3. Klick auf eine Zeile (oder Enter auf dem Namen) öffnet die Stammdaten im Dialog.
 * Alle Texte aus der Datenbank kommen per textContent auf die Seite, nie als HTML.
 */
import { STATUS_FILTERS, accessMessage, detailRows, getCustomer, getCustomers, statusClass } from "./modules/customer-api.js";
import { formatDate } from "./modules/orders.js";
import { formatPrice } from "./modules/products.js";

const panel = document.getElementById("customers-panel");
const access = document.getElementById("customers-access");
const searchInput = document.getElementById("customer-search");
const filterBox = document.getElementById("customer-filters");
const rows = document.getElementById("customer-rows");
const empty = document.getElementById("customers-empty");
const result = document.getElementById("customers-result");
const dialog = document.getElementById("customer-dialog");

let status = "";
let loadNumber = 0; // nur die neueste Antwort anzeigen, falls beim Tippen mehrere unterwegs sind

function cell(text, { className, label } = {}) {
  const td = document.createElement("td");
  if (className) td.className = className;
  if (label) td.dataset.label = label;
  if (text instanceof Node) td.append(text);
  else td.textContent = text ?? "–";
  return td;
}

function badge(customer) {
  const span = document.createElement("span");
  span.className = `customer-badge ${statusClass(customer.status)}`;
  span.textContent = customer.status_label;
  return span;
}

function renderFilters(counts) {
  filterBox.replaceChildren(
    ...STATUS_FILTERS.map((filter) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "customers-filter";
      button.setAttribute("aria-pressed", String(filter.value === status));
      const count = document.createElement("span");
      count.className = "customers-filter-count";
      count.textContent = String(counts?.[filter.count] ?? 0);
      button.append(filter.label, count);
      button.addEventListener("click", () => {
        status = filter.value;
        load();
      });
      return button;
    }),
  );
}

function renderRows(customers) {
  rows.replaceChildren(
    ...customers.map((customer) => {
      const tr = document.createElement("tr");
      const open = document.createElement("button");
      open.type = "button";
      open.className = `customer-open${customer.status === "deleted" ? " customer-deleted-name" : ""}`;
      open.textContent = customer.name;
      open.addEventListener("click", (event) => {
        event.stopPropagation();
        openCustomer(customer.id);
      });
      const place = [customer.postal_code, customer.city].filter(Boolean).join(" ");
      tr.append(
        cell(customer.customer_number, { className: "customer-number" }),
        cell(open),
        cell(customer.email, { label: "E-Mail" }),
        cell(place || "–", { className: "is-nowrap", label: "Ort" }),
        cell(formatDate(customer.created_at), { className: "is-nowrap", label: "Kunde seit" }),
        cell(String(customer.order_count), { className: "is-number", label: "Bestellungen" }),
        cell(badge(customer)),
      );
      tr.addEventListener("click", () => openCustomer(customer.id));
      return tr;
    }),
  );
  empty.hidden = customers.length > 0;
  result.textContent = customers.length === 1 ? "1 Kunde" : `${customers.length} Kunden`;
}

async function load() {
  const current = ++loadNumber;
  try {
    const data = await getCustomers({ search: searchInput.value, status });
    if (current !== loadNumber) return;
    access.hidden = true;
    panel.hidden = false;
    renderFilters(data.counts);
    renderRows(data.customers);
  } catch (error) {
    if (current !== loadNumber) return;
    panel.hidden = true;
    access.textContent = accessMessage(error);
    if (error.status === 401) {
      const link = document.createElement("a");
      link.href = "anmelden.html?weiter=kunden.html";
      link.className = "text-link";
      link.textContent = " Zur Anmeldung";
      access.append(link);
    }
    access.hidden = false;
  }
}

async function openCustomer(id) {
  const error = document.getElementById("customer-dialog-error");
  const data = document.getElementById("customer-data");
  const orders = document.getElementById("customer-orders");
  const noOrders = document.getElementById("customer-no-orders");
  error.hidden = true;
  data.replaceChildren();
  orders.replaceChildren();
  noOrders.hidden = true;
  document.getElementById("customer-dialog-title").textContent = "Wird geladen …";
  document.getElementById("customer-dialog-number").textContent = "";
  if (!dialog.open) dialog.showModal();

  try {
    const detail = await getCustomer(id);
    const name = [detail.first_name, detail.last_name].filter(Boolean).join(" ");
    document.getElementById("customer-dialog-title").textContent =
      detail.status === "deleted" ? "Gelöschter Kunde" : name || detail.email || "Kunde";
    document.getElementById("customer-dialog-number").textContent =
      `${detail.customer_number} · Kunde seit ${formatDate(detail.created_at)}`;
    for (const [label, value] of detailRows(detail)) {
      const dt = document.createElement("dt");
      dt.textContent = label;
      const dd = document.createElement("dd");
      dd.textContent = value;
      data.append(dt, dd);
    }
    orders.replaceChildren(
      ...detail.orders.map((order) => {
        const li = document.createElement("li");
        const number = document.createElement("strong");
        number.textContent = order.order_number;
        const total = document.createElement("span");
        total.textContent = formatPrice(order.total_cent);
        const meta = document.createElement("span");
        meta.className = "customer-order-meta";
        meta.textContent = `${formatDate(order.ordered_at)} · ${order.status_label}`;
        li.append(number, total, meta);
        return li;
      }),
    );
    noOrders.hidden = detail.orders.length > 0;
  } catch (problem) {
    document.getElementById("customer-dialog-title").textContent = "Kunde";
    error.textContent = accessMessage(problem);
    error.hidden = false;
  }
}

let typingTimer;
searchInput.addEventListener("input", () => {
  clearTimeout(typingTimer);
  typingTimer = setTimeout(load, 250);
});
document.getElementById("customer-dialog-close").addEventListener("click", () => dialog.close());
// Klick auf den abgedunkelten Hintergrund schließt den Dialog
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) dialog.close();
});

load();
