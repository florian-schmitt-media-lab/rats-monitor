// lib/feedback-email.ts
//
// Baut aus einem FeedbackPayload eine strukturierte Mail an den Entwickler.
// Layout ist "Wichtiges oben, Details unten" — die eigentliche Feedback-Nachricht
// steht groß ganz oben, darunter Absender, Filter/Ansicht, Screenshot-Hinweis,
// Browser-Infos und Breadcrumbs.
//
// Bewusst self-contained (eigene Kopien der kleinen Helfer aus email-template.ts),
// damit das Feedback-Feature nichts aus dem error-reporting-Modul exportieren muss.
//
// Die Nachricht (und viele weitere Felder) kommen über den öffentlichen
// /api/feedback-Endpoint rein, sind also angreifer-kontrolliert → überall
// escapen/sanitizen.

import type { MailBezug } from "@/lib/mail-feedback/bezug";

export type Breadcrumb = {
  t: number; // Timestamp (ms since epoch)
  type: "click" | "navigation" | "console" | "action" | "network";
  category?: string;
  message: string;
  data?: Record<string, unknown>;
};

export type FeedbackPayload = {
  message: string; // Pflicht — der Feedback-Text
  // Automatisch geloggte Zusammenfassungs-Vorgänge tragen einen type (Badge in
  // der /feedback-Übersicht) + die betroffene Vorlage; normales Redakteur-
  // Feedback lässt beide Felder weg. "summary-erstellung" ist die erstmalige
  // Erzeugung auf Zuruf (Archiv-Vorlagen, die der stündliche Lauf auslässt),
  // "summary-regeneration" das Neuerstellen einer vorhandenen Fassung.
  // "kommune-wunsch" kommt aus dem Gebiets-Fenster (lib/kommune-wunsch.ts),
  // "mail-feedback" vom Knopf „Feedback zu dieser Mail geben" einer Abo-Mail
  // (dann steht `mail` daneben, serverseitig ermittelt, lib/mail-feedback).
  type?: "summary-regeneration" | "summary-erstellung" | "kommune-wunsch" | "mail-feedback";
  mail?: MailBezug;
  vorlageId?: string;
  name?: string; // optionaler Name des Redakteurs
  email?: string; // optionale E-Mail (wird als Reply-To genutzt)
  hasScreenshot?: boolean; // ob ein Screenshot-Anhang vorhanden ist
  url?: string;
  shareUrl?: string; // URL mit dem teilbaren Filter-Query
  timestamp?: string; // ISO
  environment?: string;
  userAgent?: string;
  viewport?: { width: number; height: number };
  screen?: { width: number; height: number };
  locale?: string;
  timezone?: string;
  connection?: string;
  referrer?: string;
  filters?: string[]; // menschenlesbare Filter-Zeilen (vom Client bereits formatiert)
  // `sitzungen` = zusaetzlich getroffene Sitzungsdokumente (nur bei aktiver
  // Suche > 0). Ohne das Feld laese die Mail "27 von 3.940 angezeigt", waehrend
  // der Redakteur 38 Karten vor sich hatte.
  counts?: { shown: number; total: number; sitzungen?: number };
  breadcrumbs?: Breadcrumb[];
  build?: { commitSha?: string; deployUrl?: string };
};

export function renderFeedbackEmail(
  payload: FeedbackPayload,
  options: { appName: string; mailAnsehenUrl?: string },
): { subject: string; html: string; text: string } {
  const { appName, mailAnsehenUrl } = options;
  const when = payload.timestamp ? new Date(payload.timestamp) : new Date();
  const shortMessage = truncate(payload.message || "", 80);

  // Subject aus Newlines säubern: die message ist über den öffentlichen
  // /api/feedback-Endpoint angreifer-kontrolliert, CRLF im Subject könnte sonst
  // Header-Injection/seltsame Darstellung verursachen.
  const marke = payload.mail ? "[Feedback zur Mail]" : "[Feedback]";
  const subject = `${marke} ${appName} — ${shortMessage}`.replace(/[\r\n]+/g, " ");

  const html = buildHtml(payload, appName, when, mailAnsehenUrl);
  const text = buildText(payload, appName, when, mailAnsehenUrl);

  return { subject, html, text };
}

