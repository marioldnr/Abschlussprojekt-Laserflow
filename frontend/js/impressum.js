/**
 * LaserFlow – impressum.js (Seite "Impressum" mit Kontaktformular, USxx)
 *
 * 1. Fragt, ob jemand angemeldet ist (GET /api/auth/me). Angemeldet: Name und E-Mail werden
 *    ausgeblendet, stattdessen "Du schreibst als …". Der Server nimmt dann die Kontodaten.
 * 2. Prüft beim Absenden im Browser (gleiche Regeln wie der Server), schickt POST /api/contact.
 * 3. Erfolg: Bestätigung, Formular leer. Fehler: Meldung, der Text bleibt stehen.
 */
import { fieldErrorsFromApi, getCurrentUser } from "./modules/auth-api.js";
import { buildContactPayload, contactSchema, senderLabel, sendContactMessage } from "./modules/contact-api.js";
import { enableLiveValidation, focusFirstError, readValues, setBusy, showAlert, showErrors } from "./modules/form.js";
import { validateAll } from "./modules/validation.js";

const form = document.getElementById("contact-form");
const guestFields = document.getElementById("contact-guest");
const sender = document.getElementById("contact-sender");
const counter = document.getElementById("message-count");
const messageField = form.elements.namedItem("message");

let loggedIn = false;

start();

async function start() {
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {
    user = null; // Server nicht erreichbar: als Gast schreiben, der Server prüft beim Absenden
  }
  loggedIn = Boolean(user);
  guestFields.hidden = loggedIn;
  sender.hidden = !loggedIn;
  if (loggedIn) {
    sender.querySelector("strong").textContent = senderLabel(user);
  }
  enableLiveValidation(form, contactSchema(loggedIn));
}

function updateCounter() {
  counter.textContent = `${messageField.value.trim().length} / 2000`;
}
messageField.addEventListener("input", updateCounter);
updateCounter();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showAlert(form, null);
  const schema = contactSchema(loggedIn);
  const values = readValues(form);
  const errors = validateAll(values, schema);
  showErrors(form, errors, schema);
  if (Object.keys(errors).length > 0) {
    focusFirstError(form);
    return;
  }

  setBusy(form, true);
  try {
    const answer = await sendContactMessage(buildContactPayload(values, loggedIn));
    form.reset();
    updateCounter();
    showAlert(form, answer.message, "success");
  } catch (error) {
    const fieldErrors = error.status === 422 ? fieldErrorsFromApi(error) : {};
    if (Object.keys(fieldErrors).length > 0) {
      showErrors(form, fieldErrors, schema);
      focusFirstError(form);
    } else {
      showAlert(form, error.message || "Die Nachricht konnte nicht gesendet werden. Bitte versuch es später noch einmal.");
    }
  } finally {
    setBusy(form, false);
  }
});
