// Liest den Storyalarm aus dem PRIVATEN Bucket (Prefix `storyalarm/`,
// docs/storyalarm.md § Objekte): Index je Slug, Fund-Detail, Querverweise.
// Privat, weil ein Fund ein KI-formuliertes Urteil über benannte Personen ist;
// deshalb das SDK mit FEEDBACK_GCP_SA_KEY statt eines öffentlichen fetch.
//
// Muster lib/entities-data.ts: modul-lokaler TTL-Cache (lib/modul-cache) für
// Index und Verweise; 404 oder fehlende Env heißt „leer“ (das Feature degradiert
// still), ein echter Ladefehler wird gemeldet und als `fehler` ausgewiesen,
// damit die Liste „Ladefehler“ von „noch nichts da“ unterscheiden kann.
//
// STORYALARM_LOCAL_DIR liest dasselbe Layout aus einem lokalen Ordner
// (Entwicklung, Abnahme): `<dir>/storyalarm/index/<slug>.json` oder, ohne den
// Ordner `storyalarm`, `<dir>/index/<slug>.json`.
//
// NUR aus Server-Code importieren (Node-only: SDK, fs).

import katalog from "./storyalarm-katalog.json";
import { getPrivateBucket } from "./gcs-private-bucket";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { isValidFundId } from "./storyalarm-id";
import { lokaleWurzel } from "./storyalarm-lokal";
import { verweisFunde, type Fund, type HinweisFund, type IndexEintrag } from "./storyalarm";

export { isValidFundId };

export const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

/** Die Slugs mit Storyalarm, aus der Abdeckung des Katalogs. */
export const STORYALARM_SLUGS: string[] = [
  ...new Set(Object.values(katalog.abdeckung as Record<string, string[]>).flat()),
];

export type StoryalarmIndex = {
  funde: IndexEintrag[];
  /** Jüngster `stand` der gelesenen Indexe (ISO), oder null. */
  stand: string | null;
  /** Mindestens ein Index ließ sich nicht laden (nicht: fehlte). */
  fehler: boolean;
};

export type Verweise = {
  vorlagen: Record<string, string[]>;
  personen: Record<string, string[]>;
  gremien: Record<string, string[]>;
  sitzungen: Record<string, string[]>;
};

const LEERE_VERWEISE: Verweise = { vorlagen: {}, personen: {}, gremien: {}, sitzungen: {} };

class NichtKonfiguriert extends Error {}

/**
 * Liest `storyalarm/<rel>` als JSON. Fehlt das Objekt: null. Fehlt die
 * Konfiguration: NichtKonfiguriert (der Aufrufer liefert dann „leer“, ohne
 * Fehlermail: lokal ohne Bucket ist das der Normalfall). Alles andere wirft.
 */
async function leseJson(rel: string): Promise<unknown | null> {
  const lokal = process.env.STORYALARM_LOCAL_DIR;
  if (lokal) {
    const fs = await import("node:fs/promises");
    const path = await import("node:path");
    try {
      return JSON.parse(await fs.readFile(path.join(await lokaleWurzel(lokal), rel), "utf8"));
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code === "ENOENT") return null;
      throw err;
    }
  }
  if (!process.env.FEEDBACK_GCS_BUCKET) throw new NichtKonfiguriert("FEEDBACK_GCS_BUCKET fehlt");
  try {
    const [buf] = await getPrivateBucket().file(`storyalarm/${rel}`).download();
    return JSON.parse(buf.toString("utf8"));
  } catch (err) {
    if ((err as { code?: unknown })?.code === 404) return null;
    throw err;
  }
}

function alsListe(roh: unknown): IndexEintrag[] {
  const funde = (roh as { funde?: unknown } | null)?.funde;
  if (!Array.isArray(funde)) return [];
  return funde.filter(
    (f): f is IndexEintrag =>
      Boolean(f) &&
      typeof f === "object" &&
      isValidFundId((f as IndexEintrag).id) &&
      typeof (f as IndexEintrag).titel === "string" &&
      Array.isArray((f as IndexEintrag).signale),
  );
}

