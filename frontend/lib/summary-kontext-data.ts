// Liest den von build_summaries.py publizierten Zusatzkontext je Vorlage
// (data/summary-kontext.json): die Protokollauszüge bzw. das Beratungsergebnis
// einer Beschlussvorlage, die ihre Beratungsstation schon passiert hat.
//
// Warum als eigenes Artefakt und nicht im summaries-Eintrag: data/summaries.json
// liest jede Seitenauslieferung, dieses hier nur die Regenerierungs-Route.
// Warum überhaupt: ohne den Kontext regeneriert "Erneut erstellen" eine
// beschlossene Vorlage still mit dem Vorlagen-Prompt ("soll beschließen") und
// wirft den Protokollauszug weg.
//
// Fetch + Modul-TTL-Cache wie summary-prompt-data.ts; der reine Parser liegt
// getestet in lib/summary-kontext-artifact.ts.

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { PUBLIC_BASE, REVALIDATE } from "@/lib/explorer-data";
import {
  parseSummaryKontext,
  type SummaryKontextMap,
} from "@/lib/summary-kontext-artifact";

const KONTEXT_URL = `${PUBLIC_BASE}/data/summary-kontext.json`;

async function fetchKontext(): Promise<SummaryKontextMap> {
  try {
    const res = await fetch(KONTEXT_URL, { cache: "no-store" });
    if (!res.ok) return {};
    return parseSummaryKontext(await res.json());
  } catch (err) {
    // Kein stiller Fallback (frontend/CLAUDE.md): die Regenerierung läuft dann
    // auf dem Vorlagen-Prompt weiter, der Ausfall wird aber gemeldet.
    await reportServerError(err, {
      source: "server-manual",
      url: KONTEXT_URL,
      custom_context: { loader: "summary-kontext-data", file: "data/summary-kontext.json" },
    });
    return {};
  }
}

let cache: { data: SummaryKontextMap; expires: number } | null = null;
let inflight: Promise<SummaryKontextMap> | null = null;

export async function getSummaryKontext(): Promise<SummaryKontextMap> {
  const now = Date.now();
  if (cache && now < cache.expires) return cache.data;
  if (!inflight) {
    inflight = fetchKontext()
      .then((data) => {
        cache = { data, expires: Date.now() + REVALIDATE * 1000 };
        return data;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}
