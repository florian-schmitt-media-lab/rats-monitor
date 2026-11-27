// app/api/nutzung/route.ts
//
// Nimmt die Beacon-Batches des Client-Trackers entgegen und legt jeden als EIN
// Objekt ins Roh-Event-Journal (privater Bucket, `lib/analytics/journal-store`).
//
// **Was sich gegenüber v1 geändert hat.** Bis 2026-08 mergte diese Route jeden
// Batch per CAS in ein Tages-Aggregat und validierte gegen geschlossene Enums.
// Das war anonym, sparsam und hat sich an genau einer Stelle gerächt: an jeder
// Frage, die vorher niemand bedacht hatte. Jetzt landet das Rohereignis im
// Journal, und der nächtliche Rollup leitet die Tagesansicht ab.
//
// **DATENSCHUTZ — was sich NICHT geändert hat:** Diese Route liest NIEMALS
// `x-forwarded-for` oder die IP des Clients und speichert sie nirgends. Nicht
// nachrüsten.
//
// **Was sich geändert hat und bewusst so ist:** Statt eines anonymen Segments
// (`anon`/`auth`) steht jetzt ein PSEUDONYM am Objekt — HMAC über die Adresse
// aus dem `rm_user`-Cookie, nie die Adresse selbst. Das ist der Preis dafür,
// „wie viele Redakteure" und „wie oft kommt derselbe wieder" überhaupt
// beantworten zu können; die Auflösung existiert ausschliesslich als lokales
// CLI mit einem Secret, das keine Weboberfläche je sieht (SPEC §15).
//
// **Suchbegriffe stehen hier NIE.** Der Tracker sendet Pfade ohne Query, die
// Validierung schneidet zusätzlich ab, und `detail` nimmt nur IDs. Freitext
// gehört ins Protokoll (`/api/suchbegriff`), nicht ins Zählwerk.
//
// Der Pfad heisst weiterhin neutral „/api/nutzung" (Adblock-Filterlisten
// blocken „analytics"/„collect"/„track"/„beacon"). Die Route liegt hinter dem
// Login-Zwang von `proxy.ts`; ein 401 behandelt der Tracker wie jeden
// Transportfehler, also still.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { getUserSession } from "@/lib/user-session";
import { parseWireBatch } from "@/lib/analytics/validate";
import { dayKeyBerlin } from "@/lib/analytics/day-key";
import { journalObjekt, schreibeBatch } from "@/lib/analytics/journal-store";
import { pseudonymAusEnv } from "@/lib/analytics/kennung";
import { istAusgeschlossen } from "@/lib/analytics/ausschluss";

// Body-Cap vor JSON.parse. Rohe Pfade und Detail-Objekte sind grösser als die
// alten Enum-Events; 64 KB fasst 100 Events mit Reserve.
const MAX_BODY_BYTES = 64 * 1024;

// Globale Notbremse gegen Cost-Amplification über ALLE Clients. 20 Nutzer mit
// je ~30 Batches je 10 Minuten sind 600 — der Faktor 5 darüber fängt nur echte
// Ausreisser. Bei Überschuss still 200 {ok:false}: das ist Last, kein Bug, und
// darf niemanden mailen.
const MAX_BATCHES_PER_WINDOW = 3_000;
const RATE_WINDOW_MS = 10 * 60_000;
const acceptedTimestamps: number[] = [];

function globalRateOk(): boolean {
  const now = Date.now();
  while (acceptedTimestamps.length && now - acceptedTimestamps[0] > RATE_WINDOW_MS) {
    acceptedTimestamps.shift();
  }
  if (acceptedTimestamps.length >= MAX_BATCHES_PER_WINDOW) return false;
  acceptedTimestamps.push(now);
  return true;
}

