import type { GremienHistorie } from "./gremien-stand";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache, type ModulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

// Liest die datierte Mitglieder-Historie einer Kommune
// (data/gremien-historie/<slug>.json) aus GCS.
//
// **Warum eine eigene Datei je Kommune und nicht ein Feld in gremien.json.**
// `gremien.json` geht komplett an jeden Client (1,6 MB). Die Historie ist ein
// Vielfaches davon — der Rat einer großen Stadt allein trägt ein
// Mehrfaches seiner laufenden Sitze an Mitgliedschaften. Sie bleibt deshalb auf dem SERVER, und in die Seite wandert
// nur die aufgelöste Liste EINES Gremiums zu EINEM Stichtag.
//
// **Eine fehlende Datei ist der Normalfall, kein Fehler.** Mitgliedschafts-
// Zeiträume liefern nur OParl und ALLRIS (etwa lkos); die übrigen Kommunen haben schlicht keine. 404 heisst
// hier „keine datierte Historie", und jede Ansicht fällt dann auf den heutigen
// Stand samt Warnsatz zurück (s. lib/gremien-stand.besetzungZumStand).

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
// Fuer Dev/Abnahme: aus einem lokalen Ordner statt aus GCS lesen (Muster
// PERSONEN_LOCAL_DIR). Gebraucht, solange der Wochenjob das Artefakt noch nicht
// geschrieben hat — `gremien_besetzung.baue_alle` erzeugt denselben Inhalt aus
// einer lokalen Datenbank.
const LOCAL_DIR = process.env.GREMIEN_HISTORIE_LOCAL_DIR;
export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

// Path-Traversal/SSRF-Schutz wie `isValidPersonId`: der Slug kommt aus dem
// Pfad und darf nie in die URL durchschlagen, wenn er nicht wie ein Slug aussieht.
function istSlug(slug: string): boolean {
  return /^[a-z0-9_-]{1,64}$/.test(slug);
}

const caches = new Map<string, ModulCache<GremienHistorie | null>>();

async function fetchHistorie(slug: string): Promise<GremienHistorie | null> {
  const url = `${PUBLIC_BASE}/data/gremien-historie/${slug}.json`;
  try {
    if (LOCAL_DIR) {
      const fs = await import("node:fs/promises");
      const path = await import("node:path");
      try {
        return JSON.parse(await fs.readFile(path.join(LOCAL_DIR, `${slug}.json`), "utf-8"));
      } catch (err) {
        // Fehlende Datei ist hier derselbe erwartete Fall wie ein 404.
        if ((err as NodeJS.ErrnoException)?.code === "ENOENT") return null;
        throw err;
      }
    }
    const seit = Date.now();
    const res = await fetch(url);
    if (res.status === 404) return null; // erwartet: Kommune ohne datierte Quelle
    if (!res.ok) throw new Error(`GCS ${res.status} fuer ${url}`);
    const data = await jsonMitLadezeit(res, seit);
    return data && typeof data === "object" ? (data as GremienHistorie) : null;
  } catch (err) {
    // Silent fallback -> reporten (frontend/CLAUDE.md). Die Ansicht zeigt dann
    // den heutigen Stand, was richtig bleibt, nur weniger genau.
    await reportServerError(err, {
      source: "server-manual",
      url,
      custom_context: { loader: "gremien-historie-data", slug },
    });
    return null;
  }
}

/**
 * Die Historie einer Kommune, modul-lokal je Slug gecacht (lib/modul-cache:
 * nach Ablauf alter Stand sofort, Nachladen im Hintergrund), eine Karte statt
 * einer Variablen, weil die Sitzungs- und die Gremienseite je nach Pfad eine
 * andere Kommune fragen. fetchHistorie wirft nie, es liefert bei 404 UND bei
 * einem GCS-Fehler `null`; `leer` sorgt dafür, dass ein solches `null` eine
 * schon geladene Historie nicht ersetzt (Projektregel „ein leerer Wert ersetzt
 * nie einen gefüllten"). Für eine Kommune ohne Quelle bleibt es beim `null`.
 */
export function getGremienHistorie(slug: string): Promise<GremienHistorie | null> {
  if (!istSlug(slug)) return Promise.resolve(null);
  let cache = caches.get(slug);
  if (!cache) {
    cache = modulCache(() => fetchHistorie(slug), {
      ttlMs: REVALIDATE * 1000,
      hintergrund: nachDerAntwort,
      leer: (d) => d === null,
      fehler: (err) =>
        reportServerError(err, {
          source: "server-manual",
          custom_context: { loader: "gremien-historie-data", slug, hintergrund: true },
        }),
    });
    caches.set(slug, cache);
  }
  return cache.get();
}
