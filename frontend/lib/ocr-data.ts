// Liest die Liste der per OCR (Document AI) durchsuchbar gemachten Dokumente
// (data/ocr-docs.json) aus GCS. Analog zu lib/gremien-data.ts: eine SEPARATE,
// optionale Referenzdatei = ein JSON-Array der vollstaendigen oeffentlichen
// GCS-URLs der OCR-PDFs (deckungsgleich mit den url-/pdf_view_url-Werten des
// Index). Die Web-App liest nur, schreibt nichts.

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const OCR_URL = `${PUBLIC_BASE}/data/ocr-docs.json`;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

async function fetchOcrDocs(): Promise<string[]> {
  try {
    const seit = Date.now();
    const res = await fetch(OCR_URL);
    if (!res.ok) return [];
    const data = await jsonMitLadezeit(res, seit);
    // Nur Strings uebernehmen (robust gegen Muell in der Datei).
    return Array.isArray(data) ? data.filter((x): x is string => typeof x === "string") : [];
  } catch (err) {
    // Optional: fehlt die Datei, degradiert der Explorer still — der OCR-Filter
    // findet dann schlicht keine Treffer (leeres Set), kein Crash. Der Fehler
    // wird aber gemeldet (frontend/CLAUDE.md: Silent Fallback -> reporten).
    await reportServerError(err, {
      source: "server-manual",
      url: OCR_URL,
      custom_context: { loader: "ocr-data", file: "data/ocr-docs.json" },
    });
    return [];
  }
}

// Modul-lokaler In-Memory-Cache mit TTL + In-Flight-Dedup (analog
// explorer-data.ts). ocr-docs.json ist heute klein, nutzt aber dasselbe Muster
// -> praeventiv am Data Cache vorbei (2-MB-Limit), falls die Liste waechst.
// fetchOcrDocs wirft nie (faellt auf []), daher schlichter TTL-Cache.
// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund.
const cache = modulCache(fetchOcrDocs, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => d.length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "ocr-data", file: "data/ocr-docs.json", hintergrund: true },
    }),
});

export function getOcrDocs(): Promise<string[]> {
  return cache.get();
}
