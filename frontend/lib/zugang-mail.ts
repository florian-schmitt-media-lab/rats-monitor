// Die beiden Mails rund um eine Zugangsanfrage, reines Rendering:
// - an den Betreiber, wenn sich jemand mit einer nicht freigeschalteten Adresse
//   anmelden wollte (Knöpfe auf die Bestätigungsseite /zugang/freischalten);
// - an die Person, sobald sie freigeschaltet ist.
// Links entstehen aus APP_BASE_URL, nie aus dem Host-Header der Anfrage.

import type { FreigabeArt } from "./zugang-anfrage";

const APP_STANDARD = "https://ratsmonitor.example.org";

export function appBasis(basis = process.env.APP_BASE_URL): string {
  return (basis || APP_STANDARD).replace(/\/+$/, "");
}

export function freischaltUrl(token: string, basis = process.env.APP_BASE_URL): string {
  return `${appBasis(basis)}/zugang/freischalten?t=${encodeURIComponent(token)}`;
}

export function anmeldeUrl(basis = process.env.APP_BASE_URL): string {
  return `${appBasis(basis)}/anmelden`;
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function zeitBerlin(d: Date): string {
  const f = new Intl.DateTimeFormat("de-DE", {
    timeZone: "Europe/Berlin",
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
  return `${f.format(d)} Uhr`;
}

const RAHMEN = "font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; font-size: 15px; line-height: 1.5; color: #111;";
const KNOPF = "display:inline-block; background:#12343B; color:#fff; text-decoration:none; padding:10px 16px; border-radius:6px; font-weight:600;";
const KNOPF_LEISE = "display:inline-block; color:#12343B; text-decoration:underline; padding:10px 0;";

export type Mail = { subject: string; html: string; text: string; replyTo?: string };

export function renderAnfrageMail(a: {
  email: string;
  name: string;
  domain: string;
  freemail: boolean;
  /** Wartende dieser Domain samt dieser Adresse. */
  wartend: number;
  zeit: Date;
  linkDomain: string | null;
  linkAdresse: string;
}): Mail {
  const subject = `Ratsmonitor: Zugang angefragt für ${a.domain}`.replace(/[\r\n]+/g, " ");
  const wer = a.name ? `${a.name} (${a.email})` : a.email;
  const wartend = a.wartend > 1 ? `Von ${a.domain} warten damit ${a.wartend} Adressen.` : null;
  const domainKnopf = a.linkDomain && !a.freemail;

  const text = [
    `${wer} wollte sich am ${zeitBerlin(a.zeit)} anmelden. ${a.domain} ist nicht freigeschaltet.`,
    wartend,
    "",
    domainKnopf ? `${a.domain} freischalten: ${a.linkDomain}` : null,
    `Nur ${a.email} freischalten: ${a.linkAdresse}`,
    "",
    "Die Person bekommt nach der Freischaltung automatisch eine Mail. Die Links gelten 30 Tage.",
  ]
    .filter((z) => z !== null)
    .join("\n");

  const html = `<div style="${RAHMEN}">
  <p><b>${escapeHtml(wer)}</b> wollte sich am ${escapeHtml(zeitBerlin(a.zeit))} anmelden. ${escapeHtml(a.domain)} ist nicht freigeschaltet.</p>
  ${wartend ? `<p>${escapeHtml(wartend)}</p>` : ""}
  <p>
    ${domainKnopf ? `<a href="${escapeHtml(a.linkDomain!)}" style="${KNOPF}">${escapeHtml(a.domain)} freischalten</a>&nbsp;&nbsp;` : ""}
    <a href="${escapeHtml(a.linkAdresse)}" style="${domainKnopf ? KNOPF_LEISE : KNOPF}">Nur diese Adresse freischalten</a>
  </p>
  <p style="color:#555;">Die Person bekommt nach der Freischaltung automatisch eine Mail. Die Links gelten 30 Tage.</p>
</div>`;

  return { subject, html, text, replyTo: a.email };
}

export function renderFreigabeMail(a: {
  email: string;
  art: FreigabeArt;
  domain: string;
  anmeldeUrl: string;
}): Mail {
  const was = a.art === "domain" ? `Adressen auf ${a.domain}` : `deine Adresse ${a.email}`;
  const subject = "Dein Zugang zum Ratsmonitor ist freigeschaltet";
  const text = [
    "Hallo,",
    "",
    `der Ratsmonitor ist jetzt für ${was} freigeschaltet. Du kannst dich hier anmelden:`,
    a.anmeldeUrl,
    "",
    "Viele Grüße",
    "Dein Ratsmonitor",
  ].join("\n");
  const html = `<div style="${RAHMEN}">
  <p>Hallo,</p>
  <p>der Ratsmonitor ist jetzt für ${escapeHtml(was)} freigeschaltet.</p>
  <p><a href="${escapeHtml(a.anmeldeUrl)}" style="${KNOPF}">Beim Ratsmonitor anmelden</a></p>
  <p>Viele Grüße<br>Dein Ratsmonitor</p>
</div>`;
  return { subject, html, text };
}