// Deckel je Pseudonym und Tag. Herleitung: 8 h sichtbare Arbeit ÷ 20 s
// Flush-Intervall = 1.440 Flushes je Tab, drei parallele Tabs ≈ 4.300,
// Sicherheitsfaktor gut 2. Das fängt nur Endlosschleifen (ein Reload-Loop
// schafft 86.400/Tag) und Absicht, nie einen echten Vielnutzer.
//
// Auf Serverless ist das ein WEICHER Deckel (Limit × Instanzzahl), und das ist
// in Ordnung: er ist eine Schleifen-Bremse, keine Abrechnung.
const MAX_BATCHES_JE_NUTZER_TAG = 10_000;
const proNutzerTag = new Map<string, number>();

function nutzerRateOk(pseudonym: string, tag: string): boolean {
  const schluessel = `${pseudonym}:${tag}`;
  const n = (proNutzerTag.get(schluessel) ?? 0) + 1;
  // Die Map wächst je Instanz um einen Eintrag pro Nutzer und Tag. Bei einer
  // Redaktion sind das Dutzende; ein Aufräumen wäre mehr Code als Nutzen, und
  // Serverless-Instanzen sterben ohnehin von selbst.
  proNutzerTag.set(schluessel, n);
  return n <= MAX_BATCHES_JE_NUTZER_TAG;
}

// Cooldown fürs Melden von GCS-Schreibfehlern: die Route läuft bei jedem
// Seitenaufruf — ein kaputter SA-Key würde sonst eine Mail-Flut auslösen.
// Erster Fehler im 15-Min-Fenster mailt, weitere nur console.error. Die Antwort
// bleibt stets 200 {ok:false}, nie 500 — Telemetrie darf den Client nie stören.
const REPORT_COOLDOWN_MS = 15 * 60_000;
let lastReportedAt = 0;

function reportSaveFailure(err: unknown, request: NextRequest): void {
  const now = Date.now();
  if (now - lastReportedAt > REPORT_COOLDOWN_MS) {
    lastReportedAt = now;
    void reportServerError(err, {
      source: "server-api",
      url: request.url,
      custom_context: { route: "nutzung", step: "gcs-save" },
    });
  } else {
    console.error("[nutzung] GCS save failed (cooldown, nicht gemailt):", err);
  }
}

export async function POST(request: NextRequest) {
  try {
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ ok: false, reason: "payload-too-large" }, { status: 413 });
    }

    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      return NextResponse.json({ ok: false, reason: "invalid-json" }, { status: 400 });
    }

    const batch = parseWireBatch(parsed);
    if (!batch) {
      return NextResponse.json({ ok: false, reason: "invalid-payload" }, { status: 400 });
    }
    // Leerer (komplett weg-validierter) Batch: nichts zu tun, kein GCS-Write.
    if (batch.events.length === 0) {
      return NextResponse.json({ ok: true, stored: false });
    }

    const session = await getUserSession();
    if (istAusgeschlossen(session?.email)) {
      // Eigen-Traffic: still annehmen, nichts schreiben. Kein Fehler für den
      // Client, damit der Tracker nicht in einen Retry läuft.
      return NextResponse.json({ ok: true, stored: false });
    }

    if (!globalRateOk()) {
      return NextResponse.json({ ok: false, reason: "rate-limited" });
    }

    const empfangen = new Date();
    const tag = dayKeyBerlin(empfangen);
    // Pseudonym NUR aus dem Session-Cookie ableiten, nie aus dem Body: der
    // Client sieht das Secret nicht und darf seine Identität nicht behaupten.
    const nutzer = pseudonymAusEnv(session?.email ?? null);

    if (nutzer && !nutzerRateOk(nutzer, tag)) {
      return NextResponse.json({ ok: false, reason: "rate-limited" });
    }

    try {
      await schreibeBatch(
        journalObjekt({
          quelle: "web",
          nutzer,
          batch: batch.batch,
          empfangen,
          events: batch.events,
        }),
      );
    } catch (saveErr) {
      reportSaveFailure(saveErr, request);
      return NextResponse.json({ ok: false, reason: "store-unavailable" });
    }

    return NextResponse.json({ ok: true, stored: true });
  } catch (err) {
    return apiServerError(err, request, { route: "nutzung" });
  }
}
