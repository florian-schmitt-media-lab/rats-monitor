import type { Sitzung } from "./sitzungen";
import { PUBLIC_BASE, REVALIDATE } from "./explorer-data";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

// Liest den Sitzungs-Index (data/sitzungen.json, geschrieben von s3sitzungen.py
// im Pipeline-Repo) aus GCS. Cache-Muster = Spiegel von lib/explorer-data.ts
// (Modul-TTL-Cache + In-Flight-Dedup + Stale-while-Error + epoch-bust), denn
// sitzungen.json waechst mit dem 12-Jahres-Archiv auf derselben Kurve wie
// explorer.json. Fehlerverhalten aber wie lib/gremien-data.ts: die Datei
// ist OPTIONAL — getSitzungenData wirft NIE, sondern degradiert still auf []
// (die Sitzungs-Filtergruppe verschwindet dann einfach), der Fehler wird per
// reportServerError gemeldet (frontend/CLAUDE.md: Silent Fallback -> reporten).

const SITZUNGEN_URL = `${PUBLIC_BASE}/data/sitzungen.json`;

async function fetchSitzungen(): Promise<Sitzung[]> {
  // Nacktes fetch ohne Optionen — haelt die Route ISR-tauglich, s. die
  // ausfuehrliche Begruendung in explorer-data.ts.
  const seit = Date.now();
  const res = await fetch(SITZUNGEN_URL);
  if (!res.ok) throw new Error(`sitzungen.json HTTP ${res.status}`);
  const data = await jsonMitLadezeit(res, seit);
  return Array.isArray(data) ? (data as Sitzung[]) : [];
}

// --- Modul-lokaler In-Memory-Cache (lib/modul-cache) -------------------------
// Muster wie explorer-data.ts: nach Ablauf der TTL alter Stand sofort,
// Nachladen im Hintergrund.
function meldeFehler(err: unknown) {
  return reportServerError(err, {
    source: "server-manual",
    url: SITZUNGEN_URL,
    custom_context: { loader: "sitzungen-data", file: "data/sitzungen.json" },
  });
}
const cache = modulCache(fetchSitzungen, {
  ttlMs: REVALIDATE * 1000,
  fehler: meldeFehler,
  hintergrund: nachDerAntwort,
  leer: (d) => d.length === 0,
});

export async function getSitzungenData(): Promise<Sitzung[]> {
  try {
    return await cache.get();
  } catch (err) {
    // Nie werfen: Scheitert schon das ERSTE Laden, wird gemeldet und die Seite
    // laeuft ohne Sitzungsdokumente weiter. Nichts gecacht -> der naechste
    // Request versucht es neu. (Ein spaeteres Scheitern behaelt modulCache
    // selbst ab und liefert den letzten guten Stand.)
    await meldeFehler(err);
    return [];
  }
}

// Vom /api/revalidate-Webhook aufrufen (analog bustExplorerCache), damit ein
// frischer Scrape sofort statt erst nach Ablauf der TTL sichtbar wird. Leert
// nur den Cache DIESER Instanz.
export function bustSitzungenCache(): void {
  cache.bust();
}
