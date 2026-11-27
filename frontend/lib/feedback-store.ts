// Server-seitige Persistenz der Redakteur-Feedbacks im PRIVATEN GCS-Bucket
// (getrennt vom public-read Daten-Bucket). Ein Objekt pro Feedback:
//   feedback/<id>.json          — der Datensatz (StoredFeedback)
//   feedback/<id>.<ext>         — der Screenshot (nur wenn vorhanden)
//
// Credentials: dedizierter Least-Privilege-SA (objectAdmin nur auf diesem
// Bucket) via FEEDBACK_GCP_SA_KEY (base64-JSON) — analog zu s3util.py im
// Pipeline-Repo. Auf Vercel gibt es keine ADC → der Key muss als Env-Var
// gesetzt sein. NUR aus Server-Code importieren (Node-only: Buffer + SDK).

import type { FeedbackPayload } from "@/lib/feedback-email";
import { getPrivateBucket } from "@/lib/gcs-private-bucket";
import {
  type StoredFeedback,
  feedbackJsonKey,
  screenshotObjectKey,
  screenshotContentType,
  buildStoredFeedback,
  sortByReceivedAtDesc,
  isValidFeedbackId,
} from "@/lib/feedback-record";

const PREFIX = "feedback/";
const EXTS = ["webp", "jpeg", "png"] as const;
type Ext = (typeof EXTS)[number];

/** Ist der Store überhaupt konfiguriert? (Bucket-Name gesetzt.) */
export function isFeedbackStoreConfigured(): boolean {
  return Boolean(process.env.FEEDBACK_GCS_BUCKET);
}

// Bucket-Auflösung (privater Bucket + Least-Privilege-SA) zentral geteilt mit
// dem Preferences-Store — s. lib/gcs-private-bucket.ts.
const getBucket = getPrivateBucket;

/**
 * Persistiert ein Feedback (JSON + optional Screenshot). Schreibt erst den
 * Screenshot, dann das JSON — so referenziert ein gelistetes JSON immer ein
 * bereits vorhandenes Bild.
 */
export async function saveFeedback(
  payload: FeedbackPayload,
  screenshot: { ext: Ext; buffer: Buffer } | null,
  opts: { id: string; receivedAt: string },
): Promise<StoredFeedback> {
  const bucket = getBucket();
  const record = buildStoredFeedback(payload, {
    id: opts.id,
    receivedAt: opts.receivedAt,
    screenshotExt: screenshot?.ext,
  });

  if (screenshot) {
    await bucket.file(screenshotObjectKey(opts.id, screenshot.ext)).save(screenshot.buffer, {
      contentType: screenshotContentType(screenshot.ext),
      resumable: false,
    });
  }
  await bucket.file(feedbackJsonKey(opts.id)).save(JSON.stringify(record), {
    contentType: "application/json",
    resumable: false,
  });
  return record;
}

/** Alle Feedbacks, neueste zuerst. Defekte/halb-geschriebene JSONs werden übersprungen. */
export async function listFeedback(): Promise<StoredFeedback[]> {
  const bucket = getBucket();
  const [files] = await bucket.getFiles({ prefix: PREFIX });
  const jsons = files.filter((f) => f.name.endsWith(".json"));
  const records = await Promise.all(
    jsons.map(async (f) => {
      try {
        const [buf] = await f.download();
        return JSON.parse(buf.toString("utf8")) as StoredFeedback;
      } catch {
        return null;
      }
    }),
  );
  return sortByReceivedAtDesc(
    records.filter((r): r is StoredFeedback => Boolean(r) && typeof r?.id === "string"),
  );
}

/** Ein einzelnes Feedback, oder null, wenn es fehlt. */
export async function readFeedback(id: string): Promise<StoredFeedback | null> {
  if (!isValidFeedbackId(id)) return null;
  try {
    const [buf] = await getBucket().file(feedbackJsonKey(id)).download();
    return JSON.parse(buf.toString("utf8")) as StoredFeedback;
  } catch (err) {
    if (hasCode(err, 404)) return null;
    throw err;
  }
}

