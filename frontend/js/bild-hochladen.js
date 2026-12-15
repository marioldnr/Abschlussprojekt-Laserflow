/**
 * LaserFlow – bild-hochladen.js (Seite "Dein Bild hochladen", US04 Task 4)
 *
 * Ablauf der Seite:
 *   1. Produkte laden und prüfen, ob jemand angemeldet ist (sonst öffnet sich das Anmeldefenster
 *      aus auth-gate.js; nach der Anmeldung kommt man mit ?weiter= auf diese Seite zurück).
 *   2. Produktkarten zeigen (nur Produkte mit eigenem Bild, nicht ausverkauft). Ein Produkt aus
 *      ?produkt=<id> ist vorausgewählt; gibt es nur ein Produkt, wird es gewählt.
 *   3. Bild wählen oder hineinziehen. Die Datei wird im Browser grob geprüft (Typ, Größe),
 *      dann an POST /api/images geschickt. Das Backend prüft die Datei und die Bildqualität.
 *   4. Hintergrund entfernen (POST /api/images/{id}/remove-background, US05). Dauert einige
 *      Sekunden, die Ablagefläche ist währenddessen gesperrt.
 *   5. Ergebnis zeigen: Vorschau (Freigestellt, Original, Auf Holz, Auswählen), Produkt, Basispreis,
 *      Hinweise. Die Wahl der Variante speichert die Seite sofort (PUT /api/images/{id}/variant).
 *      Klicks und Pinselstriche in der Auswahl gehen als Ganzes an PUT /api/images/{id}/selection.
 *   6. Nach jedem gespeicherten Ergebnis meldet die Seite das Ereignis `laserflow:image-ready`
 *      (siehe docs/module/bild-upload.md, Abschnitt „Ereignis laserflow:image-ready“).
 *
 * Reine Hilfsfunktionen (Adressen, Zielgröße, Dateiprüfung, Ereignis) stehen in js/modules/upload.js,
 * die Vorschau in js/modules/bild-vorschau.js.
 * Texte nur über textContent, nie als rohes HTML; die Daten kommen vom Server.
 */
import { PRODUCTS, findProduct, formatPrice, loadProducts } from "./modules/products.js";
import { requestJson } from "./modules/api-client.js";
import { requireLogin } from "./modules/auth-gate.js";
import { renderPreview } from "./modules/bild-vorschau.js";
import {
  IMAGE_READY_EVENT,
  checkFileBeforeUpload,
  imageReadyDetail,
  selectedProductId,
  targetPixels,
  uploadPageUrl,
  uploadableProducts,
} from "./modules/upload.js";

const MSG_LOGIN = "Bitte melde dich an, um dein Bild hochzuladen.";
const MSG_NO_PRODUCT = "Bitte wähle zuerst ein Produkt.";
const MSG_UPLOADING = "Bild wird geprüft …";
const MSG_REMOVING = "Unsere KI entfernt den Hintergrund … (dauert ein paar Sekunden)";
/** Hinweis zur Löschfrist. Muss zu IMAGE_RETENTION_DAYS in app/images/service.py passen. */
const RETENTION_NOTE = "Dein Bild wird nach 7 Tagen gelöscht, wenn es nicht im Warenkorb oder in einer Bestellung ist.";

const $ = (id) => document.getElementById(id);

const elements = {
  access: $("upload-access"),
  choices: $("product-choices"),
  noProducts: $("no-products"),
  drop: $("upload-drop"),
  input: $("image-file"),
  sizeHint: $("size-hint"),
  status: $("upload-status"),
  error: $("upload-error"),
  result: $("upload-result"),
  preview: $("bild-vorschau"),
  resultProduct: $("result-product"),
  resultPrice: $("result-price"),
  resultSuccess: $("result-success"),
  resultWarnings: $("result-warnings"),
  resultUpscale: $("result-upscale"),
  again: $("result-again"),
};

/**
 * Hinweis zum Freistellen (kein Motiv, Modell nicht verfügbar). Die Seite erzeugt ihn selbst,
 * direkt vor dem Erfolgssatz, damit das Markup der Ergebnisseite unverändert bleibt.
 */
const notice = document.createElement("p");
notice.className = "alert alert-info";
notice.id = "result-notice";
notice.hidden = true;
elements.resultSuccess.before(notice);

/** Gewähltes Produkt (Objekt aus PRODUCTS) oder null. */
let selected = null;
/** true, solange ein Bild hochgeladen wird; sperrt Auswahl und Ablagefläche. */
let busy = false;

start();

