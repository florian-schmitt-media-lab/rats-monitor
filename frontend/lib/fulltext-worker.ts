// Volltextsuche-Client: fragt den serverseitigen Cloud-Run-Such-Service per
// fetch ab. Ersetzt den frueheren sql.js-httpvfs-Pfad, der die 64-MB-FTS5-DB per
// HTTP-Range direkt im Browser abfragte (viele sequentielle 1-KB-Requests ->
// 35-51 s Kaltstart). Der Service haelt die DB im RAM und antwortet ~0,02 s warm;
// Query-Sanitisierung (FTS5-Injection-Schutz), bm25-Ranking und Snippet-Bau
// liegen jetzt server-seitig (search_service.py / search_query.py im Pipeline-Repo).
//
// Das Snippet-Format bleibt identisch (char(1)/char(2)-Sentinels) -> Snippet.tsx
// und die Hit-Reduktion (bestHitsByVorlage) im explorer-client aendern sich nicht.

import { applyLimit, DEFAULT_LIMIT, type Hit } from "./fulltext-search";
import { SEARCH_URL } from "./search-url";
import { holeKennung } from "./analytics/such-kennung";
import { meldeGestoppt, stoppuhr } from "./analytics/ladezeit";
import { SUCH_WARTEZEIT_HEADER, sucheLage } from "./analytics/ladezeit-regeln";

export type { Hit } from "./fulltext-search";

// Ergebnis einer Volltextsuche: die (auf das Limit geschnittenen) Treffer plus
// truncated = "es gibt noch mehr" (Lookahead limit+1 hat angeschlagen) -> das
// Frontend bietet dann "Mehr laden" an.
export type SearchResult = { hits: Hit[]; truncated: boolean };

// Warmup: weckt den scale-to-zero-Service (laedt die DB in den RAM), damit die
// erste echte Suche nicht den Cold-Start (~15 s DB-Download, Stand 2026-09-24)
// zahlt. Den ersten Weckruf setzt schon das Inline-Skript auf „/" und
// „/explorer" ab (lib/vorladen.ts); dieser hier beim Mount des Explorers ist
// der gemeldete zweite.
export async function warmupSearch(): Promise<void> {
  // Wie oft trifft ein Explorer-Besuch den schlafenden Dienst an?
  await gemessen("suche_wecken", async (res) => {
    if (!res.ok) throw new Error(`Suchindex-Warmup HTTP ${res.status}`);
    return {};
  }, () => fetch(`${SEARCH_URL}/warmup`, { cache: "no-store" }), { weg: "explorer" });
}

/**
 * Misst eine Anfrage an den Such-Dienst als `ladezeit` (lib/analytics/ladezeit.ts),
 * auch wenn sie scheitert: gerade die schlimmsten Kaltstarts enden im Fehler
 * (503 beim DB-Laden, Timeout) und fielen sonst aus p75/p90 heraus. Der Fehler
 * läuft unverändert weiter. Misst jede Anfrage, zählt also keine Suchen; der
 * Suchbegriff geht nie mit.
 */
async function gemessen<T>(
  art: "suche" | "suche_wecken",
  auswerten: (res: Response) => Promise<T & { treffer?: number }>,
  abrufen: () => Promise<Response>,
  extra: Record<string, string> = {},
): Promise<T> {
  const uhr = stoppuhr();
  let lage: ReturnType<typeof sucheLage> = { lage: "unbekannt" };
  try {
    const res = await abrufen();
    lage = sucheLage(res.headers?.get(SUCH_WARTEZEIT_HEADER) ?? null);
    const ergebnis = await auswerten(res);
    const props: Record<string, string | number> = { ...extra, ...lage, ergebnis: "ok" };
    if (typeof ergebnis.treffer === "number") props.treffer = ergebnis.treffer;
    meldeGestoppt(art, uhr, props);
    return ergebnis;
  } catch (err) {
    meldeGestoppt(art, uhr, { ...extra, ...lage, ergebnis: "fehler" });
    throw err;
  }
}

// Fuehrt eine Volltextsuche aus. Leerer Term -> keine Treffer (kein Netzaufruf).
// Fragt limit+1 als Lookahead an, um zu erkennen, ob mehr Treffer existieren
// (truncated), und schneidet den ueberzaehligen Treffer wieder ab. Fehler werden
// hochgeworfen; der explorer-client meldet sie und degradiert auf Metadaten.
export async function searchFulltext(
  term: string,
  limit: number = DEFAULT_LIMIT,
): Promise<SearchResult> {
  const q = term.trim();
  if (!q) return { hits: [], truncated: false };
  // Signierte Kennung, damit der Dienst die Suche dem (pseudonymen) Nutzer
  // zurechnen kann. Sie ist die EINZIGE zählende Quelle für „hat gesucht":
  // der Browser ruft den Dienst direkt, also sieht er die Anfrage auch dann,
  // wenn ein Adblocker alles auf der App-Domain filtert. Ist sie nicht zu
  // holen, läuft die Suche ohne — eine Suche darf an Telemetrie nie scheitern.
  //
  // ALS HEADER, nicht als Query-Parameter. Cloud Run schreibt `requestUrl`
  // vollständig ins Log; stünde die Kennung dort, läge die Verknüpfung
  // Suchbegriff↔Pseudonym in einem dritten Speicher, den weder die
  // Löschroutine noch die Datenschutz-Zusage abdeckt (Pseudonyme gehören
  // ausschliesslich in den privaten Bucket). Header werden nicht geloggt.
  //
  // Der Preis ist ein CORS-Preflight, aber nur EINER JE TAG UND ORIGIN: der
  // Dienst antwortet mit `Access-Control-Max-Age: 86400`. Pro Suche kostet das
  // nichts.
  const nk = await holeKennung();
  const { raw } = await gemessen("suche", async (res) => {
    if (!res.ok) throw new Error(`Volltextsuche HTTP ${res.status}`);
    const raw = (await res.json()) as Hit[];
    return { raw, treffer: Math.min(raw.length, limit) };
  }, () => fetch(
    `${SEARCH_URL}/search?q=${encodeURIComponent(q)}&limit=${limit + 1}`,
    { cache: "no-store", headers: nk ? { "X-Nutzungs-Kennung": nk } : undefined }
  ));
  return applyLimit(raw, limit);
}
