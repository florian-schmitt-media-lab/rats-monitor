// app/api/feedback/route.ts
//
// Empfängt POST-Requests vom Feedback-Formular (Text + optionaler annotierter
// Screenshot) und verschickt eine ausführliche Debug-Mail via Resend, mit dem
// Screenshot als Anhang.
//
// Endpoint mit breitem Zugang (jede angemeldete Person) → dieselbe
// Härtung wie /api/report-error: In-Memory-Dedup, globale Notbremse gegen
// Cost-Amplification, Body-Size-Cap, Eingabe-Kappung, RESEND_API_KEY-Guard,
// never-throw catch.

import { NextRequest, NextResponse } from "next/server";
import { randomUUID } from "crypto";
import { Resend } from "resend";
import { renderFeedbackEmail, type FeedbackPayload } from "@/lib/feedback-email";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { saveFeedback, isFeedbackStoreConfigured } from "@/lib/feedback-store";
import { newFeedbackId } from "@/lib/feedback-record";
import { parseRecipients } from "@/lib/mail-recipients";
import { getUserSession } from "@/lib/user-session";
import { ermittleMailBezug } from "@/lib/mail-feedback/bezug";
import { leseMailAbzug } from "@/lib/mail-feedback/abzug-store";
import { mailAnsehenUrl as baueMailAnsehenUrl } from "@/lib/mail-feedback/ansicht";

const FROM = process.env.FEEDBACK_FROM || "feedback@example.org";
// FEEDBACK_TO darf mehrere Empfänger tragen (komma-separiert).
const TO = parseRecipients(
  process.env.FEEDBACK_TO || process.env.ERROR_REPORT_TO || "absender@example.org",
);
const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || "Ratsmonitor Explorer";

// Dedup-Cache: key = `${message}::${url}`. Kurzes Fenster — Feedback ist
// deutlich seltener als Fehler, ein Doppel-Klick soll aber keine zwei Mails
// erzeugen. Pro Serverless-Instanz (reicht, Resend-Quota greift accountweit).
const dedupCache = new Map<string, { count: number; firstSeen: number; lastSeen: number }>();
const DEDUP_WINDOW_MS = 30_000;

// Globale Notbremse gegen Cost-Amplification: Der Endpoint ist öffentlich, das
// Per-Message-Dedup lässt sich durch Variieren der Message umgehen. Deshalb ein
// hartes Limit über ALLE Keys: max. N Mails pro rollendem Fenster.
const MAX_MAILS_PER_WINDOW = 30;
const RATE_WINDOW_MS = 10 * 60_000; // 10 Minuten
const sentTimestamps: number[] = [];

// Obergrenzen für die (unauthentifizierte) Eingabe. Größer als bei report-error,
// weil der Screenshot als Data-URL im Body steckt (Vercels Plattform-Limit liegt
// bei ~4,5 MB).
const MAX_BODY_BYTES = 4 * 1024 * 1024; // 4 MB
const MAX_MESSAGE_LEN = 5_000;
const MAX_NAME_LEN = 200;
const MAX_EMAIL_LEN = 200;
const MAX_BREADCRUMBS = 50;
const MAX_FILTERS = 40;

// Screenshot: nur diese Data-URL-Formen akzeptieren, decodiert max. ~3,5 MB.
const SCREENSHOT_RE = /^data:image\/(png|jpeg|webp);base64,/;
const MAX_SCREENSHOT_BYTES = Math.floor(3.5 * 1024 * 1024);

// Simpler E-Mail-Check für die Reply-To-Entscheidung (nicht zur Validierung im
// engeren Sinn — nur, ob es sinnvoll als Reply-To taugt).
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function globalRateOk(): boolean {
  const now = Date.now();
  while (sentTimestamps.length && now - sentTimestamps[0] > RATE_WINDOW_MS) {
    sentTimestamps.shift();
  }
  if (sentTimestamps.length >= MAX_MAILS_PER_WINDOW) return false;
  sentTimestamps.push(now);
  return true;
}

function shouldSend(key: string): { send: boolean; duplicateCount: number } {
  const now = Date.now();
  const existing = dedupCache.get(key);

  for (const [k, v] of dedupCache.entries()) {
    if (now - v.lastSeen > DEDUP_WINDOW_MS) dedupCache.delete(k);
  }

  if (!existing) {
    dedupCache.set(key, { count: 1, firstSeen: now, lastSeen: now });
    return { send: true, duplicateCount: 0 };
  }

  existing.count += 1;
  existing.lastSeen = now;
  return { send: false, duplicateCount: existing.count };
}

