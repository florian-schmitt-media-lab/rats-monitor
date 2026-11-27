// Gemeinsame Storage-Client-Konstruktion aus einem Service-Account-Key
// (base64-JSON, Fallback rohes JSON, Fallback ADC ohne Key). Geteilt von
// gcs-private-bucket.ts (Feedback/Prefs, FEEDBACK_GCP_SA_KEY) und
// gcs-public-bucket.ts (Summaries-Write, SUMMARIES_GCP_SA_KEY) — die
// Trust-Domänen bleiben getrennt (eigene SAs/Env-Vars/Buckets), nur das
// identische Key-Parsing liegt an EINER Stelle. NUR aus Server-Code
// importieren (Node-only: Buffer + SDK).

import { Storage } from "@google-cloud/storage";

export function storageFromSaKey(
  rawKey: string | undefined,
  project: string | undefined,
): Storage {
  if (!rawKey) {
    // Kein Key → Application Default Credentials (nur lokal/Cloud Run relevant).
    return new Storage(project ? { projectId: project } : {});
  }
  let info: { project_id?: string };
  try {
    info = JSON.parse(Buffer.from(rawKey, "base64").toString("utf8"));
  } catch {
    info = JSON.parse(rawKey); // Fallback: rohes JSON statt base64
  }
  return new Storage({
    projectId: project || info.project_id,
    credentials: info as Record<string, string>,
  });
}