/** Screenshot-Bytes eines Feedbacks (durch die geschützte Route gestreamt). */
export async function readScreenshot(
  id: string,
  ext: string,
): Promise<{ buffer: Buffer; contentType: string } | null> {
  if (!isValidFeedbackId(id)) return null;
  if (!EXTS.includes(ext as Ext)) return null;
  const bucket = getBucket();
  const file = bucket.file(screenshotObjectKey(id, ext as Ext));
  const [exists] = await file.exists();
  if (!exists) return null;
  const [buf] = await file.download();
  return { buffer: buf, contentType: screenshotContentType(ext as Ext) };
}

// Schmale Sicht auf @google-cloud/storage File — injizierbar für Tests.
export type FeedbackFileLike = {
  getMetadata(): Promise<[{ generation?: number | string }]>;
  download(): Promise<[Buffer]>;
  save(
    data: string,
    options: {
      contentType: string;
      resumable: boolean;
      preconditionOpts: { ifGenerationMatch: number };
    },
  ): Promise<unknown>;
};

const MAX_SAVE_RETRIES = 5;

function hasCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/**
 * Setzt bzw. entfernt `handledAt` in einem Feedback-JSON. Read-Modify-Write
 * mit Generation-Precondition: klicken zwei Admins gleichzeitig, liest der
 * zweite nach dem 412 neu, statt den Stand des ersten zu überschreiben.
 *
 * Schon behandelt bleibt beim ersten Zeitpunkt (kein Schreiben). Fehlt das
 * Objekt (inzwischen gelöscht), kommt `null` zurück und nichts wird angelegt.
 */
export async function setHandledInFile(
  file: FeedbackFileLike,
  handled: boolean,
  nowIso: string,
): Promise<StoredFeedback | null> {
  let lastErr: unknown = null;
  for (let attempt = 0; attempt < MAX_SAVE_RETRIES; attempt++) {
    let generation: number;
    let record: StoredFeedback;
    try {
      const [meta] = await file.getMetadata();
      generation = Number(meta.generation ?? 0);
      const [buf] = await file.download();
      record = JSON.parse(buf.toString("utf8")) as StoredFeedback;
    } catch (err) {
      if (hasCode(err, 404)) return null;
      throw err;
    }

    if (handled === Boolean(record.handledAt)) return record;
    const next: StoredFeedback = { ...record };
    if (handled) next.handledAt = nowIso;
    else delete next.handledAt;

    try {
      await file.save(JSON.stringify(next), {
        contentType: "application/json",
        resumable: false,
        preconditionOpts: { ifGenerationMatch: generation },
      });
      return next;
    } catch (err) {
      if (!hasCode(err, 412)) throw err;
      lastErr = err;
    }
  }
  throw new Error(
    `Feedback: Schreib-Konflikt nach ${MAX_SAVE_RETRIES} Versuchen nicht auflösbar`,
    { cause: lastErr },
  );
}

/** Markiert ein Feedback als behandelt bzw. wieder offen. `null` = nicht gefunden. */
export async function setFeedbackHandled(
  id: string,
  handled: boolean,
  nowIso: string,
): Promise<StoredFeedback | null> {
  if (!isValidFeedbackId(id)) throw new Error("invalid feedback id");
  const file = getBucket().file(feedbackJsonKey(id)) as unknown as FeedbackFileLike;
  return setHandledInFile(file, handled, nowIso);
}

/** Hartes Löschen: JSON + evtl. Screenshot (jede Extension), idempotent. */
export async function deleteFeedback(id: string): Promise<void> {
  if (!isValidFeedbackId(id)) throw new Error("invalid feedback id");
  const bucket = getBucket();
  await bucket.file(feedbackJsonKey(id)).delete({ ignoreNotFound: true });
  await Promise.all(
    EXTS.map((ext) => bucket.file(screenshotObjectKey(id, ext)).delete({ ignoreNotFound: true })),
  );
}
