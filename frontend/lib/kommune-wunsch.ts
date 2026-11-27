// lib/kommune-wunsch.ts
//
// „Fehlt dir eine Kommune?" im Gebiets-Fenster: Redakteure nennen Kommunen,
// die sie gern im Ratsmonitor hätten. Das geht per Mail an FEEDBACK_TO
// (die Feedback-Empfänger) und landet zusätzlich als Eintrag in /feedback.
//
// Reine Logik ohne I/O: Eingabe prüfen, Feedback-Datensatz bauen, Mail
// rendern. Die Route (app/api/kommune-wunsch/route.ts) ist nur der Kleber.
//
// Name und E-Mail kommen NIE vom Client, sondern aus der Login-Session, und
// nur, wenn der Nutzer benachrichtigt werden will. Ohne Häkchen bleibt der
// Wunsch ohne Absender.

import type { FeedbackPayload } from "@/lib/feedback-email";
import { istGebietKey, type GebietKey } from "@/lib/regionen";
import { wunschGebietName } from "@/lib/storyalarm";
import type { Aenderung } from "@/lib/storyalarm-nutzer";

export const MAX_TEXT_LEN = 2_000;

export type KommuneWunsch = {
  text: string;
  benachrichtigen: boolean;
  gebiet: string;
  /** Woher der Wunsch kommt; fehlt beim Gebiets-Fenster. */
  quelle?: "storyalarm";
  /** Gebiete, für die der Storyalarm gewünscht ist (nur mit `quelle`). */
  gebiete?: GebietKey[];
};

/**
 * Der Vermerk am Storyalarm-Nutzerzustand, den ein verschickter Wunsch hinterlässt:
 * damit zeigt die Leiste nach dem Neuladen „vorgemerkt“ für diese Gebiete, auf
 * jedem Gerät. Nur Storyalarm-Wünsche mit Gebiet; sonst null.
 */
export function wunschVermerk(w: KommuneWunsch): Aenderung | null {
  if (w.quelle !== "storyalarm" || !w.gebiete?.length) return null;
  return { art: "wunsch", gebiete: w.gebiete, bescheid: w.benachrichtigen };
}

export type ParseErgebnis =
  | ({ ok: true } & KommuneWunsch)
  | { ok: false; reason: string };

const MAX_GEBIET_LEN = 80;

// Steuerzeichen raus, Newline/Tab bleiben (Textarea-Eingabe). Dieselbe Regel
// wie in app/api/regenerate-summary/route.ts.
function saeubern(v: unknown, max: number): string {
  if (typeof v !== "string") return "";
  return v
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .trim()
    .slice(0, max);
}

export function parseKommuneWunschBody(raw: unknown): ParseErgebnis {
  const body = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const text = saeubern(body.text, MAX_TEXT_LEN);
  // Aus dem Storyalarm kommt der Ein-Klick-Wunsch „für mein Gebiet“ ohne Text:
  // dort trägt die Gebietsliste den Wunsch.
  const quelle = body.quelle === "storyalarm" ? "storyalarm" : undefined;
  const gebiete = quelle && Array.isArray(body.gebiete)
    ? [...new Set(body.gebiete.filter(istGebietKey))]
    : [];
  if (!text && gebiete.length === 0) return { ok: false, reason: "text-fehlt" };
  // Kein stilles Default: ein fehlendes Häkchen darf weder ungefragt die
  // E-Mail mitschicken noch einen Benachrichtigungswunsch verschlucken.
  if (typeof body.benachrichtigen !== "boolean") {
    return { ok: false, reason: "benachrichtigen-fehlt" };
  }
  // Das Gebiet ist reine Anzeige (welcher Reiter offen war), keine Fachangabe.
  const gebiet = saeubern(body.gebiet, MAX_GEBIET_LEN).replace(/\s+/g, " ");
  return {
    ok: true,
    text,
    benachrichtigen: body.benachrichtigen,
    gebiet,
    ...(quelle ? { quelle, gebiete } : {}),
  };
}

/** Die gewünschten Storyalarm-Gebiete als Liste von Namen, leer ohne Storyalarm. */
function storyalarmGebiete(w: KommuneWunsch): string {
  return w.quelle === "storyalarm" ? (w.gebiete ?? []).map(wunschGebietName).join(", ") : "";
}

