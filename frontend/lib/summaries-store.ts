// Schreibzugriff der Zusammenfassungs-Regenerierung auf data/summaries.json im
// öffentlichen Daten-Bucket. Read-Merge-Write MIT GCS-Generation-Precondition
// (ifGenerationMatch) + Retry — das Gegenstück zu build_summaries._write_entry
// auf der Python-Seite: schreibt der stündliche Pipeline-Lauf zwischen unserem
// GET und PUT, scheitert der PUT mit 412 und wir lesen+mergen erneut. So geht
// weder ein Pipeline- noch ein Nutzer-Eintrag verloren. NUR aus Server-Code
// importieren; die CAS-Logik ist gegen ein Fake-File-Doppel getestet.

// Relativer Import (nicht "@/lib/…"): Vitest loest den Alias nicht auf.
import { getPublicBucket } from "./gcs-public-bucket";

const SUMMARIES_KEY = "data/summaries.json";
const MAX_SAVE_RETRIES = 5;

// Ein Eintrag im Format von build_summaries.merge_summary.
export type SummaryEntry = {
  text: string;
  model: string;
  generated_at: string;
  prompt_version: string;
  // Beratungsstand, mit dem der Text entstand (build_summaries.stand_fuer).
  // Fehlt bei Alt-Einträgen und bei Vorlagen ohne protokolliertes Ergebnis.
  stand?: { stufe: string; fingerprint: string };
};

export type SummaryStore = Record<string, SummaryEntry>;

// Schmale Sicht auf @google-cloud/storage File — injizierbar für Tests.
export type SummariesFileLike = {
  getMetadata(): Promise<[{ generation?: number | string }]>;
  download(): Promise<[Buffer]>;
  save(
    data: string,
    options: {
      contentType: string;
      resumable: boolean;
      metadata: { cacheControl: string };
      preconditionOpts: { ifGenerationMatch: number };
    },
  ): Promise<unknown>;
};

function hasCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/**
 * Read-Merge-Write mit Precondition auf eine Artefakt-Datei.
 *
 * Generisch im Eintrags-Typ, weil die Sitzungsvorschau dasselbe Verfahren auf
 * `data/sitzungs-summaries.json` braucht (anderer Schlüssel-Namensraum, anderer
 * Eintrag, identisches Rennen gegen den stündlichen Pass).
 */
export async function saveSummaryToFile<T>(
  file: SummariesFileLike,
  id: string,
  entry: T,
): Promise<void> {
  let lastErr: unknown = null;
  for (let attempt = 0; attempt < MAX_SAVE_RETRIES; attempt++) {
    // Frisch lesen inkl. Generation; fehlt die Datei noch (404), ist
    // Generation 0 die "nur anlegen, wenn weiterhin niemand geschrieben
    // hat"-Precondition. Kein separates exists() — das wäre ein dritter
    // RPC pro Versuch für dieselbe Information.
    let store: Record<string, T> = {};
    let generation = 0;
    try {
      const [meta] = await file.getMetadata();
      generation = Number(meta.generation ?? 0);
      const [buf] = await file.download();
      // Bewusst KEIN try/catch um JSON.parse: eine korrupte Datei darf nie
      // still mit einem fast leeren Store überschrieben werden.
      store = JSON.parse(buf.toString("utf8") || "{}") as Record<string, T>;
    } catch (err) {
      if (!hasCode(err, 404)) throw err;
    }
    store[id] = entry;
    try {
      await file.save(JSON.stringify(store, null, 2), {
        contentType: "application/json; charset=utf-8",
        resumable: false,
        // Header wie build_summaries._write_entry, damit Pipeline- und
        // Regenerierungs-Writes ununterscheidbar konfiguriert sind.
        metadata: { cacheControl: "public, max-age=300" },
        preconditionOpts: { ifGenerationMatch: generation },
      });
      return;
    } catch (err) {
      if (!hasCode(err, 412)) throw err;
      lastErr = err; // paralleler Schreiber -> erneut lesen+mergen
    }
  }
  throw new Error(
    `Artefakt: Schreib-Konflikt nach ${MAX_SAVE_RETRIES} Versuchen nicht auflösbar`,
    { cause: lastErr },
  );
}

/** Persistiert eine (neu generierte) Zusammenfassung für alle Besucher. */
export async function saveSummary(id: string, entry: SummaryEntry): Promise<void> {
  const file = getPublicBucket().file(SUMMARIES_KEY) as unknown as SummariesFileLike;
  await saveSummaryToFile(file, id, entry);
}
