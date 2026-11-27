// Schreibzugriff auf den PUBLIC-READ Daten-Bucket (GCS_BUCKET) — nur für die
// Zusammenfassungs-Regenerierung (data/summaries.json). Reines LESEN der
// öffentlichen Indexe bleibt credential-frei (HTTPS-GET, s. explorer-data.ts);
// dieses Modul wird ausschließlich zum SCHREIBEN gebraucht.
//
// Credentials: dedizierter Least-Privilege-SA (objectAdmin nur auf dem
// Daten-Bucket) via SUMMARIES_GCP_SA_KEY (base64-JSON) — bewusst ein EIGENER
// SA + eigene Env-Var, getrennt vom Feedback-SA (anderer Bucket, andere
// Trust-Domäne) und vom mächtigen Pipeline-SA. NUR aus Server-Code importieren.

import type { Bucket } from "@google-cloud/storage";
import { storageFromSaKey } from "./gcs-storage-client";

let cachedBucket: Bucket | null = null;

export function getPublicBucket(): Bucket {
  if (cachedBucket) return cachedBucket;
  const bucketName = process.env.GCS_BUCKET || "example-ratsmonitor-data";
  const storage = storageFromSaKey(
    process.env.SUMMARIES_GCP_SA_KEY,
    process.env.GCP_PROJECT,
  );
  cachedBucket = storage.bucket(bucketName);
  return cachedBucket;
}