type FeedbackRequestBody = Partial<FeedbackPayload> & {
  screenshot?: unknown;
  /** Token des Knopfs „Feedback zu dieser Mail geben" (lib/mail-feedback). */
  mailToken?: unknown;
};

// Prüft und decodiert eine Screenshot-Data-URL. Gibt null zurück, wenn nichts
// Brauchbares dabei ist (falsches Format, zu groß, kaputtes base64).
function parseScreenshot(
  raw: unknown,
): { ext: "png" | "jpeg" | "webp"; base64: string } | null {
  if (typeof raw !== "string") return null;
  const match = SCREENSHOT_RE.exec(raw);
  if (!match) return null;
  const ext = match[1] as "png" | "jpeg" | "webp";
  const base64 = raw.slice(match[0].length);
  if (!base64) return null;
  // Grobe Größenschätzung aus der base64-Länge (4 chars ≈ 3 bytes), vor dem
  // teureren Buffer-Decode.
  const approxBytes = Math.floor((base64.length * 3) / 4);
  if (approxBytes > MAX_SCREENSHOT_BYTES) return null;
  let buf: Buffer;
  try {
    buf = Buffer.from(base64, "base64");
  } catch {
    return null;
  }
  if (buf.length === 0 || buf.length > MAX_SCREENSHOT_BYTES) return null;
  return { ext, base64 };
}

