import type { GremienIndex } from "./gremien";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

// Liest die Gremien-Stammdaten (data/gremien.json) aus GCS. Analog zu
// lib/explorer-data.ts, aber eine SEPARATE, selten wechselnde Referenzdatei:
// ein dict slug -> Gremium[]. Die Web-App liest nur, schreibt nichts.

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const GREMIEN_URL = `${PUBLIC_BASE}/data/gremien.json`;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

async function fetchGremien(): Promise<GremienIndex> {
  try {
    const seit = Date.now();
    const res = await fetch(GREMIEN_URL);
    if (!res.ok) return {};
    const data = await jsonMitLadezeit(res, seit);
    return data && typeof data === "object" ? (data as GremienIndex) : {};
  } catch (err) {
    // Stammdaten sind optional: fehlt die Datei, faellt der Explorer auf die
    // reine Vorlagen-Ansicht zurueck (kein Gremien-Profil / -Filter). Der Fehler
    // wird aber gemeldet (frontend/CLAUDE.md: Silent Fallback -> reporten).
    await reportServerError(err, {
      source: "server-manual",
      url: GREMIEN_URL,
      custom_context: { loader: "gremien-data", file: "data/gremien.json" },
    });
    return {};
  }
}

// Modul-lokaler In-Memory-Cache mit TTL + In-Flight-Dedup (analog
// explorer-data.ts). gremien.json ist heute klein (<2 MB), nutzt aber dasselbe
// Muster -> praeventiv am Data Cache vorbei, damit das 2-MB-Limit hier nie zur
// Falle wird, falls die Datei waechst. fetchGremien wirft nie (faellt auf {}),
// daher genuegt der schlichte TTL-Cache ohne Stale-Fallback.
// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund.
const cache = modulCache(fetchGremien, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => Object.keys(d).length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "gremien-data", file: "data/gremien.json", hintergrund: true },
    }),
});

export function getGremienData(): Promise<GremienIndex> {
  return cache.get();
}
