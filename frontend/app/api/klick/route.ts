// app/api/klick/route.ts
//
// Zählt einen Klick aus einer Alert-Mail und leitet auf das eigentliche Ziel
// weiter.
//
// **Warum diese Route VOR dem Login-Gate liegt** (einziger neuer Eintrag in der
// OFFEN-Liste von `proxy.ts`): Sie ist nur ein Zwischenstopp. Sie antwortet 302
// auf z.B. `/pdf?src=…&q=Windpark&stelle=…`; ist der Browser nicht angemeldet,
// greift Schloss 1 danach ganz normal und leitet auf
// `/anmelden?next=<pfad+query>` — der Proxy nimmt die Query ausdrücklich mit,
// der OAuth-`state` trägt das Ziel durch den Google-Flow, und der Callback
// landet per `sicheresZiel` wieder auf dem vollen Deep-Link. Diese Kette
// existiert seit den Feedback-Mail-Links; `/api/klick` hängt sich nur davor.
// Läge die Route HINTER dem Gate, verlöre der Umweg genau das, wofür sie da
// ist: den Klick.
//
// **Risikoanalyse** (SPEC §11):
// (a) Open Redirect — ausgeschlossen durch Signatur UND `sicheresZiel`.
// (b) Gefälschte Klicks — ausgeschlossen durch HMAC über Ziel, Pseudonym und
//     Mail-Id; ohne gültige Signatur wird nichts geschrieben.
// (c) Enumeration/DoS — die Route macht höchstens EINEN GCS-Write, und den nur
//     bei gültiger Signatur; ungültige Requests kosten einen HMAC-Vergleich.
//
// **Der Redirect geht IMMER raus**, auch wenn GCS gerade nicht mag: der Klick
// des Redakteurs ist wichtiger als seine Zählung.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { werteKlickAus, klickDetail } from "@/lib/analytics/klick";
import { schreibeJournalEvent } from "@/lib/analytics/journal-store";

export const dynamic = "force-dynamic";

// Cooldown wie in /api/nutzung: ein kaputter SA-Key darf keine Mail-Flut
// auslösen, wenn eine Aussendung gerade viele Klicks bringt.
const REPORT_COOLDOWN_MS = 15 * 60_000;
let zuletztGemeldet = 0;

function meldeSchreibfehler(err: unknown, request: NextRequest): void {
  const jetzt = Date.now();
  if (jetzt - zuletztGemeldet > REPORT_COOLDOWN_MS) {
    zuletztGemeldet = jetzt;
    void reportServerError(err, {
      source: "server-api",
      url: request.url,
      custom_context: { route: "klick", step: "gcs-save" },
    });
  } else {
    console.error("[klick] GCS save failed (cooldown, nicht gemailt):", err);
  }
}

export async function GET(request: NextRequest) {
  try {
    const token = request.nextUrl.searchParams.get("t");
    const secret = (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
    const ergebnis = werteKlickAus(token, secret);
    const { ziel, nutzer, zaehlen } = ergebnis;

    if (zaehlen) {
      try {
        await schreibeJournalEvent({
          quelle: "mail",
          nutzer,
          events: [
            {
              art: "feature",
              zeit: new Date().toISOString(),
              name: "abo_klick",
              detail: klickDetail(ergebnis),
            },
          ],
        });
      } catch (err) {
        // `schreibeJournalEvent` wirft eigentlich nie; der catch ist der
        // letzte Boden, damit der Redirect garantiert rausgeht.
        meldeSchreibfehler(err, request);
      }
    }

    return NextResponse.redirect(new URL(ziel, request.nextUrl.origin), {
      status: 302,
      headers: { "Cache-Control": "no-store" },
    });
  } catch (err) {
    return apiServerError(err, request, { route: "klick" });
  }
}