async function ladeIndex(): Promise<StoryalarmIndex> {
  const funde: IndexEintrag[] = [];
  let stand: string | null = null;
  let fehler = false;
  for (const slug of STORYALARM_SLUGS) {
    try {
      const roh = await leseJson(`index/${slug}.json`);
      funde.push(...alsListe(roh));
      const s = (roh as { stand?: unknown } | null)?.stand;
      if (typeof s === "string" && (!stand || s > stand)) stand = s;
    } catch (err) {
      if (err instanceof NichtKonfiguriert) continue;
      fehler = true;
      await reportServerError(err, {
        source: "server-manual",
        custom_context: { loader: "storyalarm-data", datei: `index/${slug}.json` },
      });
    }
  }
  return { funde, stand, fehler };
}

const indexCache = modulCache(ladeIndex, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  // Ein leerer oder fehlerhafter Stand ersetzt nie einen gefüllten.
  leer: (d) => d.fehler || d.funde.length === 0,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "storyalarm-data", datei: "index", hintergrund: true },
    }),
});

export function getStoryalarmIndex(): Promise<StoryalarmIndex> {
  return indexCache.get();
}

async function ladeVerweise(): Promise<Verweise> {
  try {
    const roh = (await leseJson("verweise.json")) as Partial<Verweise> | null;
    if (!roh || typeof roh !== "object") return LEERE_VERWEISE;
    const teil = (x: unknown) => (x && typeof x === "object" ? (x as Record<string, string[]>) : {});
    return {
      vorlagen: teil(roh.vorlagen),
      personen: teil(roh.personen),
      gremien: teil(roh.gremien),
      sitzungen: teil(roh.sitzungen),
    };
  } catch (err) {
    if (err instanceof NichtKonfiguriert) return LEERE_VERWEISE;
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "storyalarm-data", datei: "verweise.json" },
    });
    return LEERE_VERWEISE;
  }
}

const verweiseCache = modulCache(ladeVerweise, {
  ttlMs: REVALIDATE * 1000,
  hintergrund: nachDerAntwort,
  leer: (d) => d === LEERE_VERWEISE,
  fehler: (err) =>
    reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "storyalarm-data", datei: "verweise.json", hintergrund: true },
    }),
});

/** Querverweise Vorlage/Person/Gremium/Sitzung → Fund-Ids (für Hinweise auf anderen Seiten). */
export function getStoryalarmVerweise(): Promise<Verweise> {
  return verweiseCache.get();
}

/**
 * Die Funde, auf die eine Detailseite verweist (Join lib/storyalarm.verweisFunde),
 * schlank genug für die Props einer ISR-Seite. Ein Fehler hier kostet nur den
 * Hinweis, nie die Seite: gemeldet, dann leer.
 */
export async function getStoryalarmHinweise(
  art: keyof Verweise,
  kennungen: readonly string[],
): Promise<HinweisFund[]> {
  try {
    const [{ funde }, verweise] = await Promise.all([getStoryalarmIndex(), getStoryalarmVerweise()]);
    return verweisFunde(funde, verweise[art], kennungen);
  } catch (err) {
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "storyalarm-data", hinweis: art },
    });
    return [];
  }
}

/**
 * Ein Fund. Der Slug steht im Index; fehlt der Fund dort (neu, Index noch
 * nicht geheilt), werden die Slugs der Abdeckung durchprobiert.
 *
 * `strikt`: ein Ladefehler (alles außer 404) wird nach dem Melden geworfen
 * statt als null geliefert. Für die ISR-Fundseite: aus null würde notFound(),
 * und das bliebe 300 s für alle im Cache (lib/detailseiten-ladefehler.test.ts).
 */
export async function getFund(id: string, { strikt = false }: { strikt?: boolean } = {}): Promise<Fund | null> {
  if (!isValidFundId(id)) return null; // Pfad-Trick-Schutz für den Objekt-Key
  const { funde } = await getStoryalarmIndex();
  const slug = funde.find((f) => f.id === id)?.slug;
  const slugs = slug && STORYALARM_SLUGS.includes(slug) ? [slug] : STORYALARM_SLUGS;
  try {
    for (const s of slugs) {
      const roh = await leseJson(`funde/${s}/${id}.json`);
      if (roh && typeof roh === "object" && (roh as Fund).id === id) return roh as Fund;
    }
    return null;
  } catch (err) {
    if (err instanceof NichtKonfiguriert) return null;
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "storyalarm-data", fund: id },
    });
    if (strikt) throw err;
    return null;
  }
}
