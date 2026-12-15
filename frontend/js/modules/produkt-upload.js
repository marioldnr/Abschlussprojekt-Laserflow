/**
 * LaserFlow – produkt-upload.js (Upload-Bereich auf der Produktseite, US04 Task 4)
 *
 * Nur für Produkte „mit Kundenbild“ (has_customer_image). produkt.js ruft initProductUpload()
 * auf und blendet den Bereich ein; bei fertigen Produkten bleibt er versteckt.
 *
 * Ablauf (dieselben Endpunkte wie bild-hochladen.html, nur ohne Produktauswahl):
 *   1. Knopf „Bild hochladen“ oder Datei in die Fläche ziehen → requireLogin() (auth-gate.js, US03).
 *      Nicht angemeldet → Anmeldefenster, nach der Anmeldung zurück auf diese Produktseite.
 *   2. Datei grob im Browser prüfen (Typ, Größe; upload.js), dann POST /api/images?product_id=…
 *      Das Backend prüft Datei und Bildqualität (Fehler 4xx mit deutscher Meldung, Warnungen im Ergebnis).
 *   3. Hintergrund entfernen (POST /api/images/{id}/remove-background, US05). Fällt die KI aus (503),
 *      geht es mit dem Original weiter.
 *   4. Ergebnis: Vorschau (bild-vorschau.js), Produkt, Basispreis, Hinweise und Warnungen,
 *      „In den Warenkorb“ mit dem Bild (cart-drawer.js) und „Anderes Bild wählen“.
 *
 * Die Gestaltung kommt aus css/bild-hochladen.css (Ablagefläche, Ergebnis) und css/shop.css
 * (Rahmen auf der Produktseite). Texte nur über textContent.
 */
import { requestJson } from "./api-client.js";
import { requireLogin } from "./auth-gate.js";
import { renderPreview } from "./bild-vorschau.js";
import { addToCart } from "./cart-drawer.js";
import { formatPrice } from "./products.js";
import { checkFileBeforeUpload, targetPixels } from "./upload.js";

export const MSG_LOGIN = "Bitte melde dich an, um dein Bild hochzuladen.";
export const MSG_UPLOADING = "Bild wird geprüft …";
export const MSG_REMOVING = "Unsere KI entfernt den Hintergrund … (dauert ein paar Sekunden)";
export const MSG_SUITABLE = "Dein Bild eignet sich für die Gravur.";
export const MSG_SUITABLE_WITH_HINTS = "Dein Bild kann graviert werden. Beachte bitte die Hinweise:";
/** Wie auf bild-hochladen.html. Muss zu IMAGE_RETENTION_DAYS in app/images/service.py passen. */
export const RETENTION_NOTE = "Dein Bild wird nach 7 Tagen gelöscht, wenn es nicht im Warenkorb oder in einer Bestellung ist.";

/**
 * Hinweis unter der Ablagefläche: empfohlene Mindestgröße für den Gravurbereich und Löschfrist.
 * @param {{ engraving_width_mm?: number|null, engraving_height_mm?: number|null }} product
 * @returns {string}
 */
export function sizeHint(product) {
  const target = targetPixels(product?.engraving_width_mm, product?.engraving_height_mm);
  return target ? `Ideal: mindestens ${target.width} × ${target.height} Pixel. ${RETENTION_NOTE}` : RETENTION_NOTE;
}

/**
 * Texte für das Prüfergebnis.
 * @param {{ quality_warnings?: string[], needs_upscale?: boolean }} image Antwort von POST /api/images
 * @returns {{ success: string, warnings: string[], upscale: boolean }}
 */
export function resultTexts(image) {
  const warnings = image?.quality_warnings ?? [];
  return {
    // Mit Warnungen ist das Bild gravierbar, aber nicht ideal: das soll der Satz ehrlich sagen.
    success: warnings.length === 0 ? MSG_SUITABLE : MSG_SUITABLE_WITH_HINTS,
    warnings,
    upscale: Boolean(image?.needs_upscale),
  };
}

/** Baut ein Element mit Klasse und optionalem Text. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * Baut den Upload-Bereich in `root` und verbindet ihn.
 * @param {HTMLElement} root leerer Container auf der Produktseite
 * @param {object} product Produkt aus products.js (has_customer_image = true)
 * @param {object} [deps] nur für Tests austauschbar
 * @returns {{ chooseFile: () => Promise<void> }} chooseFile: Anmeldung prüfen, dann Dateiauswahl öffnen
 */
