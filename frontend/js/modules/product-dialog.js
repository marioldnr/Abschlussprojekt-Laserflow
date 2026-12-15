/**
 * LaserFlow – product-dialog.js (Fenster "Produkt anlegen / bearbeiten" auf produkte-verwalten.html, US14)
 *
 * openProductDialog({ product, onSaved })
 *   product = null      → neues Produkt (POST /api/products)
 *   product = { id }    → lädt alle Daten (GET /api/products/manage/{id}) und speichert mit PUT /api/products/{id}
 * Die Felder der Produktart (Gravur bzw. Laserprogramm) erscheinen je nach Auswahl.
 * Prüfung erst im Browser (product-form.js), dann im Backend; Fehler des Backends landen am Feld.
 */
import { requestJson } from "./api-client.js";
import { setFieldError, showAlert } from "./form.js";
import { centToInput, fileToUpload, formFieldFor, parseEuro, sendProductForm, validateProductForm } from "./product-form.js";

const dialog = document.getElementById("product-dialog");
const form = document.getElementById("product-form");
const title = document.getElementById("product-dialog-title");
const eyebrow = document.getElementById("product-dialog-eyebrow");
const saveButton = document.getElementById("product-save");
const existingList = document.getElementById("pf-existing-images");
const cadCurrent = document.getElementById("pf-cad-current");
const programCurrent = document.getElementById("pf-program-current");

const FIELDS = ["product_type", "name", "price", "description", "width_mm", "height_mm", "depth_mm", "images",
  "engraving_width_mm", "engraving_height_mm", "laser_settings", "cad_template", "laser_program"];

/** Aktuelles Produkt (null = neu) und die Bilder, die entfernt werden sollen. */
let current = null;
let removeIds = new Set();
let onSavedCallback = () => {};

for (const button of form.querySelectorAll("[data-close]")) button.addEventListener("click", () => dialog.close());
for (const radio of form.elements.product_type) radio.addEventListener("change", updateSections);
form.addEventListener("submit", onSubmit);
// Fehler eines Felds verschwinden, sobald man es ändert
form.addEventListener("input", (event) => { if (event.target.name) showFieldError(event.target.name, null); });
form.addEventListener("change", (event) => { if (event.target.name) showFieldError(event.target.name, null); });

function selectedType() {
  return form.elements.product_type.value;
}

function updateSections() {
  for (const section of form.querySelectorAll("[data-type]")) section.hidden = section.dataset.type !== selectedType();
}

function clearErrors() {
  for (const name of FIELDS) showFieldError(name, null);
  showAlert(form, null);
}

/** Fehler am Feld; die Produktart ist eine Gruppe (fieldset) statt eines Eingabefelds. */
function showFieldError(name, message) {
  if (name === "product_type") {
    const box = document.getElementById("pf-product_type-error");
    box.textContent = message ?? "";
    box.hidden = !message;
    document.getElementById("pf-product_type").classList.toggle("has-error", Boolean(message));
    return;
  }
  setFieldError(form, name, message);
}

function showErrors(errors) {
  for (const name of FIELDS) showFieldError(name, errors[name] ?? null);
  const first = FIELDS.find((name) => errors[name]);
  if (first === "product_type") form.elements.product_type[0].focus();
  else if (first) form.elements.namedItem(first)?.focus();
}

function fileLink(element, label, url) {
  element.replaceChildren();
  element.hidden = !url;
  if (!url) return;
  element.append(`Vorhanden: ${label} · `);
  const link = document.createElement("a");
  link.className = "text-link";
  link.href = url;
  link.textContent = "herunterladen";
  element.append(link, " · Neue Datei wählen, um sie zu ersetzen.");
}

