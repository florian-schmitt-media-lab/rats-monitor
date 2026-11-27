// Liest die pro-Vorlage generierten Kurzzusammenfassungen (data/summaries.json)
// aus GCS. Analog zu lib/gremien-data.ts: eine SEPARATE, optionale Referenzdatei
// = ein dict id -> { text, model, generated_at, prompt_version }. Die Web-App
// liest nur, schreibt nichts. Geschrieben wird die Datei vom Pipeline-Repo
// (spaeter build_summaries.py; aktuell mit den bereits generierten Antrags-
// Zusammenfassungen befuellt).

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const SUMMARIES_URL = `${PUBLIC_BASE}/data/summaries.json`;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

// Der Aufrufer bekommt eine schlanke id -> text-Map; die restlichen Metadaten
// (model, generated_at) braucht die Anzeige nicht.
export type SummaryMap = Record<string, string>;

async function fetchSummaries(): Promise<SummaryMap> {
  try {
    const seit = Date.now();
    const res = await fetch(SUMMARIES_URL);
    if (!res.ok) return {};
    const data = await jsonMitLadezeit(res, seit);
    if (!data || typeof data !== "object") return {};
    const out: SummaryMap = {};
    for (const [id, entry] of Object.entries(data as Record<string, unknown>)) {
      const text = (entry as { text?: unknown } | null)?.text;
      if (typeof text === "string" && text.trim()) out[id] = text;
    }
    return out;
  } catch (err) {
    // Optional: fehlt/faellt die Datei aus, degradiert der Explorer still — die
    // Karten zeigen dann einfach keine Kurzzusammenfassung (kein Crash). Der
    // Fehler wird aber NICHT stumm geschluckt (frontend/CLAUDE.md: Silent
    // Fallback -> reporten), sondern serverseitig gemeldet (Resend-Mail).
    await reportServerError(err, {
      source: "server-manual",
      url: SUMMARIES_URL,
      custom_context: { loader: "summaries-data", file: "data/summaries.json" },
    });
    return {};
  }
}

// Modul-lokaler In-Memory-Cache mit TTL + In-Flight-Dedup (analog
// explorer-data.ts / gremien-data.ts). Praeventiv am Data Cache vorbei
// (2-MB-Limit), falls die Datei mit dem Voll-Archiv waechst. fetchSummaries
// wirft nie (faellt auf {}), daher schlichter TTL-Cache ohne Stale-Fallback.
// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund.
const cache = modulCache(fetchSummaries, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => Object.keys(d).length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "summaries-data", file: "data/summaries.json", hintergrund: true },
    }),
});

export function getSummaries(): Promise<SummaryMap> {
  return cache.get();
}

// Nach einer Regenerierung (/api/regenerate-summary) aufrufen, damit DIESE
// Instanz die neue Zusammenfassung sofort statt erst nach Ablauf der TTL
// liest; die Seiten-Invalidierung macht revalidatePath("/") in der Route.
export function bustSummariesCache(): void {
  cache.bust();
}