export function initProductUpload(root, product, deps = {}) {
  const { request = requestJson, login = requireLogin, add = addToCart } = deps;
  let busy = false;
  let current = null; // zuletzt gespeichertes Bild (Antwort des Servers)

  /* ---------- Aufbau ---------- */
  const head = el("div", "section-head");
  head.append(
    el("p", "eyebrow", "Personalisieren"),
    el("h2", null, "Dein Motiv für die Gravur"),
    el("p", "section-intro", "Lade dein Lieblingsfoto hoch. Wir prüfen sofort, ob es sich eignet, und unsere KI stellt das Motiv frei."),
  );

  const card = el("div", "product-upload-card");
  const drop = el("div", "upload-drop");
  drop.setAttribute("role", "group");
  drop.setAttribute("aria-label", "Bild hochladen");
  const dropIcon = el("span", "product-upload-icon");
  dropIcon.setAttribute("aria-hidden", "true");
  dropIcon.innerHTML =
    '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="M21 16l-5-5-8 8"/></svg>';
  const button = el("button", "button", "Bild hochladen");
  button.type = "button";
  button.id = "upload-button";
  const input = el("input", "visually-hidden");
  input.type = "file";
  input.accept = "image/jpeg,image/png";
  input.id = "upload-file";
  input.tabIndex = -1;
  input.setAttribute("aria-hidden", "true");
  drop.append(
    dropIcon,
    el("span", "upload-drop-title", "Foto hierher ziehen oder"),
    button,
    el("span", "upload-drop-hint", `JPEG oder PNG, höchstens 5 MB. ${sizeHint(product)}`),
    input,
  );

  const status = el("p", "upload-status product-upload-status");
  status.setAttribute("role", "status");
  status.hidden = true;
  const error = el("p", "alert alert-error");
  error.setAttribute("role", "alert");
  error.hidden = true;

  const result = el("div", "upload-result product-upload-result");
  result.hidden = true;
  const figure = el("figure", "upload-result-image");
  const preview = el("div", "bild-vorschau");
  preview.id = "bild-vorschau";
  figure.append(preview);
  const body = el("div", "upload-result-body");
  const notice = el("p", "alert alert-info");
  notice.hidden = true;
  const success = el("p", "alert alert-success", MSG_SUITABLE);
  const warningList = el("ul", "alert alert-info upload-warnings");
  warningList.hidden = true;
  const upscale = el("p", "alert alert-info", "Dein Bild ist etwas klein. Unsere KI vergrößert es vor der Gravur.");
  upscale.hidden = true;
  const actions = el("div", "button-row product-upload-actions");
  const addButton = el("button", "button", "In den Warenkorb");
  addButton.type = "button";
  addButton.id = "upload-add-to-cart";
  const again = el("button", "button button-ghost", "Anderes Bild wählen");
  again.type = "button";
  actions.append(addButton, again);
  body.append(
    el("p", "upload-result-product", product.name),
    el("p", "upload-result-price", `Basispreis: ${formatPrice(product.price_cent)}`),
    notice,
    success,
    warningList,
    upscale,
    actions,
    el("p", "upload-next", "Die Menge kannst du danach im Warenkorb ändern. Jedes Stück bekommt dasselbe Motiv."),
  );
  result.append(figure, body);

  card.append(drop, status, error, result);
  root.replaceChildren(head, card);

  /* ---------- Anzeige ---------- */
  const hideMessages = () => {
    status.hidden = true;
    error.hidden = true;
    error.textContent = "";
  };
  const showStatus = (message) => {
    error.hidden = true;
    status.textContent = message;
    status.hidden = false;
  };
  const showError = (message) => {
    status.hidden = true;
    error.textContent = message;
    error.hidden = false;
  };
  const setBusy = (value) => {
    busy = value;
    drop.classList.toggle("is-busy", value);
    drop.setAttribute("aria-busy", String(value));
    button.disabled = value;
    again.disabled = value;
    addButton.disabled = value;
  };

  function showResult(image, message) {
    current = image;
    renderPreview(preview, image, {
      onVariantChange: (variant) => saveVariant(image, variant),
      onSelectionChange: (selection) => saveSelection(image, selection),
    });
    notice.textContent = message ?? "";
    notice.hidden = !message;
    const texts = resultTexts(image);
    success.textContent = texts.success;
    warningList.replaceChildren(...texts.warnings.map((text) => el("li", null, text)));
    warningList.hidden = texts.warnings.length === 0;
    upscale.hidden = !texts.upscale;
    drop.hidden = true;
    result.hidden = false;
    result.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  /* ---------- Server ---------- */
  async function removeBackground(uploaded) {
    try {
      const freed = await request(`/images/${uploaded.id}/remove-background`, { method: "POST" });
      // needs_upscale und Warnungen kommen nur aus dem Upload, deshalb zusammenführen
      return { image: { ...uploaded, ...freed }, message: freed.message };
    } catch (problem) {
      if (problem.status === 401) throw problem;
      if (problem.status === 503) {
        // Der Server hat schon "original" gespeichert: weiter mit dem Original (US05)
        return { image: { ...uploaded, chosen_variant: "original" }, message: problem.message };
      }
      // anderer Fehler (z. B. Netz weg): Bild ohne Freistellung, nicht für den Warenkorb freigegeben
      return { image: uploaded, message: problem.message };
    }
  }

  async function saveVariant(image, variant) {
    try {
      current = { ...image, ...(await request(`/images/${image.id}/variant`, { method: "PUT", body: { variant } })) };
      return true;
    } catch (problem) {
      showError(problem.status === 401 ? MSG_LOGIN : problem.message);
      if (problem.status === 401) await login();
      return false;
    }
  }

  /** Schickt die ganze Auswahl (Klicks `points` und Pinselstriche `strokes`, siehe bild-vorschau.js). */
  async function saveSelection(image, selection) {
    hideMessages();
    try {
      const body = { points: selection.points, strokes: selection.strokes };
      const updated = await request(`/images/${image.id}/selection`, { method: "PUT", body });
      current = { ...image, ...updated };
      return updated;
    } catch (problem) {
      showError(problem.status === 401 ? MSG_LOGIN : problem.message);
      if (problem.status === 401) await login();
      return null;
    }
  }

  async function handleFile(file) {
    hideMessages();
    const problem = checkFileBeforeUpload(file);
    if (problem) {
      showError(problem);
      return;
    }
    setBusy(true);
    showStatus(MSG_UPLOADING);
    try {
      const uploaded = await request(`/images?product_id=${encodeURIComponent(product.id)}`, { method: "POST", file });
      showStatus(MSG_REMOVING);
      const { image, message } = await removeBackground(uploaded);
      status.hidden = true;
      showResult(image, message);
    } catch (failure) {
      if (failure.status === 401) {
        showError(MSG_LOGIN);
        await login();
      } else {
        showError(failure.message);
      }
    } finally {
      setBusy(false);
      input.value = ""; // dieselbe Datei kann danach noch einmal gewählt werden
    }
  }

  /* ---------- Bedienung ---------- */
  async function chooseFile() {
    if (busy) return;
    hideMessages();
    if (!(await login())) {
      showError(MSG_LOGIN);
      return;
    }
    input.click();
  }

  button.addEventListener("click", (event) => {
    event.stopPropagation();
    chooseFile();
  });
  drop.addEventListener("click", (event) => {
    // input.click() löst selbst ein click aus, das hier ankommt: nicht nochmal öffnen
    if (event.target === input) return;
    chooseFile();
  });
  input.addEventListener("change", () => {
    if (input.files.length > 0) handleFile(input.files[0]);
  });
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    if (!busy) drop.classList.add("is-dragover");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("is-dragover"));
  drop.addEventListener("drop", async (event) => {
    event.preventDefault();
    drop.classList.remove("is-dragover");
    const file = event.dataTransfer?.files?.[0];
    if (busy || !file) return;
    if (!(await login())) {
      showError(MSG_LOGIN);
      return;
    }
    handleFile(file);
  });
  again.addEventListener("click", () => {
    result.hidden = true;
    drop.hidden = false;
    chooseFile();
  });
  addButton.addEventListener("click", async () => {
    if (!current || busy) return;
    addButton.disabled = true;
    try {
      await add(product.id, 1, current.id);
    } finally {
      addButton.disabled = false;
    }
  });

  return { chooseFile };
}