/** Startet die Seite: Produkte laden, Anmeldung prüfen, dann Auswahl zeigen. */
async function start() {
  try {
    await loadProducts();
  } catch (error) {
    showAccess(error.message);
    return;
  }

  if (!(await requireLogin())) {
    showAccess(MSG_LOGIN);
    return;
  }

  const products = uploadableProducts(PRODUCTS);
  if (products.length === 0) {
    elements.noProducts.hidden = false;
    elements.drop.hidden = true;
    return;
  }
  renderChoices(products);

  const preselected = selectedProductId(window.location.search, products);
  const initial = products.length === 1 ? products[0] : findProduct(preselected, products);
  if (initial) {
    selectProduct(initial);
  }

  elements.input.addEventListener("change", () => {
    if (elements.input.files.length > 0) handleFile(elements.input.files[0]);
  });
  elements.drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    if (!busy) elements.drop.classList.add("is-dragover");
  });
  elements.drop.addEventListener("dragleave", () => elements.drop.classList.remove("is-dragover"));
  elements.drop.addEventListener("drop", (event) => {
    event.preventDefault();
    elements.drop.classList.remove("is-dragover");
    if (!busy && event.dataTransfer.files.length > 0) handleFile(event.dataTransfer.files[0]);
  });
  elements.again.addEventListener("click", () => {
    elements.result.hidden = true;
    elements.input.click();
  });
}

/** Zeigt die Meldung oben auf der Seite und blendet die Bedienung aus. */
function showAccess(message) {
  elements.access.textContent = message;
  elements.access.hidden = false;
  elements.choices.hidden = true;
  elements.drop.hidden = true;
}

/** Baut eine Karte pro hochladbarem Produkt. */
function renderChoices(products) {
  for (const product of products) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "product-choice";
    card.setAttribute("role", "radio");
    card.setAttribute("aria-checked", "false");
    card.dataset.productId = String(product.id);

    const frame = document.createElement("span");
    frame.className = "product-choice-image";
    const image = document.createElement("img");
    image.src = product.images[0];
    image.alt = "";
    frame.append(image);

    const name = document.createElement("span");
    name.className = "product-choice-name";
    name.textContent = product.name;

    const area = document.createElement("span");
    area.className = "product-choice-meta";
    area.textContent = `Gravurbereich ${product.engraving_width_mm} × ${product.engraving_height_mm} mm`;

    const price = document.createElement("span");
    price.className = "product-choice-meta product-choice-price";
    price.textContent = formatPrice(product.price_cent);

    card.append(frame, name, area, price);
    card.addEventListener("click", () => {
      if (!busy) selectProduct(product);
    });
    elements.choices.append(card);
  }
}

/**
 * Wählt ein Produkt: markiert die Karte, passt die Empfehlung an und schreibt
 * ?produkt=<id> in die Adresse, damit ein Neuladen dasselbe Produkt zeigt.
 */
function selectProduct(product) {
  selected = product;
  for (const card of elements.choices.children) {
    const isSelected = Number(card.dataset.productId) === product.id;
    card.setAttribute("aria-checked", String(isSelected));
    card.classList.toggle("is-selected", isSelected);
  }

  const target = targetPixels(product.engraving_width_mm, product.engraving_height_mm);
  elements.sizeHint.textContent = target
    ? `Ideal: mindestens ${target.width} × ${target.height} Pixel. ${RETENTION_NOTE}`
    : RETENTION_NOTE;

  history.replaceState(null, "", uploadPageUrl(product.id));
  hideResult();
  hideMessages();
}

/**
 * Prüft die gewählte Datei und lädt sie hoch. Ein Fehler zeigt die Meldung des Servers
 * (oder eine Vorprüfung); bei 401 öffnet sich das Anmeldefenster.
 */
async function handleFile(file) {
  hideResult();
  hideMessages();

  if (!selected) {
    showError(MSG_NO_PRODUCT);
    return;
  }
  const problem = checkFileBeforeUpload(file);
  if (problem) {
    showError(problem);
    return;
  }

  const product = selected;
  setBusy(true);
  showStatus(MSG_UPLOADING);
  try {
    const uploaded = await requestJson(`/images?product_id=${product.id}`, { method: "POST", file });
    showStatus(MSG_REMOVING);
    const { image, message } = await removeBackground(uploaded, product);
    showResult(image, product, message);
  } catch (error) {
    if (error.status === 401) {
      await requireLogin();
      showError(MSG_LOGIN);
    } else {
      showError(error.message);
    }
  } finally {
    elements.status.hidden = true;
    setBusy(false);
    elements.input.value = ""; // dieselbe Datei kann danach noch einmal gewählt werden
  }
}

/**
 * Lässt den Hintergrund des hochgeladenen Bildes entfernen.
 *
 * Ergebnis: das Bild mit Freistellung (oder ohne, bei fehlendem Motiv) und ein Hinweis.
 * Versagt das Modell (503), zeigt die Seite das Original; der Server hat dann schon
 * „Original“ gespeichert. Bei anderen Fehlern (z. B. Netz weg) bleibt das Bild ohne
 * Freistellung, ohne dass ein Ereignis für den Warenkorb ausgelöst wird.
 * Ein 401 wird an handleFile weitergegeben (Anmeldefenster).
 *
 * @returns {Promise<{image: object, message: string|null}>}
 */
