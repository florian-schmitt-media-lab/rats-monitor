import type { Vorlage } from "./explorer-data";
import type { Sitzung } from "./sitzungen";
import { deuteAktuell, type GeteilterStand } from "./explorer-archiv";
import { PUBLIC_BASE, REVALIDATE, getExplorerData } from "./explorer-data";
import { getSitzungenData } from "./sitzungen-data";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { modulCache, type ModulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

// Loader fuer die zeit-geteilten Ableitungen der beiden Frontend-Indexe
// (geschrieben von `s3split.py`): die letzten `s3split.AKTUELL_MONATE` Monate
// (seit 2026-09-16 sechs, vorher zwoelf) als Standard-Ladung,
// alles Aeltere als Archiv-Datei, die `/api/explorer-archiv` nachreicht.
//
// Cache: lib/modul-cache je Artefakt (nach Ablauf alter Stand sofort,
// Nachladen im Hintergrund), fetch bewusst NACKT — die Begruendung dort gilt hier
// unveraendert und `loader-statisch.test.ts` haelt sie fest.
//
// **Der Rueckfall ist der Kern dieser Datei.** Fehlt die geteilte Fassung
// (Frontend deployt, Pipeline noch nicht — oder umgekehrt ein Rollback der
// Pipeline), liefert der Loader den VOLLEN Index mit `schnitt: null`. Damit
// verhaelt sich der Explorer exakt wie vorher: alles da, nichts nachzuladen
// (`brauchtArchiv` gibt bei `schnitt === null` immer `false` zurueck). Ein
// halb ausgerollter Stand darf die Seite nie leeren.

const URLS = {
  explorerAktuell: `${PUBLIC_BASE}/data/explorer-aktuell.json`,
  explorerArchiv: `${PUBLIC_BASE}/data/explorer-archiv.json`,
  sitzungenAktuell: `${PUBLIC_BASE}/data/sitzungen-aktuell.json`,
  sitzungenArchiv: `${PUBLIC_BASE}/data/sitzungen-archiv.json`,
} as const;

// --- Modul-lokaler Cache je Artefakt (lib/modul-cache) ---------------------
const caches = new Map<string, ModulCache<unknown>>();

/**
 * Lädt `url` und deutet sie mit `bauen`, gecacht je URL. Wirft beim ersten
 * Laden (die Aufrufer entscheiden über den Rückfall); ist schon ein Stand da,
 * bleibt er bei einem Fehler im Hintergrund stehen. `leer` hält einen leeren
 * Stand davon ab, einen gefüllten zu ersetzen (Projektregel).
 */
function hole<T>(url: string, bauen: (roh: unknown) => T, leer?: (d: T) => boolean): Promise<T> {
  let cache = caches.get(url) as ModulCache<T> | undefined;
  if (!cache) {
    cache = modulCache<T>(
      // Nacktes fetch ohne Optionen — haelt /explorer ISR-tauglich (s.
      // explorer-data.ts und loader-statisch.test.ts).
      () =>
        fetch(url).then(async (res) => {
          if (!res.ok) throw new Error(`${url} HTTP ${res.status}`);
          return bauen(await res.json());
        }),
      {
        ttlMs: REVALIDATE * 1000,
        hintergrund: nachDerAntwort,
        leer,
        fehler: (err) =>
          reportServerError(err, {
            source: "server-manual",
            url,
            custom_context: { loader: "explorer-split-data", hintergrund: true },
          }),
      },
    );
    caches.set(url, cache as ModulCache<unknown>);
  }
  return cache.get();
}

/** Leert den Modul-Cache (Webhook `/api/revalidate`, Muster bustExplorerCache). */
export function bustSplitCache(): void {
  for (const cache of caches.values()) cache.bust();
}

// Der Rueckfall wird HOECHSTENS EINMAL je Instanz gemeldet. Er ist waehrend
// eines Rollouts der erwartete Zustand (Frontend deployt, Pipeline noch nicht),
// und die Seite revalidiert alle 5 Minuten — ohne diese Bremse liefe daraus
// eine Fehlermail im Dauertakt, und genau die trainiert einem ab, hinzusehen.
// Der Befund geht trotzdem raus: einmal, mit Grund.
const gemeldet = new Set<string>();

async function aktuellOderVoll<T>(
  url: string,
  voll: () => Promise<T[]>,
  loader: string,
): Promise<GeteilterStand<T>> {
  try {
    const stand = await hole(url, (roh) => deuteAktuell<T>(roh), (d) => !d || d.records.length === 0);
    if (stand) return stand;
    throw new Error(`${url}: kein geteilter Stand (Schema?)`);
  } catch (err) {
    // Silent Fallback -> melden (frontend/CLAUDE.md). Bis die Pipeline die
    // Ableitung zum ersten Mal geschrieben hat, ist das der erwartete Weg;
    // danach ist jede Meldung ein echter Befund.
    if (!gemeldet.has(url)) {
      gemeldet.add(url);
      await reportServerError(err, {
        source: "server-manual",
        url,
        custom_context: { loader, fallback: "voller Index ohne Zeit-Split",
                          hinweis: "einmalig je Instanz gemeldet" },
      });
    }
    return { records: await voll(), schnitt: null, archiv: [] };
  }
}

export function getExplorerAktuell(): Promise<GeteilterStand<Vorlage>> {
  return aktuellOderVoll(URLS.explorerAktuell, getExplorerData,
                         "explorer-split-data/explorer-aktuell");
}

export function getSitzungenAktuell(): Promise<GeteilterStand<Sitzung>> {
  return aktuellOderVoll(URLS.sitzungenAktuell, getSitzungenData,
                         "explorer-split-data/sitzungen-aktuell");
}

/**
 * Der Archiv-Teil.
 *
 * Fehlt die Datei (404), gibt es nichts nachzuladen: `[]`. Das ist der Stand
 * eines halben Rollouts, in dem der Explorer das Archiv ohnehin nie anfordert.
 *
 * Jeder ANDERE Fehler wirft — frueher kam auch dann `[]` zurueck, und die
 * force-static Archiv-Route cachte einen leeren Teil fuer das ganze
 * ISR-Fenster; der Explorer meldete „Das Archiv ist geladen" mit einem
 * Achtel weniger Treffern. Geworfen behaelt ISR den letzten guten Stand (die
 * Route wirft weiter), und ein Build scheitert, statt ein leeres Archiv
 * auszuliefern. Ein warmer Modul-Cache liefert vorher ohnehin den alten Stand
 * (lib/modul-cache in `hole`).
 */
async function archivTeil<T>(url: string, loader: string): Promise<T[]> {
  try {
    return await hole(url, (roh) => {
      const o = roh as Record<string, unknown> | null;
      if (!Array.isArray(o?.records)) throw new Error(`${url}: keine records (Schema?)`);
      return o!.records as T[];
    }, (d) => d.length === 0);
  } catch (err) {
    const fehlt = err instanceof Error && err.message.endsWith("HTTP 404");
    if (!gemeldet.has(url)) {
      gemeldet.add(url);
      await reportServerError(err, {
        source: "server-manual",
        url,
        custom_context: {
          loader,
          folge: fehlt ? "kein Archiv (Datei fehlt)" : "Archiv-Teil wirft, ISR behaelt den letzten Stand",
          hinweis: "einmalig je Instanz gemeldet",
        },
      });
    }
    if (fehlt) return [];
    throw err;
  }
}

export function getExplorerArchiv(): Promise<Vorlage[]> {
  return archivTeil<Vorlage>(URLS.explorerArchiv,
                             "explorer-split-data/explorer-archiv");
}

export function getSitzungenArchiv(): Promise<Sitzung[]> {
  return archivTeil<Sitzung>(URLS.sitzungenArchiv,
                             "explorer-split-data/sitzungen-archiv");
}

export type { GeteilterStand };
