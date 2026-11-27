// Read-Modify-Write auf eine JSON-Datei in GCS mit Generations-Vorbedingung
// (Projektregel: wer einen gelesenen Stand verändert, schreibt per CAS, sonst
// macht der zweite Schreiber die Änderung des ersten spurlos rückgängig).
// Dasselbe Muster wie lib/storyalarm-nutzer-store.ts, hier generisch.

/** Schmale Sicht auf @google-cloud/storage File, injizierbar für Tests. */
export type CasFileLike = {
  getMetadata(): Promise<[{ generation?: number | string }]>;
  download(): Promise<[Buffer]>;
  save(
    data: string,
    options: { contentType: string; resumable: boolean; preconditionOpts: { ifGenerationMatch: number } },
  ): Promise<unknown>;
};

const MAX_VERSUCHE = 5;

function hatCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/** Stand samt Generation; fehlt die Datei, `parse(undefined)` und Generation 0 („nur anlegen"). */
export async function leseMitGeneration<T>(
  file: CasFileLike,
  parse: (raw: unknown) => T,
): Promise<{ wert: T; generation: number }> {
  try {
    const [meta] = await file.getMetadata();
    const [buf] = await file.download();
    return { wert: parse(JSON.parse(buf.toString("utf8"))), generation: Number(meta.generation ?? 0) };
  } catch (err) {
    if (hatCode(err, 404)) return { wert: parse(undefined), generation: 0 };
    throw err;
  }
}

/** Liest, ändert, schreibt mit Vorbedingung; bei Konflikt von vorn. `null` aus `aendern` = nichts schreiben. */
export async function casUpdate<T>(
  file: CasFileLike,
  parse: (raw: unknown) => T,
  aendern: (wert: T) => T | null,
): Promise<T> {
  let letzter: unknown = null;
  for (let i = 0; i < MAX_VERSUCHE; i++) {
    const { wert, generation } = await leseMitGeneration(file, parse);
    const neu = aendern(wert);
    if (neu === null) return wert;
    try {
      await file.save(JSON.stringify(neu), {
        contentType: "application/json; charset=utf-8",
        resumable: false,
        preconditionOpts: { ifGenerationMatch: generation },
      });
      return neu;
    } catch (err) {
      if (!hatCode(err, 412)) throw err;
      letzter = err;
    }
  }
  throw new Error(`gcs-cas: Schreib-Konflikt nach ${MAX_VERSUCHE} Versuchen`, { cause: letzter });
}
