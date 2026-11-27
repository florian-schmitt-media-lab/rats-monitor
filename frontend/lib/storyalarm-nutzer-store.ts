// Schreibt und liest den persönlichen Storyalarm-Zustand
// (`storyalarm/nutzer/<schlüssel>.json`, privater Bucket; Schlüssel =
// hex(HMAC-SHA256(ANALYTICS_PSEUDONYM_SECRET, "storyalarm-nutzer:" + email klein)),
// Zwilling von `analytics_pseudonym.storyalarm_nutzer_schluessel`). Zwei
// Schreiber teilen sich die Datei: /api/storyalarm/mein (Ansicht) und
// /api/storyalarm/rueckmeldung (Mail). Deshalb Read-Modify-Write mit
// `ifGenerationMatch` und Retry wie lib/summaries-store.ts: der zweite Schreiber
// macht die Änderung des ersten nie spurlos rückgängig.
//
// Mit STORYALARM_LOCAL_DIR (Entwicklung, Abnahme) liegt die Datei im lokalen
// Ordner (`<wurzel>/nutzer/<schlüssel>.json`, Wurzel wie lib/storyalarm-lokal.ts),
// damit Testkonten nichts in den Bucket schreiben.
// NUR aus Server-Code importieren (Node-only).

import { createHmac } from "crypto";
import { normiere } from "./analytics/kennung";
import { getPrivateBucket } from "./gcs-private-bucket";
import { lokaleWurzel } from "./storyalarm-lokal";
import { LEER, parseNutzerZustand, wendeAn, type Aenderung, type NutzerZustand } from "./storyalarm-nutzer";

const MAX_VERSUCHE = 5;

/**
 * Objekt-Key des Nutzerzustands, oder null ohne Secret oder Adresse.
 *
 * Bewusst kein bloßer SHA-256 der Adresse: Redaktionsadressen folgen einem Muster und
 * ließen sich per Wörterbuch zurückrechnen, und der Schlüssel steht im
 * Rückmelde-Token, also in jeder geloggten Mail-URL. Kein Rückfall ohne Secret.
 * Golden-Vektor identisch in `test_analytics_pseudonym.py`.
 */
export function nutzerSchluessel(email: string, secret: string): string | null {
  const adr = normiere(email);
  if (!secret || !adr) return null;
  const schluessel = createHmac("sha256", secret).update(`storyalarm-nutzer:${adr}`).digest("hex");
  return `storyalarm/nutzer/${schluessel}.json`;
}

function secretAusEnv(): string {
  return (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
}

/** Schmale Sicht auf @google-cloud/storage File, injizierbar für Tests. */
export type NutzerFileLike = {
  getMetadata(): Promise<[{ generation?: number | string }]>;
  download(): Promise<[Buffer]>;
  save(
    data: string,
    options: { contentType: string; resumable: boolean; preconditionOpts: { ifGenerationMatch: number } },
  ): Promise<unknown>;
};

function hatCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/** Stand samt Generation; fehlt die Datei, Generation 0 („nur anlegen“). Kaputtes JSON wirft. */
async function lese(file: NutzerFileLike): Promise<{ zustand: NutzerZustand; generation: number }> {
  try {
    const [meta] = await file.getMetadata();
    const [buf] = await file.download();
    return {
      zustand: parseNutzerZustand(JSON.parse(buf.toString("utf8"))),
      generation: Number(meta.generation ?? 0),
    };
  } catch (err) {
    if (hatCode(err, 404)) return { zustand: LEER, generation: 0 };
    throw err;
  }
}

export async function ladeAusDatei(file: NutzerFileLike): Promise<NutzerZustand> {
  return (await lese(file)).zustand;
}

export async function aendereInDatei(
  file: NutzerFileLike,
  aenderung: Aenderung,
  jetzt: string,
): Promise<NutzerZustand> {
  let letzter: unknown = null;
  for (let i = 0; i < MAX_VERSUCHE; i++) {
    const { zustand, generation } = await lese(file);
    const neu = wendeAn(zustand, aenderung, jetzt);
    try {
      await file.save(JSON.stringify(neu), {
        contentType: "application/json; charset=utf-8",
        resumable: false,
        preconditionOpts: { ifGenerationMatch: generation },
      });
      return neu;
    } catch (err) {
      if (!hatCode(err, 412)) throw err;
      letzter = err;
    }
  }
  throw new Error(`storyalarm-nutzer: Schreib-Konflikt nach ${MAX_VERSUCHE} Versuchen`, { cause: letzter });
}

// --- lokaler Ordner (STORYALARM_LOCAL_DIR) ---------------------------------

/** `key` beginnt mit `storyalarm/`; lokal liegt die Datei unter derselben Wurzel wie der Index. */
function lokaleDatei(dir: string, key: string): NutzerFileLike {
  const pfad = async () =>
    (await import("node:path")).join(await lokaleWurzel(dir), key.replace(/^storyalarm\//, ""));
  return {
    async getMetadata() {
      const fs = await import("node:fs/promises");
      try {
        const st = await fs.stat(await pfad());
        return [{ generation: Math.floor(st.mtimeMs * 1000) }];
      } catch (err) {
        if ((err as NodeJS.ErrnoException).code === "ENOENT") throw Object.assign(new Error("nf"), { code: 404 });
        throw err;
      }
    },
    async download() {
      const fs = await import("node:fs/promises");
      return [await fs.readFile(await pfad())];
    },
    async save(data) {
      const fs = await import("node:fs/promises");
      const path = await import("node:path");
      const p = await pfad();
      await fs.mkdir(path.dirname(p), { recursive: true });
      await fs.writeFile(p, data, "utf8");
    },
  };
}

function datei(email: string): NutzerFileLike {
  const key = nutzerSchluessel(email, secretAusEnv());
  if (!key) throw new Error("storyalarm-nutzer: kein Secret oder keine Adresse");
  const lokal = process.env.STORYALARM_LOCAL_DIR;
  if (lokal) return lokaleDatei(lokal, key);
  return getPrivateBucket().file(key) as unknown as NutzerFileLike;
}

/** Datei über den Schlüssel statt die Adresse (Rückmeldung aus der Mail kennt nur den Schlüssel). */
function dateiFuerSchluessel(schluessel: string): NutzerFileLike {
  const key = `storyalarm/nutzer/${schluessel}.json`;
  const lokal = process.env.STORYALARM_LOCAL_DIR;
  if (lokal) return lokaleDatei(lokal, key);
  return getPrivateBucket().file(key) as unknown as NutzerFileLike;
}

export function istNutzerStoreKonfiguriert(): boolean {
  return Boolean((process.env.STORYALARM_LOCAL_DIR || process.env.FEEDBACK_GCS_BUCKET) && secretAusEnv());
}

export function ladeNutzerZustand(email: string): Promise<NutzerZustand> {
  return ladeAusDatei(datei(email));
}

export function aendereNutzerZustand(email: string, a: Aenderung): Promise<NutzerZustand> {
  return aendereInDatei(datei(email), a, new Date().toISOString());
}

export function aendereNutzerZustandFuerSchluessel(schluessel: string, a: Aenderung): Promise<NutzerZustand> {
  if (!/^[0-9a-f]{64}$/.test(schluessel)) throw new Error("storyalarm-nutzer: ungültiger Schlüssel");
  return aendereInDatei(dateiFuerSchluessel(schluessel), a, new Date().toISOString());
}
