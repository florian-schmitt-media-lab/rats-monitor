import type { EntityIndexEntry, EntityDetail, ByDocEntity } from "./entities";
import { isValidEntityId } from "./entities";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

// Liest das Entitaeten-Register ("Themen"): data/entities-index.json (kompakte
// Liste), data/entities-bydoc.json (Map pdf_key -> Entitaeten des Dokuments)
// und data/entities/<id>.json (Detail, on-demand). Muster analog
// lib/personen-data.ts (nur-lesen, kein SDK, modul-lokaler TTL-Cache). Die
// Dateien sind OPTIONAL: fehlen sie (z.B. Register noch nie gebaut), degradiert
// das Feature still — keine Chips, /themen zeigt den leeren Zustand. Fuer
// Dev/Smoke kann per ENTITIES_LOCAL_DIR aus einem lokalen Ordner statt aus GCS
// gelesen werden (Output von build_entities.py --local-out <dir>).

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const LOCAL_DIR = process.env.ENTITIES_LOCAL_DIR;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

// Map pdf_key (unquoted GCS-Objekt-Key) -> Entitaeten dieses Dokuments.
export type EntitiesByDoc = Record<string, ByDocEntity[]>;

// Liest eine lokale JSON-Datei. Fehlende Datei -> null (erwartet, wie ein 404).
// Andere Fehler werfen (werden vom Aufrufer gemeldet) — nie stumm schlucken.
async function readLocalJson(rel: string): Promise<unknown | null> {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");
  try {
    const buf = await fs.readFile(path.join(LOCAL_DIR as string, rel), "utf-8");
    return JSON.parse(buf);
  } catch (err) {
    if ((err as NodeJS.ErrnoException)?.code === "ENOENT") return null;
    throw err;
  }
}

// `strikt`: ein Ladefehler (alles außer 404) wird nach dem Melden geworfen
// statt als null zurückgegeben. Für ISR-Seiten, die aus null ein notFound()
// machen: das würde 300 s lang für alle gecacht, ein Wurf nicht
// (lib/detailseiten-ladefehler.test.ts).
export async function getEntity(
  id: string,
  { strikt = false }: { strikt?: boolean } = {}
): Promise<EntityDetail | null> {
  if (!isValidEntityId(id)) return null; // Path-Traversal/SSRF-Schutz
  const rel = `entities/${id}.json`;
  const url = `${PUBLIC_BASE}/data/${rel}`;
  try {
    if (LOCAL_DIR) {
      return (await readLocalJson(rel)) as EntityDetail | null;
    }
    const seit = Date.now();
    const res = await fetch(url);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`GCS ${res.status} fuer ${url}`);
    return (await jsonMitLadezeit(res, seit)) as EntityDetail;
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      url,
      custom_context: { loader: "entities-data", id },
    });
    if (strikt) throw err;
    return null;
  }
}

// Gemeinsames Fetch-Muster fuer die beiden Register-Dateien: 404/fehlende
// Datei -> Default (still, Feature optional); echte Fehler -> reporten +
// Default (frontend/CLAUDE.md: Silent Fallback -> reporten, nie leer catchen).
async function fetchRegisterFile<T>(
  rel: string,
  parse: (data: unknown) => T,
  empty: T
): Promise<T> {
  const url = `${PUBLIC_BASE}/data/${rel}`;
  try {
    const data = LOCAL_DIR
      ? await readLocalJson(rel)
      : await (async () => {
          const seit = Date.now();
          const res = await fetch(url);
          if (res.status === 404) return null; // fehlende Datei -> Feature degradiert still
          if (!res.ok) throw new Error(`GCS ${res.status} fuer ${url}`);
          return jsonMitLadezeit(res, seit);
        })();
    return data == null ? empty : parse(data);
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      url,
      custom_context: { loader: "entities-data", file: rel },
    });
    return empty;
  }
}

// --- Index + bydoc: modul-lokale TTL-Caches wie gremien-/personen-data.ts ---
// (praeventiv am 2-MB-Data-Cache-Limit vorbei; die Fetches werfen nie, daher
// schlichter TTL-Cache mit In-Flight-Dedup, ohne Stale-Fallback.)
// Modul-lokaler Cache je Datei (lib/modul-cache): nach Ablauf der TTL alter
// Stand sofort, Nachladen im Hintergrund. fetchRegisterFile meldet selbst und
// wirft nie.
function makeCachedLoader<T>(fetcher: () => Promise<T>): () => Promise<T> {
  const cache = modulCache(fetcher, {
    ttlMs: REVALIDATE * 1000,
    hintergrund: nachDerAntwort,
    fehler: (err) =>
      reportServerError(err, {
        source: "server-manual",
        custom_context: { loader: "entities-data", hintergrund: true },
      }),
  });
  return () => cache.get();
}

export const getEntitiesIndex: () => Promise<EntityIndexEntry[]> = makeCachedLoader(
  () =>
    fetchRegisterFile(
      "entities-index.json",
      (data) => {
        const entities = (data as { entities?: unknown })?.entities;
        return Array.isArray(entities) ? (entities as EntityIndexEntry[]) : [];
      },
      [] as EntityIndexEntry[]
    )
);

export const getEntitiesByDoc: () => Promise<EntitiesByDoc> = makeCachedLoader(
  () =>
    fetchRegisterFile(
      "entities-bydoc.json",
      (data) => {
        const docs = (data as { docs?: unknown })?.docs;
        return docs && typeof docs === "object" ? (docs as EntitiesByDoc) : {};
      },
      {} as EntitiesByDoc
    )
);
