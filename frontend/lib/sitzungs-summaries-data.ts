// Liest die Sitzungsvorschauen (data/sitzungs-summaries.json) aus GCS: je
// Sitzung ein kurzer Vorschau-Text, erzeugt aus der Einladung/Bekanntmachung
// (Pipeline: build_sitzungs_summaries.py). Die Web-App liest nur.
//
// Bewusst ein EIGENES Artefakt neben summaries.json und nicht darin: der
// Schluessel ist hier die Sitzungs-Id, dort die Vorlage-Id. Ein gemischter
// Namensraum veraenderte die Bedeutung eines gelesenen Bestands fuer jeden
// Leser, der es nicht weiss — und summaries.json hat zwei Schreiber.
//
// Muster 1:1 von summaries-data.ts: nackter fetch (das cache-Argument naehme
// der Sitzungsseite still das Vorrendern, s. loader-statisch.test.ts),
// modul-lokaler TTL-Cache mit In-Flight-Dedup, Ausfall wird gemeldet statt
// still geschluckt.

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const URL_ = `${PUBLIC_BASE}/data/sitzungs-summaries.json`;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

/** Sitzungs-Id -> Vorschau-Text. */
export type SitzungsVorschauMap = Record<string, string>;

/**
 * Ein Eintrag, so wie ihn `build_sitzungs_summaries` schreibt. Die Ansichten
 * brauchen nur den Text; das "Neu erstellen" braucht zusaetzlich den
 * `fingerprint` des letzten Pipeline-Laufs, um ihn unveraendert
 * durchzuschreiben (sonst haelt der naechste Lauf die Fassung fuer veraltet).
 */
export type SitzungsVorschauEintrag = {
  text?: string;
  fingerprint?: string;
  prompt_version?: string;
  sitzungsdatum?: string | null;
};

async function fetchVorschauen(): Promise<Record<string, SitzungsVorschauEintrag>> {
  try {
    const seit = Date.now();
    const res = await fetch(URL_);
    if (!res.ok) return {};
    const data = await jsonMitLadezeit(res, seit);
    if (!data || typeof data !== "object") return {};
    const out: Record<string, SitzungsVorschauEintrag> = {};
    for (const [id, entry] of Object.entries(data as Record<string, unknown>)) {
      if (entry && typeof entry === "object") out[id] = entry as SitzungsVorschauEintrag;
    }
    return out;
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      url: URL_,
      custom_context: {
        loader: "sitzungs-summaries-data",
        file: "data/sitzungs-summaries.json",
      },
    });
    return {};
  }
}

// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund.
const cache = modulCache(fetchVorschauen, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => Object.keys(d).length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "sitzungs-summaries-data", file: "data/sitzungs-summaries.json", hintergrund: true },
    }),
});

/** Die vollen Eintraege — gebraucht nur vom "Neu erstellen" (Fingerprint). */
export function getSitzungsVorschauEintraege(): Promise<Record<string, SitzungsVorschauEintrag>> {
  return cache.get();
}

/**
 * Sitzungs-Id -> Vorschau-Text, fuer die Ansichten.
 *
 * Eintraege ohne `text` sind die `zu_kurz`-Marker der Pipeline: geprueft, aber
 * ohne Vorschau. Sie bleiben unsichtbar, statt eine leere Kachel zu rendern.
 */
export async function getSitzungsVorschauen(): Promise<SitzungsVorschauMap> {
  const eintraege = await getSitzungsVorschauEintraege();
  const out: SitzungsVorschauMap = {};
  for (const [id, e] of Object.entries(eintraege)) {
    if (typeof e.text === "string" && e.text.trim()) out[id] = e.text;
  }
  return out;
}

/**
 * Verwirft den Modul-Cache, damit eine gerade neu erzeugte Vorschau sofort
 * gilt statt bis zu `REVALIDATE` Sekunden alt weiterzuleben (Zwilling zu
 * `bustSummariesCache`).
 */
export function bustSitzungsVorschauenCache(): void {
  cache.bust();
}