function renderExistingImages() {
  const items = (current?.image_items ?? []).map((image, index) => {
    const li = document.createElement("li");
    li.className = "product-form-image";
    li.classList.toggle("is-removed", removeIds.has(image.id));
    const img = document.createElement("img");
    img.src = image.url;
    img.alt = `Produktbild ${index + 1}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "product-form-image-remove";
    remove.textContent = removeIds.has(image.id) ? "Behalten" : "Entfernen";
    remove.setAttribute("aria-label", `${remove.textContent}: Produktbild ${index + 1}`);
    remove.addEventListener("click", () => {
      if (removeIds.has(image.id)) removeIds.delete(image.id);
      else removeIds.add(image.id);
      renderExistingImages();
    });
    li.append(img, remove);
    if (index === 0) li.append(Object.assign(document.createElement("span"), { className: "product-form-image-badge", textContent: "Titelbild" }));
    return li;
  });
  existingList.replaceChildren(...items);
  existingList.hidden = items.length === 0;
}

function fill(product) {
  form.reset();
  const values = product ?? {};
  for (const name of ["name", "description", "width_mm", "height_mm", "depth_mm", "engraving_width_mm",
    "engraving_height_mm", "laser_settings"]) {
    form.elements.namedItem(name).value = values[name] ?? "";
  }
  form.elements.namedItem("price").value = centToInput(values.price_cent);
  for (const radio of form.elements.product_type) radio.checked = radio.value === values.product_type;
  fileLink(cadCurrent, values.cad_template, values.cad_template_url);
  fileLink(programCurrent, values.laser_program, values.laser_program_url);
  renderExistingImages();
  updateSections();
}

/**
 * Öffnet das Fenster.
 * @param {{ product?: {id:number}|null, onSaved?: (product: object, isNew: boolean) => void }} options
 */
export async function openProductDialog({ product = null, onSaved = () => {} } = {}) {
  onSavedCallback = onSaved;
  removeIds = new Set();
  current = null;
  clearErrors();
  title.textContent = product ? "Produkt bearbeiten" : "Produkt anlegen";
  eyebrow.textContent = product ? `Produkt ${product.id}` : "Neues Produkt";
  saveButton.textContent = product ? "Änderungen speichern" : "Produkt speichern";
  fill(null);
  if (!dialog.open) dialog.showModal();
  if (!product) {
    form.elements.namedItem("name").focus();
    return;
  }
  saveButton.disabled = true;
  try {
    current = await requestJson(`/products/manage/${encodeURIComponent(product.id)}`);
    fill(current);
    form.elements.namedItem("name").focus();
  } catch (error) {
    showAlert(form, error.message || "Das Produkt konnte nicht geladen werden.");
  } finally {
    saveButton.disabled = false;
  }
}

function collect() {
  const value = (name) => form.elements.namedItem(name).value;
  const images = [...form.elements.namedItem("images").files];
  const cad = form.elements.namedItem("cad_template").files[0] ?? null;
  const program = form.elements.namedItem("laser_program").files[0] ?? null;
  const values = {
    product_type: selectedType(), name: value("name"), price: value("price"), description: value("description"),
    width_mm: value("width_mm"), height_mm: value("height_mm"), depth_mm: value("depth_mm"),
    engraving_width_mm: value("engraving_width_mm"), engraving_height_mm: value("engraving_height_mm"),
    laser_settings: value("laser_settings"),
  };
  return { values, images, cad, program };
}

async function onSubmit(event) {
  event.preventDefault();
  clearErrors();
  const { values, images, cad, program } = collect();
  const keptImages = (current?.image_items ?? []).filter((image) => !removeIds.has(image.id)).length;
  const errors = validateProductForm(values, {
    images, cad, program, keptImages,
    hasCad: Boolean(current?.cad_template_url), hasProgram: Boolean(current?.laser_program_url),
  });
  if (Object.keys(errors).length) {
    showErrors(errors);
    showAlert(form, "Bitte prüfe die markierten Felder.");
    return;
  }

  saveButton.disabled = true;
  saveButton.textContent = "Wird gespeichert …";
  try {
    const { price, ...fields } = values;
    const data = {
      ...fields,
      price_cent: String(parseEuro(price)),
      images: await Promise.all(images.map(fileToUpload)),
      cad_template: cad && values.product_type === "customer_image" ? await fileToUpload(cad) : null,
      laser_program: program && values.product_type === "finished" ? await fileToUpload(program) : null,
      remove_image_ids: current ? [...removeIds] : [],
    };
    const saved = await sendProductForm(current ? `/products/${current.id}` : "/products", current ? "PUT" : "POST", data);
    const isNew = !current;
    dialog.close();
    onSavedCallback(saved, isNew);
  } catch (error) {
    const fields = Object.fromEntries(Object.entries(error.fields ?? {}).map(([name, text]) => [formFieldFor(name), text]));
    showErrors(fields);
    showAlert(form, error.message);
  } finally {
    saveButton.disabled = false;
    saveButton.textContent = current ? "Änderungen speichern" : "Produkt speichern";
  }
}
