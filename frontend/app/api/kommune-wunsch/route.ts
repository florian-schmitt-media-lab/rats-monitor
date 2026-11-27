// app/api/kommune-wunsch/route.ts
//
// „Fehlt dir eine Kommune?" aus dem Gebiets-Fenster: der Wunsch geht per Mail
// an FEEDBACK_TO (die Feedback-Empfänger) und landet als Eintrag vom Typ
// "kommune-wunsch" in /feedback. Seit dem Storyalarm auch dessen Wunsch „sag
// Bescheid, wenn es ihn für mein Gebiet gibt“ (`quelle: "storyalarm"`,
// `gebiete`); dann darf der Text fehlen. Die Fachlogik (Prüfen, Datensatz, Mail) liegt
// getestet in lib/kommune-wunsch.ts, hier steht nur der Kleber.
//
// Nur für Angemeldete: proxy.ts lässt ohne Session ohnehin niemanden durch, die
// eigene 401-Prüfung braucht die Route trotzdem, weil Name und E-Mail aus der
// Session kommen, nie aus dem Body.
//
// Speichern und Mailen sind getrennte Failure-Domains wie in /api/feedback:
// 500 nur, wenn der Wunsch weder gespeichert noch gemailt wurde.

import { NextRequest, NextResponse } from "next/server";
import { randomUUID } from "crypto";
import { Resend } from "resend";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { saveFeedback, isFeedbackStoreConfigured } from "@/lib/feedback-store";
import { newFeedbackId } from "@/lib/feedback-record";
import { parseRecipients } from "@/lib/mail-recipients";
import { getUserSession } from "@/lib/user-session";
import {
  buildKommuneWunschRecord,
  parseKommuneWunschBody,
  renderKommuneWunschMail,
  wunschVermerk,
} from "@/lib/kommune-wunsch";
import { aendereNutzerZustand, istNutzerStoreKonfiguriert } from "@/lib/storyalarm-nutzer-store";
import type { NutzerZustand } from "@/lib/storyalarm-nutzer";
import { createNutzerLimit } from "@/lib/nutzer-limit";

export const dynamic = "force-dynamic";

const FROM = process.env.FEEDBACK_FROM || "feedback@example.org";
// Dieselben Empfänger wie das Feedback: auf Production die Feedback-Empfänger.
const TO = parseRecipients(
  process.env.FEEDBACK_TO || process.env.ERROR_REPORT_TO || "absender@example.org",
);

const MAX_BODY_BYTES = 16 * 1024;
// Fünf Wünsche pro Stunde und Person sind reichlich; die Bremse fängt eine
// hängende Taste oder ein Skript ab, keine normale Nutzung.
const limit = createNutzerLimit({ windowMs: 60 * 60_000, max: 5 });

// Anti-Doppel-Submit: derselbe Wunsch derselben Person binnen 30 s zählt einmal.
// Ein Doppel bekommt nur dann „ok", wenn das Original schon angekommen ist.
// Läuft es noch, weiß niemand, ob es gelingt: dann 409 statt einer Zusage.
const DEDUP_WINDOW_MS = 30_000;
type Stand = "laeuft" | "angekommen";
const zuletzt = new Map<string, { t: number; stand: Stand }>();

function vorgaenger(key: string, now: number): Stand | null {
  for (const [k, v] of zuletzt) if (now - v.t > DEDUP_WINDOW_MS) zuletzt.delete(k);
  const v = zuletzt.get(key);
  if (v) return v.stand;
  zuletzt.set(key, { t: now, stand: "laeuft" });
  return null;
}

