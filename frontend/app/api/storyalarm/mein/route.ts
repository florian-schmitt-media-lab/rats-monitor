// app/api/storyalarm/mein/route.ts
//
// Der persönliche Storyalarm-Zustand der angemeldeten Person: Merkliste,
// Einschätzungen, zuletzt besucht (docs/storyalarm.md § Nutzerzustand).
// GET liest, POST wendet genau eine Änderung an (lib/storyalarm-nutzer.ts) und
// schreibt per CAS (lib/storyalarm-nutzer-store.ts). Die Adresse kommt aus der
// Session, nie aus dem Body.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { getUserSession } from "@/lib/user-session";
import { aenderungAusBody } from "@/lib/storyalarm-nutzer";
import {
  aendereNutzerZustand,
  istNutzerStoreKonfiguriert,
  ladeNutzerZustand,
} from "@/lib/storyalarm-nutzer-store";

export const dynamic = "force-dynamic";

const MAX_BODY_BYTES = 2 * 1024;
const KEIN_CACHE = { "Cache-Control": "no-store" };

export async function GET(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) return NextResponse.json({ ok: false, reason: "nicht-angemeldet" }, { status: 401 });
    if (!istNutzerStoreKonfiguriert()) {
      return apiServerError(new Error("Storyalarm-Nutzerzustand: kein Speicher konfiguriert"), request, {
        route: "storyalarm-mein",
        custom_context: { step: "konfiguration" },
      });
    }
    const zustand = await ladeNutzerZustand(session.email);
    return NextResponse.json({ ok: true, zustand }, { headers: KEIN_CACHE });
  } catch (err) {
    return apiServerError(err, request, { route: "storyalarm-mein", custom_context: { methode: "GET" } });
  }
}

export async function POST(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) return NextResponse.json({ ok: false, reason: "nicht-angemeldet" }, { status: 401 });
    // Nur echtes JSON (CSRF-Schutz wie /api/kommune-wunsch: ein Formular einer
    // Nachbar-Subdomain kann kein application/json schicken).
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
    const aenderung = aenderungAusBody(body);
    if (!aenderung) return NextResponse.json({ ok: false, reason: "ungueltig" }, { status: 400 });
    if (!istNutzerStoreKonfiguriert()) {
      return apiServerError(new Error("Storyalarm-Nutzerzustand: kein Speicher konfiguriert"), request, {
        route: "storyalarm-mein",
        custom_context: { step: "konfiguration" },
      });
    }
    const zustand = await aendereNutzerZustand(session.email, aenderung);
    return NextResponse.json({ ok: true, zustand }, { headers: KEIN_CACHE });
  } catch (err) {
    return apiServerError(err, request, { route: "storyalarm-mein", custom_context: { methode: "POST" } });
  }
}
