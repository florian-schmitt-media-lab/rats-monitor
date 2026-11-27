// Gemeinsamer Zugriff auf den PRIVATEN GCS-Bucket (PII, getrennt vom public-read
// Daten-Bucket). Feedback UND Nutzer-Einstellungen liegen im selben Bucket
// (FEEDBACK_GCS_BUCKET) mit demselben Least-Privilege-SA (FEEDBACK_GCP_SA_KEY),
// nur unter verschiedenen Prefixes. Dieses Modul hält die Bucket-Auflösung an
// EINER Stelle; das Key-Parsing teilt es sich mit gcs-public-bucket.ts
// (lib/gcs-storage-client.ts). NUR aus Server-Code importieren (Node-only:
// Buffer + SDK). Auf Vercel gibt es keine ADC → der SA-Key muss gesetzt sein.

import type { Bucket } from "@google-cloud/storage";
import { storageFromSaKey } from "./gcs-storage-client";

let cachedBucket: Bucket | null = null;

export function getPrivateBucket(): Bucket {
  if (cachedBucket) return cachedBucket;
  const bucketName = process.env.FEEDBACK_GCS_BUCKET;
  if (!bucketName) throw new Error("FEEDBACK_GCS_BUCKET is not set");
  const storage = storageFromSaKey(
    process.env.FEEDBACK_GCP_SA_KEY,
    process.env.GCP_PROJECT,
  );
  cachedBucket = storage.bucket(bucketName);
  return cachedBucket;
}