export async function POST(request: NextRequest) {
  // Der reservierte Dedup-Schlüssel: scheitert der Wunsch, wird er freigegeben.
  let reserviert: string | null = null;
  try {
    const session = await getUserSession();
    if (!session) {
      return NextResponse.json({ ok: false, reason: "nicht-angemeldet" }, { status: 401 });
    }

    // Nur echtes JSON: ein Formular von einer Nachbar-Subdomain (same-site, das
    // Cookie reist mit) kann nur text/plain, urlencoded oder multipart schicken.
    const typ = request.headers.get("content-type") ?? "";
    if (!typ.toLowerCase().startsWith("application/json")) {
      return NextResponse.json({ ok: false, reason: "unsupported-media-type" }, { status: 415 });
    }

    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ ok: false, reason: "payload-too-large" }, { status: 413 });
    }
    let body: unknown;
    try {
      body = JSON.parse(raw);
    } catch {
      return NextResponse.json({ ok: false, reason: "invalid-json" }, { status: 400 });
    }
    const wunsch = parseKommuneWunschBody(body);
    if (!wunsch.ok) {
      return NextResponse.json({ ok: false, reason: wunsch.reason }, { status: 400 });
    }

    const now = Date.now();
    // Erst das Limit, dann der Dedup-Eintrag: sonst bekäme ein Wunsch, der am
    // Limit abgewiesen wurde, beim zweiten Klick ein stilles „ok".
    const erlaubt = limit.consume(session.email, now);
    if (!erlaubt.allowed) {
      return NextResponse.json(
        { ok: false, reason: "limit" },
        { status: 429, headers: { "Retry-After": String(erlaubt.retryAfterSec) } },
      );
    }
    // Jedes Feld, das den Eintrag ändert, gehört in den Schlüssel: derselbe Text
    // mit anderem Häkchen ist ein anderer Wunsch, kein Doppelklick.
    const dedupKey = JSON.stringify([
      session.email,
      wunsch.text,
      wunsch.benachrichtigen,
      wunsch.gebiet,
      wunsch.quelle ?? null,
      wunsch.gebiete ?? [],
    ]);
    const doppel = vorgaenger(dedupKey, now);
    if (doppel === "angekommen") {
      return NextResponse.json({ ok: true, deduplicated: true });
    }
    if (doppel === "laeuft") {
      return NextResponse.json({ ok: false, reason: "laeuft-noch" }, { status: 409 });
    }
    reserviert = dedupKey;

    // (1) Ablage in /feedback (privater Bucket).
    let persisted = false;
    let persistErr: unknown = null;
    if (isFeedbackStoreConfigured()) {
      try {
        const record = buildKommuneWunschRecord(wunsch, session, {
          url: request.headers.get("referer") ?? undefined,
          timestamp: new Date(now).toISOString(),
        });
        await saveFeedback(record, null, {
          id: newFeedbackId(now, randomUUID().slice(0, 8)),
          receivedAt: new Date(now).toISOString(),
        });
        persisted = true;
      } catch (err) {
        persistErr = err;
      }
    } else {
      // Fehlende Konfiguration ist ein Ausfall dieses Wegs, kein stilles Weglassen.
      persistErr = new Error("FEEDBACK_GCS_BUCKET nicht gesetzt, Wunsch nicht in /feedback abgelegt");
    }

    // (2) Mail an die Feedback-Empfänger.
    let mailed = false;
    let mailErr: unknown = null;
    const apiKey = process.env.RESEND_API_KEY;
    if (!apiKey) {
      mailErr = new Error("RESEND_API_KEY nicht gesetzt, Wunsch nicht gemailt");
    } else {
      try {
        const { subject, html, text, replyTo } = renderKommuneWunschMail(wunsch, session);
        const { error } = await new Resend(apiKey).emails.send({
          from: FROM,
          to: TO,
          subject,
          html,
          text,
          ...(replyTo ? { replyTo } : {}),
        });
        if (error) throw new Error(`Resend: ${error.name}: ${error.message}`);
        mailed = true;
      } catch (err) {
        mailErr = err;
      }
    }

    if (!persisted && !mailed) {
      throw persistErr ?? mailErr ?? new Error("kommune-wunsch weder gespeichert noch gemailt");
    }
    zuletzt.set(dedupKey, { t: now, stand: "angekommen" });

    // (3) Storyalarm: der Wunsch steht am persönlichen Zustand, damit die Leiste
    // nach dem Neuladen und auf jedem Gerät „vorgemerkt“ zeigt. Erst nach dem
    // Versand, damit nie ein Wunsch vorgemerkt aussieht, der nicht ankam. Ein
    // Ausfall hier nimmt den Wunsch nicht zurück; er wird gemeldet.
    let zustand: NutzerZustand | null = null;
    const vermerk = wunschVermerk(wunsch);
    if (vermerk) {
      try {
        if (!istNutzerStoreKonfiguriert()) throw new Error("Storyalarm-Nutzerzustand: kein Speicher konfiguriert");
        zustand = await aendereNutzerZustand(session.email, vermerk);
      } catch (err) {
        void reportServerError(err, {
          source: "server-api",
          url: request.url,
          custom_context: { route: "kommune-wunsch", step: "storyalarm-vermerk" },
        });
      }
    }
    // Halb geklappt: der Nutzer sieht Erfolg, der Ausfall der anderen Hälfte
    // muss trotzdem auffallen. (Beide Fehler meldet der Throw oben.)
    for (const [step, err] of [["persist", persistErr], ["mail", mailErr]] as const) {
      if (err) {
        void reportServerError(err, {
          source: "server-api",
          url: request.url,
          custom_context: { route: "kommune-wunsch", step },
        });
      }
    }
    return NextResponse.json({ ok: true, persisted, mailed, ...(zustand ? { zustand } : {}) });
  } catch (err) {
    // Der Wunsch ist verloren: ein erneuter Klick muss wieder durchgehen,
    // statt als Doppel ein „ok" oder ein „läuft noch" zu bekommen.
    if (reserviert) zuletzt.delete(reserviert);
    return apiServerError(err, request, { route: "kommune-wunsch" });
  }
}
