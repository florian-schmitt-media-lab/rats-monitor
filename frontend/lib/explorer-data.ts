import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

// Eine Vorlage, so wie sie im aggregierten Index (data/explorer.json) liegt.
// Der Index wird vom Python-Pipeline-Repo (build_s3_index.py / scrape_incremental.py)
// geschrieben; die Web-App liest ihn nur.
// Ein Dokument einer Vorlage: die Vorlage selbst (rolle 'vorlage') oder eine
// Einzelanlage (rolle 'anlage'). url = oeffentliche GCS-URL des PDFs.
export type Dokument = {
  rolle: string | null;
  label: string | null;
  url: string | null;
  reihenfolge: number | null;
};

// Ein Schritt der Beratungsfolge (durch welches Gremium die Vorlage laeuft).
export type Beratung = {
  gremium: string | null;
  sitzungsdatum: string | null;
  status: string | null;
  beschluss: string | null;
  oeffentlich: number | null;
};

export type Vorlage = {
  id: string;
  slug: string;
  stadt: string | null;
  // Mitgliedskommune (Samtgemeinde-Aufsplittung, vom Pipeline-Repo geschrieben);
  // fehlt in Alt-Indexen -> dann greift der dienststelle-Fallback in stadtFacet().
  kommune?: string | null;
  vorlagennummer: string | null;
  betreff: string | null;
  dienststelle: string | null;
  vorlagenart: string | null;
  freigabedatum: string | null;
  detail_url: string | null;
  pdf_view_url: string | null;
  dokumente?: Dokument[];
  beratungen?: Beratung[];
  // Redaktionelle Kurzzusammenfassung (aus data/summaries.json, in page.tsx
  // angeheftet). Kann **fett**-Markierungen enthalten (s. lib/parse-bold.ts).
  // Fehlt, solange fuer die Vorlage noch keine Zusammenfassung generiert wurde.
  kurzzusammenfassung?: string | null;
};

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
// Oeffentliche Basis-URL des Buckets. data/explorer.json + data/gremien.json sind
// public-read (nur oeffentliche RIS-Metadaten) -> die Web-App liest sie per
// schlichtem HTTPS-GET, ganz ohne Cloud-Credentials.
export const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const INDEX_URL = `${PUBLIC_BASE}/data/explorer.json`;
// TTL des modul-lokalen Caches (s. unten) und ISR-Fenster der Seite. Default 5 Min.
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

async function fetchIndex(): Promise<Vorlage[]> {
  // NACKTES fetch — bewusst OHNE jede Option. Das ist die Bedingung dafuer,
  // dass /explorer ueberhaupt per ISR vorgerendert werden kann; die Regeln
  // stehen nur in Nexts Quelle, nicht in der Doku:
  //
  //  - Nur ein EXPLIZITES `cache:"no-store"` markiert die Route als dynamisch
  //    (patch-fetch.js: `if (cache === 'no-store')` -> markCurrentScopeAsDynamic).
  //    Ein nacktes fetch tut das nicht — dort steht ausdruecklich
  //    "we don't consider autoNoCache to switch to dynamic for ISR".
  //  - Das 2-MB-Limit, wegen dem hier frueher `no-store` stand, sitzt allein im
  //    Fetch-/Data-Cache (incremental-cache/index.js, Bedingung `ctx.fetchCache`).
  //    Beim Build-Prerender wird es uebersprungen (isImplicitBuildTimeCache),
  //    zur Laufzeit schreibt ein nacktes fetch gar nicht erst in den Data Cache
  //    (isCacheableRevalidate === false) -> kein Limit, kein unhandledRejection,
  //    keine Debug-Mail aus instrumentation.ts.
  //
  // Das eigentliche Caching macht weiterhin der modul-lokale Cache unten.
  // Ein zweites Argument darf hier NIE dazukommen (Test: loader-statisch.test.ts).
  const seit = Date.now();
  const res = await fetch(INDEX_URL);
  if (!res.ok) throw new Error(`explorer.json HTTP ${res.status}`);
  const data = await jsonMitLadezeit(res, seit);
  return Array.isArray(data) ? (data as Vorlage[]) : [];
}

// --- Modul-lokaler In-Memory-Cache (lib/modul-cache) -------------------------
// Bewusst NICHT unstable_cache/Data Cache: der aggregierte Index (~23 MB,
// waechst mit jedem Archiv-Jahr) sprengt Nexts hartes 2-MB-pro-Eintrag-Limit
// fuer den Data Cache. Ein Modul-Scope-Cache liegt in reinem JS-Modulspeicher,
// geht NIE durch Nexts Data/Incremental Cache -> kein Limit, kein
// unhandledRejection. Er lebt pro Server-/Lambda-Instanz; nach Ablauf von
// REVALIDATE liefert er den alten Stand sofort und laedt im Hintergrund nach.
const cache = modulCache(fetchIndex, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => d.length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      url: INDEX_URL,
      custom_context: { loader: "explorer-data", file: "data/explorer.json", hintergrund: true },
    }),
});

// Laufzeit-Lesen aus GCS. Scheitert das Nachladen, bleibt der letzte Stand
// (stale-while-error); nur wenn noch NIE erfolgreich geladen wurde, bubbelt der
// Fehler (dann greift instrumentation.ts / app/error.tsx wie gehabt).
export function getExplorerData(): Promise<Vorlage[]> {
  return cache.get();
}

// Vom /api/revalidate-Webhook aufrufen, damit ein frischer Scrape sofort statt
// erst nach Ablauf der TTL sichtbar wird. Leert nur den Cache DIESER Instanz
// und verwirft einen laufenden Vor-Publish-Abruf.
export function bustExplorerCache(): void {
  cache.bust();
}
