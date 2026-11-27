// Schreibzugriff des "Neu erstellen" auf data/sitzungs-summaries.json im
// öffentlichen Daten-Bucket. Dasselbe Read-Merge-Write mit
// GCS-Generation-Precondition wie bei den Vorlagen-Zusammenfassungen
// (lib/summaries-store) — das Gegenstück zu build_sitzungs_summaries._speichere
// auf der Python-Seite, das dort über s3util.cas_update läuft.
//
// NUR aus Server-Code importieren.

import { getPublicBucket } from "./gcs-public-bucket";
import { saveSummaryToFile, type SummariesFileLike } from "./summaries-store";

const KEY = "data/sitzungs-summaries.json";

/** Ein Eintrag im Format von build_sitzungs_summaries.run. */
export type SitzungsVorschauEntry = {
  text: string;
  model: string;
  generated_at: string;
  prompt_version: string;
  /**
   * Der Stand, mit dem der letzte PIPELINE-Lauf gearbeitet hat (Termin + Menge
   * der Einladungen). Er wird beim Nacherzeugen unverändert durchgeschrieben,
   * NICHT neu berechnet: hinge er an einer zweiten Ableitung im Frontend, hielte
   * der nächste Pass diese Fassung für veraltet und ersetzte sie samt dem
   * Feedback, das jemand hineingesteckt hat.
   */
  fingerprint?: string;
  sitzungsdatum?: string | null;
  quellen?: { url: string; label: string }[];
};

export async function saveSitzungsVorschau(
  id: string,
  entry: SitzungsVorschauEntry,
): Promise<void> {
  const file = getPublicBucket().file(KEY) as unknown as SummariesFileLike;
  await saveSummaryToFile(file, id, entry);
}
