// app/api/suchbegriff/route.ts
//
// Nimmt entgegen, WAS im Explorer gesucht wurde und WIE VIELE Treffer es gab,
// und legt es ins Nutzungs-Protokoll (privater Bucket, s. lib/protokoll/store).
// Sichtbar wird das ausschließlich auf der passwortgeschützten /statistik.
//
// BEWUSSTE ABGRENZUNG ZU /api/nutzung: Jene Route zählt anonym und speichert
// per Design KEINE Suchbegriffe. Diese hier tut genau das Gegenteil und ist
// deshalb absichtlich eine EIGENE Route — hätte man das Freitext-Feld dort
// eingebaut, wäre die Datenschutz-Zusage im Kopf jener Datei stillschweigend
// falsch geworden, und die geschlossene Enum-Welt ihrer Validierung wäre
// aufgeweicht. Getrennt bleibt beides prüfbar: /api/nutzung bleibt anonym,
// hier steht der Klartext.
//
// Die IP wird auch hier nirgends gelesen oder gespeichert. Zugeordnet wird seit
// 2026-08 ein PSEUDONYM (HMAC über die Adresse aus dem signierten
// rm_user-Cookie), nicht mehr die Adresse selbst; die zufällige
// Besucher-Kennung ist ersatzlos entfallen, weil der Login dieselbe Frage
// besser beantwortet.
//
// BEWUSSTE SPANNUNG, hier festgehalten: Das Zählwerk (Journal/Rollup) weiss zur
// Suche nur „hat gesucht", ohne Begriff. Dieses Protokoll verknüpft Begriff und
// Pseudonym sehr wohl, /statistik/protokoll ist danach filterbar, und das
// Pseudonym ist per lokalem CLI auflösbar. Die Trennung ist also im Zählwerk
// real und im Protokoll bewusst nicht — ausdrückliche Abwägung des Betreibers, weil
// Produktarbeit die Einsicht braucht. Das steht hier, damit niemand es später
// für ein Versehen hält.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { getUserSession } from "@/lib/user-session";
import { parseSuchmeldung } from "@/lib/protokoll/suche";
import { protokollEintrag, schreibeEintrag } from "@/lib/protokoll/store";
import { pseudonymAusEnv } from "@/lib/analytics/kennung";
import { istAusgeschlossen } from "@/lib/analytics/ausschluss";

// Body-Cap vor JSON.parse: die Meldung ist winzig (ein Begriff + eine Zahl).
const MAX_BODY_BYTES = 4 * 1024;

// Globale Notbremse gegen Cost-Amplification über ALLE Clients: der Endpoint
// legt je Aufruf ein GCS-Objekt an. Bei Überschuss still
// 200 {ok:false} — das ist Last, kein Bug, und darf niemanden mailen.
const MAX_PRO_FENSTER = 600;
const FENSTER_MS = 10 * 60_000;
const angenommen: number[] = [];

function rateOk(): boolean {
  const jetzt = Date.now();
  while (angenommen.length && jetzt - angenommen[0] > FENSTER_MS) angenommen.shift();
  if (angenommen.length >= MAX_PRO_FENSTER) return false;
  angenommen.push(jetzt);
  return true;
}

// Cooldown fürs Melden von GCS-Fehlern, exakt wie in /api/nutzung: ein kaputter
// SA-Key soll keine Mail-Flut auslösen.
const REPORT_COOLDOWN_MS = 15 * 60_000;
let zuletztGemeldet = 0;

function meldeSchreibfehler(err: unknown, request: NextRequest): void {
  const jetzt = Date.now();
  if (jetzt - zuletztGemeldet > REPORT_COOLDOWN_MS) {
    zuletztGemeldet = jetzt;
    void reportServerError(err, {
      source: "server-api",
      url: request.url,
      custom_context: { route: "suchbegriff", step: "gcs-save" },
    });
  } else {
    console.error("[suchbegriff] GCS save failed (cooldown, nicht gemailt):", err);
  }
}

export async function POST(request: NextRequest) {
  try {
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ ok: false, reason: "payload-too-large" }, { status: 413 });
    }

    let geparst: unknown;
    try {
      geparst = JSON.parse(raw);
    } catch {
      return NextResponse.json({ ok: false, reason: "invalid-json" }, { status: 400 });
    }

    const meldung = parseSuchmeldung(geparst);
    if (!meldung) {
      return NextResponse.json({ ok: false, reason: "invalid-payload" }, { status: 400 });
    }
    if (!rateOk()) {
      return NextResponse.json({ ok: false, reason: "rate-limited" });
    }

    const session = await getUserSession();
    if (istAusgeschlossen(session?.email)) {
      // Eigen-Traffic: still annehmen, nichts schreiben. Die eigenen
      // Testsuchen gehören nicht in die Wortwolke der Redaktion.
      return NextResponse.json({ ok: true, stored: false });
    }

    try {
      await schreibeEintrag(
        protokollEintrag("suche", {
          begriff: meldung.begriff,
          treffer: meldung.treffer,
          // Fehlt das Secret, wird OHNE Zuordnung protokolliert — nie mit der
          // Klartext-Adresse als Rückfall. Eine fehlende Env-Var darf nicht
          // ausgerechnet dann Klartext schreiben, wenn die Konfiguration
          // schiefliegt.
          pseudonym: pseudonymAusEnv(session?.email ?? null),
        })
      );
    } catch (err) {
      meldeSchreibfehler(err, request);
      return NextResponse.json({ ok: false, reason: "store-unavailable" });
    }

    return NextResponse.json({ ok: true, stored: true });
  } catch (err) {
    return apiServerError(err, request, { route: "suchbegriff" });
  }
}
