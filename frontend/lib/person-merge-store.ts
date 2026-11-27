// Server-seitige Persistenz der redaktionellen Merge-Overrides im PRIVATEN
// GCS-Bucket (derselbe wie Feedback/Preferences — die Einträge tragen die
// Redakteurs-E-Mail als Audit, deshalb nicht in den public-read Daten-Bucket).
// EIN Objekt für alle Overrides:
//   overrides/person-merge.json — { force_same: [...], force_split: [...] }
//
// Gelesen wird es außer vom Frontend auch vom wöchentlichen Personen-Job
// (build_personen_index._load_bucket_overrides, App-SA hat objectViewer) —
// Key/Format hier und dort synchron halten. NUR aus Server-Code importieren.

import { getPrivateBucket } from "@/lib/gcs-private-bucket";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import type { OverrideEntry, OverridesDoc } from "@/lib/person-merge-curation";

export const OVERRIDES_KEY = "overrides/person-merge.json";

export const EMPTY_OVERRIDES: OverridesDoc = { force_same: [], force_split: [] };

export function isMergeStoreConfigured(): boolean {
  return Boolean(process.env.FEEDBACK_GCS_BUCKET);
}

function sanitizeEntries(raw: unknown): OverrideEntry[] {
  if (!Array.isArray(raw)) return [];
  const out: OverrideEntry[] = [];
  for (const e of raw) {
    if (!e || typeof e !== "object") continue;
    const pair = (e as { pair?: unknown }).pair;
    if (!Array.isArray(pair) || pair.length !== 2) continue;
    const [a, b] = pair;
    if (typeof a !== "string" || typeof b !== "string" || !a || !b || a === b) continue;
    const von = (e as { von?: unknown }).von;
    const am = (e as { am?: unknown }).am;
    out.push({
      pair: [a, b],
      von: typeof von === "string" ? von : "",
      am: typeof am === "string" ? am : "",
    });
  }
  return out;
}

/** Härtet den (nicht vertrauenswürdigen) Dateiinhalt zum OverridesDoc. */
export function parseOverridesDoc(raw: unknown): OverridesDoc {
  if (!raw || typeof raw !== "object") return EMPTY_OVERRIDES;
  return {
    force_same: sanitizeEntries((raw as { force_same?: unknown }).force_same),
    force_split: sanitizeEntries((raw as { force_split?: unknown }).force_split),
  };
}

/** Lädt das Overrides-Dokument; fehlende Datei = leeres Dokument. */
export async function loadOverrides(): Promise<OverridesDoc> {
  const file = getPrivateBucket().file(OVERRIDES_KEY);
  const [exists] = await file.exists();
  if (!exists) return EMPTY_OVERRIDES;
  const [buf] = await file.download();
  try {
    return parseOverridesDoc(JSON.parse(buf.toString("utf8")));
  } catch (err) {
    // Datei existiert, parst aber nicht: echte Korruption — melden. Der Aufrufer
    // bekommt das leere Dokument; der Wochenjob-Loader wirft in dem Fall selbst.
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { route: "person-merge-load", key: OVERRIDES_KEY },
    });
    return EMPTY_OVERRIDES;
  }
}

/** Speichert das Overrides-Dokument (überschreibt). */
export async function saveOverrides(doc: OverridesDoc): Promise<void> {
  await getPrivateBucket()
    .file(OVERRIDES_KEY)
    .save(JSON.stringify(doc), { contentType: "application/json", resumable: false });
}