const MAIL_ART_LABEL: Record<NonNullable<MailBezug["art"]>, string> = {
  thema: "Themen-Abo",
  person: "Personen-Abo",
  gremium: "Gremien-Abo",
  storyalarm: "Storyalarm",
};

/** Die Zeilen der Sektion „Abo-Mail" als [Etikett, Wert], für Mail-HTML,
 *  Mail-Text und die Übersicht unter /feedback. */
export function mailZeilen(mail: MailBezug): [string, string][] {
  const zeilen: [string, string][] = [];
  if (mail.ohneBezug) {
    zeilen.push(["Hinweis", "Aus einer Abo-Mail, aber ohne gültigen Bezug (Token fehlt oder ist abgeschnitten)"]);
  }
  if (mail.abzugFehlt) {
    zeilen.push(["Hinweis", "Abzug der Mail nicht gefunden (abgelaufen oder nicht geschrieben)"]);
  }
  if (mail.betreff) zeilen.push(["Betreff", mail.betreff]);
  if (mail.art) {
    zeilen.push(["Art", MAIL_ART_LABEL[mail.art] + (mail.takt ? ` (${mail.takt})` : "")]);
  }
  if (mail.gesendet) zeilen.push(["Gesendet", berlin(mail.gesendet)]);
  if (mail.empfaenger) zeilen.push(["Empfänger", mail.empfaenger]);
  if (mail.angemeldetAls) zeilen.push(["Angemeldet als", mail.angemeldetAls]);
  for (const a of mail.abos ?? []) zeilen.push(["Abo", `${a.titel || "(ohne Titel)"} (${a.aboId})`]);
  if (mail.mailId) zeilen.push(["Mail-Id", mail.mailId]);
  return zeilen;
}

