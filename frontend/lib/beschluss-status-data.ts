// Liest den je Vorlage festgestellten Beschluss-Status (data/beschluss-status.json)
// aus GCS. Analog zu lib/summaries-data.ts: eine SEPARATE, optionale
// Referenzdatei, geschrieben vom Pipeline-Repo (build_beschluss_status.py).
// Die Web-App liest nur, schreibt nichts.
//
// Zwei Dinge werden hier bewusst weggeschnitten: `beleg`/`pdf_url` (die
// Nachprüfbarkeit braucht nur die Detailseite, im Explorer wären es Hunderte
// Kilobyte RSC-Payload auf einer Seite, deren Payload ohnehin die
// Skalierungswand ist) und `fingerprint`/`klassifiziert_am`/`model` (reine
// Pipeline-Buchführung).

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import type { BeschlussDetail, StatusEintrag, StatusMap } from "@/lib/beschluss-status";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const STATUS_URL = `${PUBLIC_BASE}/data/beschluss-status.json`;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

export type BeschlussStatusDaten = {
  /** Vorlagenarten, für die überhaupt ein Status erhoben wird. */
  arten: string[];
  /** Schlank, für den Explorer: nur {ergebnis, mehrheit} je Vorlage. */
  status: StatusMap;
  /**
   * Die vollen Einträge inkl. `beleg`/`pdf_url` — nur für die Detailseite.
   * Sie bleiben auf dem SERVER (modul-lokaler Cache) und gehen nie in den
   * Explorer-Payload; die Detailseite pickt genau einen heraus.
   */
  detail: Record<string, BeschlussDetail>;
};

const LEER: BeschlussStatusDaten = { arten: [], status: {}, detail: {} };

async function fetchStatus(): Promise<BeschlussStatusDaten> {
  try {
    const seit = Date.now();
    const res = await fetch(STATUS_URL);
    if (!res.ok) return LEER;
    const data = await jsonMitLadezeit(res, seit);
    if (!data || typeof data !== "object") return LEER;
    const roh = (data as { status?: unknown }).status;
    const arten = (data as { arten?: unknown }).arten;
    const status: StatusMap = {};
    const detail: Record<string, BeschlussDetail> = {};
    if (roh && typeof roh === "object") {
      for (const [id, eintrag] of Object.entries(roh as Record<string, unknown>)) {
        const e = eintrag as Partial<BeschlussDetail> | null;
        if (!e || typeof e.ergebnis !== "string" || !e.ergebnis) continue;
        const schlank: StatusEintrag = {
          ergebnis: e.ergebnis,
          mehrheit: typeof e.mehrheit === "string" ? e.mehrheit : "unklar",
        };
        status[id] = schlank;
        detail[id] = {
          ...schlank,
          stufe: typeof e.stufe === "string" ? e.stufe : undefined,
          gremium: typeof e.gremium === "string" ? e.gremium : null,
          sitzungsdatum: typeof e.sitzungsdatum === "string" ? e.sitzungsdatum : null,
          beleg: typeof e.beleg === "string" ? e.beleg : undefined,
          pdf_url: typeof e.pdf_url === "string" ? e.pdf_url : null,
        };
      }
    }
    return {
      arten: Array.isArray(arten) ? arten.filter((a) => typeof a === "string") : [],
      status,
      detail,
    };
  } catch (err) {
    // Optional: fehlt/faellt die Datei aus, degradiert der Explorer still — die
    // Status-Facette rendert dann gar nicht (siehe explorer-client). Der Fehler
    // wird aber NICHT stumm geschluckt (frontend/CLAUDE.md: Silent Fallback ->
    // reporten), sondern serverseitig gemeldet.
    await reportServerError(err, {
      source: "server-manual",
      url: STATUS_URL,
      custom_context: {
        loader: "beschluss-status-data",
        file: "data/beschluss-status.json",
      },
    });
    return LEER;
  }
}

// Modul-lokaler In-Memory-Cache mit TTL + In-Flight-Dedup (analog
// summaries-data.ts). Praeventiv am Data Cache vorbei (2-MB-Limit).
// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund.
const cache = modulCache(fetchStatus, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => d === LEER,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "beschluss-status-data", file: "data/beschluss-status.json", hintergrund: true },
    }),
});

export function getBeschlussStatus(): Promise<BeschlussStatusDaten> {
  return cache.get();
}

export function bustBeschlussStatusCache(): void {
  cache.bust();
}
