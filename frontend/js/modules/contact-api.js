/**
 * LaserFlow – Kontaktformular (USxx), Verbindung zu POST /api/contact (app/contact/router.py)
 *
 * Hilfsfunktionen ohne DOM, damit sie testbar sind (tests/contact-api.test.js).
 * Feldnamen im Formular = Feldnamen in den Fehlermeldungen des Backends:
 *   name, email, subject, message, consent, website (unsichtbares Feld gegen Spam-Bots)
 */
import { requestJson } from "./api-client.js";
import { email, personName, required } from "./validation.js";

/** Grenzen wie in app/contact/service.py. */
export const MESSAGE_MIN = 10;
export const MESSAGE_MAX = 2000;
export const SUBJECT_MAX = 120;

export const MSG_MESSAGE_LENGTH = `Bitte schreib zwischen ${MESSAGE_MIN} und ${MESSAGE_MAX} Zeichen.`;
export const MSG_SUBJECT_LENGTH = `Der Betreff darf höchstens ${SUBJECT_MAX} Zeichen lang sein.`;
export const MSG_CONSENT = "Bitte bestätige den Hinweis zur Datenverarbeitung.";

/** Nachricht: 10 bis 2000 Zeichen (ohne Leerzeichen am Rand). */
export function messageLength(value) {
  const length = String(value ?? "").trim().length;
  return length >= MESSAGE_MIN && length <= MESSAGE_MAX ? null : MSG_MESSAGE_LENGTH;
}

/** Betreff ist freiwillig, aber nicht zu lang. */
export function subjectLength(value) {
  return String(value ?? "").trim().length <= SUBJECT_MAX ? null : MSG_SUBJECT_LENGTH;
}

/** Häkchen zur Datenverarbeitung. */
export function consentGiven(checked) {
  return checked === true ? null : MSG_CONSENT;
}

/**
 * Prüfschema. Angemeldet fallen Name und E-Mail weg (sie kommen aus dem Konto).
 * @param {boolean} loggedIn
 * @returns {Record<string, Array<Function>>}
 */
export function contactSchema(loggedIn) {
  const schema = {};
  if (!loggedIn) {
    schema.name = [required, personName];
    schema.email = [required, email];
  }
  schema.subject = [subjectLength];
  schema.message = [required, messageLength];
  schema.consent = [consentGiven];
  return schema;
}

/**
 * Body für POST /api/contact aus den Formularwerten.
 * @param {Record<string, string|boolean>} values Ergebnis von readValues(form)
 * @param {boolean} loggedIn angemeldet → Name und E-Mail werden nicht geschickt
 */
export function buildContactPayload(values, loggedIn) {
  const text = (key) => String(values[key] ?? "").trim();
  return {
    name: loggedIn ? "" : text("name"),
    email: loggedIn ? "" : text("email"),
    subject: text("subject"),
    message: text("message"),
    consent: values.consent === true,
    website: text("website"),
  };
}

/**
 * Anzeige "Du schreibst als …" für angemeldete Kunden.
 * @param {{ first_name?: string, last_name?: string, email: string }} user
 */
export function senderLabel(user) {
  const name = [user?.first_name, user?.last_name].filter(Boolean).join(" ");
  return name ? `${name} (${user.email})` : String(user?.email ?? "");
}

/**
 * Nachricht abschicken.
 * @returns {Promise<{ message: string }>}
 * @throws {ApiError} 422 Feldfehler, 429 zu viele Nachrichten
 */
export function sendContactMessage(payload, { request = requestJson } = {}) {
  return request("/contact", { method: "POST", body: payload });
}