/**
 * Der Eintrag für /feedback. Ohne Häkchen fehlen `name` und `email` ganz (nicht
 * leer): die Übersicht zeigt dann keinen Absender, und im privaten Bucket liegt
 * keine Adresse, die niemand hinterlassen wollte.
 */
export function buildKommuneWunschRecord(
  wunsch: KommuneWunsch,
  session: { name: string; email: string },
  ctx: { url?: string; timestamp: string },
): FeedbackPayload {
  const record: FeedbackPayload = {
    type: "kommune-wunsch",
    message: wunschNachricht(wunsch),
    url: ctx.url,
    timestamp: ctx.timestamp,
  };
  if (wunsch.benachrichtigen) {
    record.name = session.name;
    record.email = session.email;
  }
  return record;
}

function wunschNachricht(w: KommuneWunsch): string {
  const sa = storyalarmGebiete(w);
  const art = w.quelle === "storyalarm" ? `Storyalarm-Wunsch${sa ? ` für ${sa}` : ""}` : "Kommunen-Wunsch";
  const kopf = w.gebiet ? `${art} (Reiter: ${w.gebiet})` : art;
  return [kopf, "", w.text, "", `Benachrichtigen, wenn verfügbar: ${w.benachrichtigen ? "ja" : "nein"}`]
    .filter((z, i, a) => !(z === "" && a[i - 1] === ""))
    .join("\n");
}

/**
 * Die Mail an FEEDBACK_TO. Der Absender steht nur drin, wenn er benachrichtigt
 * werden will; dann ist er zugleich Reply-To, damit „ist jetzt drin" eine
 * Antwort auf genau diese Mail sein kann.
 */
export function renderKommuneWunschMail(
  wunsch: KommuneWunsch,
  session: { name: string; email: string },
): { subject: string; html: string; text: string; replyTo?: string } {
  // Die Eingabe ist nutzergesteuert: CRLF im Betreff wäre Header-Salat.
  const sa = storyalarmGebiete(wunsch);
  const einzeilig = (sa || wunsch.text).replace(/\s+/g, " ");
  const kurz = einzeilig.length > 80 ? `${einzeilig.slice(0, 79)}…` : einzeilig;
  const subject = `[Ratsmonitor] ${wunsch.quelle === "storyalarm" ? "Storyalarm-Wunsch" : "Kommunen-Wunsch"}: ${kurz}`;

  const absender = wunsch.benachrichtigen ? `${session.name} <${session.email}>` : null;
  const benachrichtigung = absender
    ? `Ja, bitte ${absender} informieren, sobald die Kommunen verfügbar sind.`
    : "Nein, ohne Absender eingereicht.";

  const herkunft = wunsch.quelle === "storyalarm" ? "aus dem Storyalarm" : "aus dem Gebiets-Fenster";
  const text = [
    `Neuer Kommunen-Wunsch ${herkunft}.`,
    "",
    wunsch.gebiet ? `Offener Reiter: ${wunsch.gebiet}` : null,
    sa ? `Storyalarm gewünscht für: ${sa}` : null,
    "",
    wunsch.text ? "Gewünschte Kommunen:" : null,
    wunsch.text || null,
    "",
    `Benachrichtigung: ${benachrichtigung}`,
    "",
    "Der Wunsch steht auch in der Feedback-Übersicht (/feedback).",
  ]
    .filter((z) => z !== null)
    .join("\n");

  const html = `<div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; font-size: 14px; line-height: 1.5; color: #111;">
  <p>Neuer Kommunen-Wunsch ${herkunft}.</p>
  ${wunsch.gebiet ? `<p style="color:#555;">Offener Reiter: ${escapeHtml(wunsch.gebiet)}</p>` : ""}
  ${sa ? `<p><b>Storyalarm gewünscht für:</b> ${escapeHtml(sa)}</p>` : ""}
  ${wunsch.text ? `<p style="margin-bottom:4px;"><b>Gewünschte Kommunen:</b></p>
  <div style="white-space: pre-wrap; word-break: break-word; background: #f0f9ff; border-left: 3px solid #3b82f6; padding: 12px 14px; border-radius: 4px;">${escapeHtml(wunsch.text)}</div>` : ""}
  <p><b>Benachrichtigung:</b> ${escapeHtml(benachrichtigung)}</p>
  <p style="color:#555;">Der Wunsch steht auch in der Feedback-Übersicht (/feedback).</p>
</div>`;

  return { subject, html, text, ...(absender ? { replyTo: session.email } : {}) };
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
