// app/api/storyalarm/rueckmeldung/route.ts
//
// Ein Klick auf „trifft zu“, „kein Fund“ oder „schon bekannt“ in der
// Storyalarm-Mail. Liegt VOR dem Login-Gate (OFFEN-Liste in proxy.ts): die Mail
// soll ohne Anmeldung antworten können, und der Redirect auf die Fundseite
// läuft danach ganz normal in die Anmeldung samt `next=`.
//
// Risikoanalyse:
// (a) Open Redirect: ausgeschlossen, das Ziel entsteht nur aus der geprüften
//     Fund-Id (lib/storyalarm-token.ts, `rueckmeldungEntscheiden`).
// (b) Gefälschte Urteile: HMAC über Fund, Urteil und Nutzer-Schlüssel; ohne
//     gültige Signatur wird nichts geschrieben. Der Schlüssel ist selbst ein
//     HMAC der Adresse, die URL verrät ohne Secret also nicht, wem sie gehört.
// (c) Link-Scanner: geschrieben wird nur bei echter Navigation
//     (`Sec-Fetch-User: ?1`, `Sec-Fetch-Dest: document`); sonst fragt die
//     Fundseite nach, ob die Einschätzung gespeichert werden soll.
//
// Der Redirect geht IMMER raus, auch wenn GCS gerade nicht will: dann
// landet man auf der Fundseite mit der Rückfrage statt mit „gespeichert“.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { rueckmeldungEntscheiden } from "@/lib/storyalarm-token";
import { aendereNutzerZustandFuerSchluessel, istNutzerStoreKonfiguriert } from "@/lib/storyalarm-nutzer-store";
import { schreibeJournalEvent } from "@/lib/analytics/journal-store";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  try {
    const secret = (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
    const entscheidung = rueckmeldungEntscheiden(request.nextUrl.searchParams.get("t"), secret, {
      secFetchUser: request.headers.get("sec-fetch-user"),
      secFetchDest: request.headers.get("sec-fetch-dest"),
    });
    let ziel = entscheidung.ziel;
    const d = entscheidung.daten;

    if (entscheidung.schreiben && d) {
      try {
        if (!istNutzerStoreKonfiguriert()) throw new Error("Storyalarm-Nutzerzustand: kein Speicher konfiguriert");
        await aendereNutzerZustandFuerSchluessel(d.schluessel, { art: "urteil", fund: d.fund, wert: d.urteil, weg: "mail" });
        await schreibeJournalEvent({
          quelle: "mail",
          nutzer: d.nutzer,
          events: [
            {
              art: "feature",
              zeit: new Date().toISOString(),
              name: "storyalarm_rueckmeldung",
              detail: { urteil: d.urteil, weg: "mail", aktion: "setzen" },
            },
          ],
        });
      } catch (err) {
        // Nicht gespeichert: die Fundseite fragt nach, statt „gespeichert“ zu sagen.
        ziel = ziel.replace("rm_status=gespeichert", "rm_status=bestaetigen");
        void reportServerError(err, {
          source: "server-api",
          url: request.url,
          custom_context: { route: "storyalarm-rueckmeldung", step: "speichern", fund: d.fund },
        });
      }
    }

    return NextResponse.redirect(new URL(ziel, request.nextUrl.origin), {
      status: 302,
      headers: { "Cache-Control": "no-store" },
    });
  } catch (err) {
    return apiServerError(err, request, { route: "storyalarm-rueckmeldung" });
  }
}