async function removeBackground(uploaded, product) {
  try {
    const result = await requestJson(`/images/${uploaded.id}/remove-background`, { method: "POST" });
    announceImageReady(result, product);
    // needs_upscale kommt nur aus dem Upload, die Freistellung liefert es nicht; deshalb zusammenführen
    return { image: { ...uploaded, ...result }, message: result.message };
  } catch (error) {
    if (error.status === 401) throw error;
    if (error.status === 503) {
      const original = { ...uploaded, chosen_variant: "original" };
      announceImageReady(original, product);
      return { image: original, message: error.message };
    }
    return { image: uploaded, message: error.message };
  }
}

/** Speichert die gewählte Variante. Gibt false zurück, wenn es nicht geklappt hat (Vorschau springt zurück). */
async function saveVariant(image, product, variant) {
  try {
    const updated = await requestJson(`/images/${image.id}/variant`, { method: "PUT", body: { variant } });
    announceImageReady(updated, product);
    return true;
  } catch (error) {
    if (error.status === 401) {
      await requireLogin();
      showError(MSG_LOGIN);
    } else {
      showError(error.message);
    }
    return false;
  }
}

/**
 * Schickt die ganze Auswahl an den Server (PUT /api/images/{id}/selection): alle Klicks (`points`)
 * und alle Pinselstriche (`strokes`, je {points: [[x, y], ...], size, keep}). Die Antwort ist das
 * neu freigestellte Bild. Ohne Klicks und Striche kommt die automatische Freistellung zurück.
 * Gibt das neue Bild zurück, bei Fehler null (die Vorschau setzt die Auswahl dann zurück).
 */
async function saveSelection(image, product, selection) {
  hideMessages();
  try {
    const body = { points: selection.points, strokes: selection.strokes };
    const updated = await requestJson(`/images/${image.id}/selection`, { method: "PUT", body });
    announceImageReady(updated, product);
    return updated;
  } catch (error) {
    if (error.status === 401) {
      await requireLogin();
      showError(MSG_LOGIN);
    } else {
      showError(error.message);
    }
    return null;
  }
}

/** Meldet „Bild bereit“ an alle, die auf den Warenkorb warten (US07). */
function announceImageReady(image, product) {
  document.dispatchEvent(new CustomEvent(IMAGE_READY_EVENT, { detail: imageReadyDetail(image, product) }));
}

/** Sperrt oder entsperrt Auswahl und Ablagefläche während eines Uploads. */
function setBusy(value) {
  busy = value;
  elements.drop.classList.toggle("is-busy", value);
  elements.drop.setAttribute("aria-busy", String(value));
  elements.input.disabled = value;
  for (const card of elements.choices.children) {
    card.disabled = value;
  }
}

/** Zeigt das Ergebnis: Vorschau, Produkt, Hinweise. `message` ist der Hinweis zum Freistellen (oder null). */
function showResult(image, product, message = null) {
  renderPreview(elements.preview, image, {
    onVariantChange: (variant) => saveVariant(image, product, variant),
    onSelectionChange: (selection) => saveSelection(image, product, selection),
  });
  elements.resultProduct.textContent = product.name;
  elements.resultPrice.textContent = `Basispreis: ${formatPrice(product.price_cent)}`;
  notice.textContent = message ?? "";
  notice.hidden = !message;

  const warnings = image.quality_warnings ?? [];
  elements.resultWarnings.replaceChildren(
    ...warnings.map((text) => {
      const item = document.createElement("li");
      item.textContent = text;
      return item;
    }),
  );
  elements.resultWarnings.hidden = warnings.length === 0;
  // Mit Warnungen ist das Bild zwar gravierbar, aber nicht ideal: das soll der Satz ehrlich sagen.
  elements.resultSuccess.textContent =
    warnings.length === 0
      ? "Dein Bild eignet sich für die Gravur."
      : "Dein Bild kann graviert werden. Beachte bitte die Hinweise:";
  elements.resultUpscale.hidden = !image.needs_upscale;

  elements.result.hidden = false;
  elements.result.scrollIntoView({ behavior: "smooth", block: "start" });
}

function hideResult() {
  elements.result.hidden = true;
}

function hideMessages() {
  elements.status.hidden = true;
  elements.error.hidden = true;
  elements.error.textContent = "";
}

function showStatus(message) {
  elements.error.hidden = true;
  elements.status.textContent = message;
  elements.status.hidden = false;
}

function showError(message) {
  elements.status.hidden = true;
  elements.error.textContent = message;
  elements.error.hidden = false;
}