function berlin(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("de-DE", {
    timeZone: "Europe/Berlin",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d);
}

function buildHtml(
  payload: FeedbackPayload,
  appName: string,
  when: Date,
  mailAnsehenUrl?: string,
): string {
  const sections: string[] = [];

  // (1) Die eigentliche Nachricht — groß, ganz oben.
  sections.push(section("Nachricht", `
    <div style="font-size: 16px; line-height: 1.5; white-space: pre-wrap; word-break: break-word; background: #f0f9ff; border-left: 3px solid #3b82f6; padding: 14px 16px; border-radius: 4px;">${escapeHtml(payload.message || "(leer)")}</div>
  `));

  // (1b) Die Abo-Mail, aus der das Feedback kam
  if (payload.mail) {
    const rows = mailZeilen(payload.mail)
      .map(
        ([k, v]) =>
          `<tr><td style="padding: 2px 12px 2px 0; color: #666; vertical-align: top;">${escapeHtml(k)}</td><td style="padding: 2px 0; word-break: break-word;">${escapeHtml(v)}</td></tr>`,
      )
      .join("");
    const link = mailAnsehenUrl
      ? `<div style="font-size: 14px; margin-top: 8px;"><a href="${escapeHtml(mailAnsehenUrl)}" style="color: #3b82f6;">Mail ansehen, wie sie verschickt wurde</a></div>`
      : "";
    sections.push(
      section("Abo-Mail", `<table style="font-size: 14px; border-collapse: collapse;">${rows}</table>${link}`),
    );
  }

  // (2) Absender
  const name = (payload.name || "").trim();
  const email = (payload.email || "").trim();
  let absenderHtml: string;
  if (name || email) {
    const parts: string[] = [];
    if (name) parts.push(`<strong>${escapeHtml(name)}</strong>`);
    if (email) {
      parts.push(
        `<a href="mailto:${escapeHtml(email)}" style="color: #3b82f6;">${escapeHtml(email)}</a>`,
      );
    }
    absenderHtml = `<div style="font-size: 14px;">${parts.join(" · ")}</div>`;
  } else {
    absenderHtml = `<div style="font-size: 14px; color: #888;">anonym</div>`;
  }
  sections.push(section("Absender", absenderHtml));

  // (3) Filter / Ansicht
  const filters = Array.isArray(payload.filters)
    ? payload.filters.filter((f) => typeof f === "string" && f.trim())
    : [];
  const filterRows = filters.length
    ? `<ul style="margin: 0; padding-left: 18px; font-size: 14px;">${filters
        .map((f) => `<li style="padding: 1px 0;">${escapeHtml(f)}</li>`)
        .join("")}</ul>`
    : `<div style="font-size: 14px; color: #888;">Keine Filter aktiv</div>`;
  const countsHtml = payload.counts
    ? `<div style="font-size: 13px; color: #666; margin-top: 6px;">${countsLine(payload.counts)}</div>`
    : "";
  const linkRows = `
    ${payload.url ? `<div style="font-size: 13px; margin-top: 8px;"><span style="color: #666;">URL:</span> <a href="${escapeHtml(payload.url)}" style="color: #3b82f6; word-break: break-all;">${escapeHtml(payload.url)}</a></div>` : ""}
    ${payload.shareUrl ? `<div style="font-size: 13px; margin-top: 4px;"><span style="color: #666;">Geteilter Filter:</span> <a href="${escapeHtml(payload.shareUrl)}" style="color: #3b82f6; word-break: break-all;">${escapeHtml(payload.shareUrl)}</a></div>` : ""}
  `;
  sections.push(section("Filter / Ansicht", `${filterRows}${countsHtml}${linkRows}`));

  // (4) Screenshot-Hinweis (nur wenn vorhanden)
  if (payload.hasScreenshot) {
    sections.push(section("Anhang", `
      <div style="font-size: 14px; color: #10b981;">📎 Screenshot im Anhang (screenshot.*)</div>
    `));
  }

  // (5) Browser
  sections.push(section("Browser", `
    <table style="font-size: 13px; border-collapse: collapse;">
      <tr><td style="padding: 2px 12px 2px 0; color: #666;">User-Agent</td><td style="padding: 2px 0; word-break: break-all;">${escapeHtml(payload.userAgent || "(unbekannt)")}</td></tr>
      ${payload.viewport ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Viewport</td><td style="padding: 2px 0;">${num(payload.viewport.width)} × ${num(payload.viewport.height)}</td></tr>` : ""}
      ${payload.screen ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Screen</td><td style="padding: 2px 0;">${num(payload.screen.width)} × ${num(payload.screen.height)}</td></tr>` : ""}
      ${payload.locale ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Locale</td><td style="padding: 2px 0;">${escapeHtml(payload.locale)}</td></tr>` : ""}
      ${payload.timezone ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Timezone</td><td style="padding: 2px 0;">${escapeHtml(payload.timezone)}</td></tr>` : ""}
      ${payload.connection ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Connection</td><td style="padding: 2px 0;">${escapeHtml(payload.connection)}</td></tr>` : ""}
      ${payload.referrer ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Referrer</td><td style="padding: 2px 0;"><code>${escapeHtml(payload.referrer)}</code></td></tr>` : ""}
    </table>
  `));

  // (6) Breadcrumbs
  if (payload.breadcrumbs && payload.breadcrumbs.length > 0) {
    sections.push(
      section(`Breadcrumbs (${payload.breadcrumbs.length})`, renderBreadcrumbsHtml(payload.breadcrumbs)),
    );
  }

  return `<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>Feedback: ${escapeHtml(appName)}</title></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; color: #111; max-width: 800px; margin: 0 auto; padding: 24px;">
  <div style="border-bottom: 2px solid #e5e5e5; padding-bottom: 12px; margin-bottom: 20px;">
    <div style="font-size: 12px; color: #666; text-transform: uppercase; letter-spacing: 0.5px;">Feedback — ${escapeHtml(appName)}</div>
    <div style="font-size: 18px; margin-top: 4px;"><strong>${escapeHtml(truncate(payload.message || "", 120))}</strong></div>
  </div>
  ${sections.join("\n")}
  <div style="margin-top: 32px; padding-top: 16px; border-top: 1px solid #e5e5e5; font-size: 12px; color: #888;">
    ${when.toISOString()} · Env: ${escapeHtml(payload.environment || "(unbekannt)")}${payload.build?.commitSha ? ` · Commit ${escapeHtml(payload.build.commitSha.slice(0, 7))}` : ""}${payload.build?.deployUrl ? ` · ${escapeHtml(payload.build.deployUrl)}` : ""}
    <br>Automatisch generiert aus dem Feedback-Formular des Ratsmonitors.
  </div>
</body>
</html>`;
}

function renderBreadcrumbsHtml(breadcrumbs: Breadcrumb[]): string {
  const rows = breadcrumbs
    .map((b) => {
      const time = new Date(b.t).toISOString().slice(11, 23); // HH:MM:SS.mmm
      const color = crumbColor(b.type);
      const dataStr =
        b.data && Object.keys(b.data).length > 0
          ? ` <span style="color: #888; font-size: 11px;">${escapeHtml(safeStringify(b.data, { maxLen: 200 }))}</span>`
          : "";
      return `<tr>
      <td style="padding: 4px 8px 4px 0; color: #888; font-family: ui-monospace, monospace; font-size: 11px; white-space: nowrap; vertical-align: top;">${time}</td>
      <td style="padding: 4px 8px 4px 0; vertical-align: top;"><span style="display: inline-block; padding: 1px 6px; background: ${color}; color: white; border-radius: 3px; font-size: 10px; text-transform: uppercase;">${escapeHtml(b.type)}</span></td>
      <td style="padding: 4px 0; font-size: 13px; word-break: break-word;">${escapeHtml(b.message)}${dataStr}</td>
    </tr>`;
    })
    .join("");

  return `<table style="width: 100%; border-collapse: collapse;">${rows}</table>`;
}

function crumbColor(type: Breadcrumb["type"]): string {
  switch (type) {
    case "click":
      return "#3b82f6";
    case "navigation":
      return "#8b5cf6";
    case "console":
      return "#f59e0b";
    case "action":
      return "#10b981";
    case "network":
      return "#ef4444";
    default:
      return "#6b7280";
  }
}

function buildText(
  payload: FeedbackPayload,
  appName: string,
  when: Date,
  mailAnsehenUrl?: string,
): string {
  const parts: string[] = [];
  parts.push(`Feedback — ${appName}`);
  parts.push("");
  parts.push(payload.message || "(leer)");
  parts.push("");

  if (payload.mail) {
    parts.push("--- Abo-Mail ---");
    for (const [k, v] of mailZeilen(payload.mail)) parts.push(`${k}: ${v}`);
    if (mailAnsehenUrl) parts.push(`Mail ansehen: ${mailAnsehenUrl}`);
    parts.push("");
  }

  const name = (payload.name || "").trim();
  const email = (payload.email || "").trim();
  parts.push(`Absender: ${name || email ? [name, email].filter(Boolean).join(" · ") : "anonym"}`);
  parts.push("");

  const filters = Array.isArray(payload.filters)
    ? payload.filters.filter((f) => typeof f === "string" && f.trim())
    : [];
  parts.push("--- Filter / Ansicht ---");
  if (filters.length) {
    for (const f of filters) parts.push(`- ${f}`);
  } else {
    parts.push("Keine Filter aktiv");
  }
  if (payload.counts) {
    parts.push(countsLine(payload.counts));
  }
  if (payload.url) parts.push(`URL: ${payload.url}`);
  if (payload.shareUrl) parts.push(`Geteilter Filter: ${payload.shareUrl}`);
  parts.push("");

  if (payload.hasScreenshot) {
    parts.push("Anhang: Screenshot im Anhang (screenshot.*)");
    parts.push("");
  }

  parts.push("--- Browser ---");
  parts.push(`User-Agent: ${payload.userAgent || "(unbekannt)"}`);
  if (payload.viewport) parts.push(`Viewport: ${num(payload.viewport.width)} × ${num(payload.viewport.height)}`);
  if (payload.screen) parts.push(`Screen: ${num(payload.screen.width)} × ${num(payload.screen.height)}`);
  if (payload.locale) parts.push(`Locale: ${payload.locale}`);
  if (payload.timezone) parts.push(`Timezone: ${payload.timezone}`);
  if (payload.connection) parts.push(`Connection: ${payload.connection}`);
  if (payload.referrer) parts.push(`Referrer: ${payload.referrer}`);
  parts.push("");

  if (payload.breadcrumbs?.length) {
    parts.push(`--- Breadcrumbs (${payload.breadcrumbs.length}) ---`);
    for (const b of payload.breadcrumbs) {
      const time = new Date(b.t).toISOString().slice(11, 23);
      const dataStr = b.data && Object.keys(b.data).length ? ` ${safeStringify(b.data, { maxLen: 200 })}` : "";
      parts.push(`${time} [${b.type}] ${b.message}${dataStr}`);
    }
    parts.push("");
  }

  parts.push(`${when.toISOString()} · Env: ${payload.environment || "(unbekannt)"}${payload.build?.commitSha ? ` · Commit ${payload.build.commitSha.slice(0, 7)}` : ""}`);

  return parts.join("\n");
}

function section(title: string, contentHtml: string): string {
  return `
    <div style="margin-top: 20px;">
      <h3 style="font-size: 14px; text-transform: uppercase; letter-spacing: 0.5px; color: #444; margin: 0 0 8px 0;">${escapeHtml(title)}</h3>
      ${contentHtml}
    </div>
  `;
}

function escapeHtml(input: string): string {
  return String(input)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Erzwingt eine endliche Zahl für die HTML-Ausgabe. viewport/screen/counts sind
// zwar als number typisiert, kommen aber über den öffentlichen Endpoint als
// beliebiges JSON rein — ohne Coercion wäre `${payload.viewport.width}` ein
// HTML-Injection-Sink.
function num(value: unknown): number | string {
  return typeof value === "number" && Number.isFinite(value) ? value : "?";
}

// "27 von 3940 angezeigt" bzw. bei aktiver Suche zusaetzlich "+ 11 Protokolle".
// Eine Stelle fuer HTML- und Text-Fassung, damit beide nicht auseinanderlaufen.
function countsLine(counts: { shown: number; total: number; sitzungen?: number }): string {
  const base = `${num(counts.shown)} von ${num(counts.total)} angezeigt`;
  const s = counts.sitzungen;
  return typeof s === "number" && s > 0 ? `${base} + ${num(s)} Protokolle` : base;
}

function truncate(input: string, max: number): string {
  if (!input) return "";
  if (input.length <= max) return input;
  return input.slice(0, max - 1) + "…";
}

function safeStringify(value: unknown, { maxLen = 4000 }: { maxLen?: number } = {}): string {
  try {
    const seen = new WeakSet();
    const json = JSON.stringify(
      value,
      (_key, val) => {
        if (typeof val === "object" && val !== null) {
          if (seen.has(val)) return "[Circular]";
          seen.add(val);
        }
        if (typeof val === "bigint") return val.toString() + "n";
        if (typeof val === "function") return `[Function ${val.name || "anonymous"}]`;
        return val;
      },
      2,
    );
    return truncate(json ?? String(value), maxLen);
  } catch {
    return "(unserializable)";
  }
}
