// app/api/nutzung/kennung/route.ts
//
// Gibt dem angemeldeten Browser sein eigenes Pseudonym — signiert, damit der
// Volltext-Dienst der Zählung glauben kann.
//
// **Warum es diese Route gibt.** Die Volltextsuche läuft direkt Browser →
// Cloud Run, an Vercel und an jedem Adblocker-Filter für die App-Domain vorbei.
// Damit ist sie die einzige adblock-feste Quelle für „hat gesucht". Der Dienst
// läuft aber `--allow-unauthenticated`: ein nacktes Pseudonym im
// Query-Parameter könnte jeder fälschen und damit fremde Zahlen aufblähen.
// Deshalb beglaubigt Next hier, und der Dienst prüft (`analytics_pseudonym`).
//
// **Die Kennung schaltet nichts frei.** Sie beglaubigt eine Zählung, mehr
// nicht — deshalb 24 h Gültigkeit statt der 15 Minuten des Abo-Tokens, und
// deshalb liegt die Route HINTER dem Login (nicht in der OFFEN-Liste von
// `proxy.ts`): wer sie abruft, bekommt ohnehin nur seine eigene Kennung.
//
// Muster: `app/api/abo-token/route.ts`. Ohne Secret gibt es keinen Fehler,
// sondern `{ kennung: null }` — die Suche läuft dann ohne Zählung weiter, denn
// eine Suche darf an der Telemetrie nie scheitern.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { getUserSession } from "@/lib/user-session";
import {
  KENNUNG_GUELTIG_MS,
  pseudonym,
  signiereKennung,
} from "@/lib/analytics/kennung";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const secret = (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
    const pseudo = pseudonym(session.email, secret);
    // ACHTUNG, hier stand einmal das Gegenteil: Eigen-Traffic bekam KEINE
    // Kennung, „damit der Rollup ihn nicht aussortieren muss". Das war genau
    // falsch herum. Ohne Kennung schreibt der Suchdienst die Suche mit
    // `nutzer: null` — und ein anonymes Event lässt sich der Ausschlussliste
    // strukturell NIE mehr zuordnen. Die eigenen Testsuchen des Betreibers wären damit
    // dauerhaft und rückwirkend unentfernbar in die Kennzahl `suchen`
    // eingeflossen. Ausgeschlossen wird deshalb dort, wo die Zuordnung noch
    // existiert: im Rollup, über das Pseudonym (SPEC §5.5).
    if (!pseudo) {
      return NextResponse.json(
        { kennung: null, konfiguriert: Boolean(secret) },
        { headers: { "Cache-Control": "no-store" } },
      );
    }

    const ablauf = Date.now() + KENNUNG_GUELTIG_MS;
    return NextResponse.json(
      {
        kennung: signiereKennung(pseudo, ablauf, secret),
        ablauf,
        konfiguriert: true,
      },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch (err) {
    return apiServerError(err, request, { route: "nutzung/kennung" });
  }
}
