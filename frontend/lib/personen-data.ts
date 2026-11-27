import type { PersonProfil, PersonIndexEntry } from "./personen";
import { isValidPersonId } from "./personen";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

// Liest die Personenprofile (data/personen/<id>.json) + den Index. Ein Profil je
// Datei -> on-demand geladen (skaliert aufs Archiv, kein Riesen-Index). Muster
// analog lib/gremien-data.ts (nur-lesen, kein SDK). Fuer Dev/Smoke kann per
// PERSONEN_LOCAL_DIR aus einem lokalen Ordner statt aus GCS gelesen werden.

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const LOCAL_DIR = process.env.PERSONEN_LOCAL_DIR;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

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
export async function getPerson(
  id: string,
  { strikt = false }: { strikt?: boolean } = {}
): Promise<PersonProfil | null> {
  if (!isValidPersonId(id)) return null; // Path-Traversal/SSRF-Schutz
  const rel = `personen/${id}.json`;
  const url = `${PUBLIC_BASE}/data/${rel}`;
  try {
    if (LOCAL_DIR) {
      return (await readLocalJson(rel)) as PersonProfil | null;
    }
    const seit = Date.now();
    const res = await fetch(url);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`GCS ${res.status} fuer ${url}`);
    return (await jsonMitLadezeit(res, seit)) as PersonProfil;
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      url,
      custom_context: { loader: "personen-data", id },
    });
    if (strikt) throw err;
    return null;
  }
}

// --- Index (Suche/Verlinkung), modul-lokaler TTL-Cache wie gremien-data.ts ---
async function fetchIndex(): Promise<PersonIndexEntry[]> {
  const rel = "personen-index.json";
  const url = `${PUBLIC_BASE}/data/${rel}`;
  try {
    const data = LOCAL_DIR
      ? await readLocalJson(rel)
      : await (async () => {
          const seit = Date.now();
          const res = await fetch(url);
          if (!res.ok) throw new Error(`GCS ${res.status}`);
          return jsonMitLadezeit(res, seit);
        })();
    return Array.isArray(data) ? (data as PersonIndexEntry[]) : [];
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      url,
      custom_context: { loader: "personen-data", file: "personen-index.json" },
    });
    return [];
  }
}

// Modul-lokaler Cache (lib/modul-cache): nach Ablauf der TTL alter Stand
// sofort, Nachladen im Hintergrund. fetchIndex meldet selbst und wirft nie.
const indexCache = modulCache(fetchIndex, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => d.length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "personen-data", file: "personen-index.json", hintergrund: true },
    }),
});

export function getPersonIndex(): Promise<PersonIndexEntry[]> {
  return indexCache.get();
}