export async function POST(request: NextRequest) {
  try {
    // Body-Größe früh begrenzen (öffentlicher Endpoint).
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ ok: false, reason: "payload-too-large" }, { status: 413 });
    }

    let body: FeedbackRequestBody;
    try {
      body = JSON.parse(raw) as FeedbackRequestBody;
    } catch {
      return NextResponse.json({ ok: false, reason: "invalid-json" }, { status: 400 });
    }

    const message = typeof body?.message === "string" ? body.message.trim() : "";
    if (!message) {
      return NextResponse.json({ ok: false, reason: "invalid-payload" }, { status: 400 });
    }

    // Screenshot verarbeiten (nur valide Data-URLs), Rest des Payloads NICHT mit
    // dem rohen Screenshot-String weiterreichen.
    const screenshot = parseScreenshot(body.screenshot);

    // Eingabe kappen/clampen, damit Mail-Größe + Dedup-Key beschränkt bleiben.
    const name =
      typeof body.name === "string" ? body.name.slice(0, MAX_NAME_LEN) : undefined;
    const email =
      typeof body.email === "string" ? body.email.trim().slice(0, MAX_EMAIL_LEN) : undefined;
    const filters = Array.isArray(body.filters)
      ? body.filters.filter((f): f is string => typeof f === "string").slice(0, MAX_FILTERS)
      : undefined;
    const breadcrumbs = Array.isArray(body.breadcrumbs)
      ? body.breadcrumbs.slice(-MAX_BREADCRUMBS)
      : undefined;

    const payload: FeedbackPayload = {
      message: message.slice(0, MAX_MESSAGE_LEN),
      name,
      email,
      hasScreenshot: screenshot !== null,
      url: typeof body.url === "string" ? body.url : undefined,
      shareUrl: typeof body.shareUrl === "string" ? body.shareUrl : undefined,
      timestamp: typeof body.timestamp === "string" ? body.timestamp : undefined,
      environment: typeof body.environment === "string" ? body.environment : undefined,
      userAgent: typeof body.userAgent === "string" ? body.userAgent : undefined,
      viewport: body.viewport,
      screen: body.screen,
      locale: typeof body.locale === "string" ? body.locale : undefined,
      timezone: typeof body.timezone === "string" ? body.timezone : undefined,
      connection: typeof body.connection === "string" ? body.connection : undefined,
      referrer: typeof body.referrer === "string" ? body.referrer : undefined,
      filters,
      counts: body.counts,
      breadcrumbs,
      build: body.build,
    };

    // Feedback aus einer Abo-Mail: den Bezug NUR serverseitig aus dem
    // signierten Token und dem Abzug im privaten Bucket bauen, nie aus dem
    // Body. Wer angemeldet ist, kommt aus der Session.
    // Ein leeres oder ungültiges Token (Mail ohne Secret, vom Mailprogramm
    // abgeschnitten) bleibt Feedback zu einer Mail, nur ohne Bezug.
    if (typeof body.mailToken === "string") {
      const session = await getUserSession();
      const mail = await ermittleMailBezug(body.mailToken.slice(0, 2000), {
        secret: (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim(),
        lese: leseMailAbzug,
        angemeldetAls: session?.email,
      });
      payload.type = "mail-feedback";
      payload.mail = mail ?? {
        mailId: "",
        ohneBezug: true,
        ...(session?.email ? { angemeldetAls: session.email } : {}),
      };
      // Der Dialog fragt im Mail-Modus nicht nach Name und Adresse: die
      // Session kennt sie, und so kann der Betreiber direkt antworten (Reply-To).
      payload.name ??= session?.name || undefined;
      payload.email ??= session?.email || undefined;
    }

    // Dedup als Anti-Doppel-Submit für die GESAMTE Verarbeitung (nicht nur Mail):
    // ein Doppelklick soll weder zwei Objekte anlegen noch zwei Mails schicken.
    const dedupKey = `${payload.message}::${payload.url ?? ""}`;
    const { send: firstSubmission, duplicateCount } = shouldSend(dedupKey);
    if (!firstSubmission) {
      return NextResponse.json({ ok: true, deduplicated: true, duplicateCount });
    }

    // (1) Primär: Feedback im privaten Bucket persistieren (JSON + Screenshot).
    // Eigene Failure-Domain — ein Speicher-Fehler darf die Mail nicht killen.
    let persisted = false;
    let persistErr: unknown = null;
    const id = newFeedbackId(Date.now(), randomUUID().slice(0, 8));
    if (isFeedbackStoreConfigured()) {
      try {
        const shot = screenshot
          ? { ext: screenshot.ext, buffer: Buffer.from(screenshot.base64, "base64") }
          : null;
        await saveFeedback(payload, shot, { id, receivedAt: new Date().toISOString() });
        persisted = true;
      } catch (err) {
        persistErr = err;
        console.error("[feedback] persist to GCS failed:", err);
      }
    } else {
      console.warn("[feedback] FEEDBACK_GCS_BUCKET not set — skipping persistence");
    }

    // (2) Zusätzlich: Benachrichtigungs-Mail via Resend (best effort, rate-limited).
    // Läuft unabhängig von der Persistenz und umgekehrt.
    let mailed = false;
    const apiKey = process.env.RESEND_API_KEY;
    if (!apiKey) {
      console.error("[feedback] RESEND_API_KEY not set — skipping mail");
    } else if (!globalRateOk()) {
      console.warn("[feedback] global rate limit hit — skipping notification mail");
    } else {
      try {
        const resend = new Resend(apiKey);
        // Der Abzug der Mail ist nur über das gespeicherte Feedback abrufbar.
        const mailAnsehenUrl =
          payload.mail?.mailId && !payload.mail.abzugFehlt && persisted
            ? baueMailAnsehenUrl(id)
            : undefined;
        const { subject, html, text } = renderFeedbackEmail(payload, {
          appName: APP_NAME,
          mailAnsehenUrl,
        });
        // Resend v6 Attachment: content akzeptiert einen base64-String (ohne den
        // `data:`-Prefix) oder einen Buffer.
        const attachments = screenshot
          ? [{ filename: `screenshot.${screenshot.ext}`, content: screenshot.base64 }]
          : undefined;
        const replyTo =
          payload.email && EMAIL_RE.test(payload.email) ? payload.email : undefined;
        const { error } = await resend.emails.send({
          from: FROM,
          to: TO,
          subject,
          html,
          text,
          ...(replyTo ? { replyTo } : {}),
          ...(attachments ? { attachments } : {}),
        });
        if (error) {
          console.error("[feedback] Resend failed:", error);
        } else {
          mailed = true;
        }
      } catch (err) {
        console.error("[feedback] Resend threw:", err);
      }
    }

    // Wenn WEDER gespeichert NOCH gemailt: das Feedback ginge verloren → als
    // Serverfehler behandeln (apiServerError im catch mailt einen Alarm + gibt
    // 500 zurück, der Client zeigt dann "später erneut versuchen").
    if (!persisted && !mailed) {
      throw persistErr ?? new Error("feedback not persisted and not mailed");
    }

    return NextResponse.json({ ok: true, persisted, mailed });
  } catch (err) {
    return apiServerError(err, request, { route: "feedback" });
  }
}
