// Der Schreib- und Lesepfad des Roh-Event-Journals (SPEC §4.4) — TS-Seite.
//
// **Was den Vorgänger ersetzt hat.** Bis v2 lag hier `store.ts`: ein
// CAS-Merge, der bei JEDEM Beacon das Tages-Aggregat las, mergte und mit
// `ifGenerationMatch` zurückschrieb (bis zu fünf Anläufe bei Konflikt). Das
// funktionierte, war aber ein Lese-Ändere-Schreibe auf dem heißen Pfad — und es
// beantwortete nur die Fragen, für die es gebaut war. Jetzt wandert ein Objekt
// je Batch in den Bucket, ohne Vorlesen und ohne Precondition; die Auswertung
// macht nachts der Rollup (`analytics_rollup.py`) aus den Rohdaten. Ist eine
// Auswertung falsch, wird sie korrigiert und neu gefahren.
//
// **Idempotenz statt Sperre.** Die Batch-Id steht im Objektnamen. Ein doppelt
// geliefertes Beacon (sendBeacon plus keepalive-Fallback, ein Retry)
// überschreibt sein eigenes Objekt. Fällt das Duplikat über eine Sekunden- oder
// Tagesgrenze, entstehen zwei Objekte — deshalb dedupt der Rollup ZUSÄTZLICH
// über das Feld `batch`. Gürtel und Hosenträger, beide billig.
//
// Der Zwilling auf der Python-Seite ist `analytics_journal.py`; Prefix und
// Schlüsselform müssen übereinstimmen, ein Test hält beide Seiten fest.

import { getPrivateBucket } from "../gcs-private-bucket";
import { dayKeyBerlin } from "./day-key";
import type { JournalObjekt, NutzungsEvent } from "./types";

/** Der App-SA (Python) hat auf dem privaten Bucket eine bedingte
 *  Schreib-Bindung auf genau diesen Prefix. Wer ihn verschiebt, nimmt Rollup,
 *  Suchdienst und Abo-Lauf still das Schreibrecht. */
export const JOURNAL_PREFIX = "analytics/journal/";

// Schmale Sichten auf @google-cloud/storage — injizierbar für Tests.
export type JournalFileLike = {
  name: string;
  download(): Promise<[Buffer]>;
  save(data: string, options?: unknown): Promise<unknown>;
};

export type JournalBucketLike = {
  file(key: string): JournalFileLike;
  getFiles(opts: { prefix: string }): Promise<[JournalFileLike[]]>;
};

function hasCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/** Sekundengenaue UTC-Zeit in der `Z`-Form — dasselbe Format wie im Protokoll
 *  und in `analytics_journal.py`. Zwei Schreibweisen im selben Ordner
 *  sortierten nicht mehr gegeneinander. */
function zeitstempel(jetzt: Date): string {
  return `${jetzt.toISOString().slice(0, 19)}Z`;
}

/** `HHMMSS` in Europe/Berlin — passend zum Berliner Tagesordner darüber.
 *  Mit UTC-Uhrzeit sortierte ein Objekt von 01:30 Berliner Zeit vor eines von
 *  23:30 des Vortags, obwohl es später ankam. */
function uhrzeitBerlin(jetzt: Date): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  })
    .format(jetzt)
    .replace(/\D/g, "");
}

/** `analytics/journal/<tag>/<HHMMSS>-<batch>.json`. */
export function journalSchluessel(batch: string, empfangen: Date): string {
  return `${JOURNAL_PREFIX}${dayKeyBerlin(empfangen)}/${uhrzeitBerlin(empfangen)}-${batch}.json`;
}

/** Baut das Journal-Objekt. Die Server-Empfangszeit ist die Wahrheit; eine
 *  Client-Zeit steht nur als Detail an den einzelnen Events, denn Client-Uhren
 *  gehen falsch und dürften sonst eine Tagesauswertung verschieben. */
export function journalObjekt(opts: {
  quelle: string;
  nutzer: string | null;
  batch: string;
  empfangen: Date;
  events: NutzungsEvent[];
}): JournalObjekt {
  return {
    v: 1,
    batch: opts.batch,
    empfangen: zeitstempel(opts.empfangen),
    quelle: opts.quelle,
    nutzer: opts.nutzer || null,
    events: opts.events,
  };
}

export async function schreibeBatchInBucket(
  bucket: JournalBucketLike,
  objekt: JournalObjekt,
): Promise<void> {
  const empfangen = new Date(objekt.empfangen);
  await bucket.file(journalSchluessel(objekt.batch, empfangen)).save(
    JSON.stringify(objekt),
    {
      contentType: "application/json; charset=utf-8",
      resumable: false,
      metadata: { cacheControl: "no-store" },
    },
  );
}

/** Schreibt einen Batch in den privaten Bucket. */
export async function schreibeBatch(objekt: JournalObjekt): Promise<void> {
  await schreibeBatchInBucket(
    getPrivateBucket() as unknown as JournalBucketLike,
    objekt,
  );
}

/**
 * Ein einzelnes serverseitiges Ereignis ins Journal legen — fire and forget.
 *
 * Für Stellen, die kein Beacon haben (die Anmeldung, der Klick aus einer
 * Alert-Mail). Wirft NIE: die Anmeldung eines Redakteurs darf nicht daran
 * scheitern, dass GCS gerade schlecht gelaunt ist.
 */
export async function schreibeJournalEvent(opts: {
  quelle: string;
  nutzer: string | null;
  events: NutzungsEvent[];
  jetzt?: Date;
  bucket?: JournalBucketLike;
}): Promise<boolean> {
  try {
    const jetzt = opts.jetzt ?? new Date();
    const batch =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `${jetzt.getTime().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
    const objekt = journalObjekt({
      quelle: opts.quelle,
      nutzer: opts.nutzer,
      batch,
      empfangen: jetzt,
      events: opts.events,
    });
    if (opts.bucket) await schreibeBatchInBucket(opts.bucket, objekt);
    else await schreibeBatch(objekt);
    return true;
  } catch {
    // Bewusst still. Ein Report je Fehlversuch wäre bei einem GCS-Ausfall eine
    // Mail-Lawine; den Totalausfall fängt der Deadman des Rollups.
    return false;
  }
}

export type JournalTag = {
  objekte: JournalObjekt[];
  /** Wie viele Objekte der Tag insgesamt hat (vor dem Deckel). */
  gefunden: number;
  /** false, wenn der Deckel gegriffen hat — die Anzeige sagt das dann dazu. */
  vollstaendig: boolean;
  /** Wie viele gelesene Objekte als Eigen-Traffic verworfen wurden (SPEC §5.5). */
  ausgeschlossen: number;
};

/**
 * Wie viel mehr als den Deckel der Nachschlag höchstens LESEN darf, um ihn mit
 * zählbaren Objekten zu füllen.
 *
 * **Warum es diesen Faktor gibt.** Ob ein Objekt Eigen-Traffic ist, steht in
 * seinem Inhalt und nicht in seinem Namen — herausfiltern lässt es sich also
 * erst NACH dem Download. Zählte es trotzdem gegen den Deckel, verdrängte ein
 * Tag mit viel eigener Entwicklungsarbeit echte Objekte aus der Vorschau.
 * Deshalb wird nachgeladen. Unbegrenzt darf das nicht sein, sonst hebelte ein
 * Tag voller Eigen-Traffic genau den Schutz aus, für den der Deckel da ist:
 * bei Faktor 2 liest der Nachschlag höchstens doppelt so viele Objekte, wie er
 * anzeigen würde, und das auch nur, wenn die Hälfte davon wegfällt.
 */
export const LESE_BUDGET = 2;

/**
 * Liest die Roh-Objekte EINES Tages, gedeckelt.
 *
 * Nur für den Live-Nachschlag des heutigen Tages auf `/statistik` (SPEC §12.2).
 * Alles Ältere kommt aus dem Rollup — eine vollständige TS-Zweitimplementierung
 * der Aggregation wäre ein Zwillings-Risiko ohne Not.
 */
export async function ladeJournalTagAusBucket(
  bucket: JournalBucketLike,
  tag: string,
  onError: (err: unknown) => void,
  deckel: number,
  ausgeschlosseneNutzer?: ReadonlySet<string>,
): Promise<JournalTag> {
  let dateien: JournalFileLike[] = [];
  try {
    [dateien] = await bucket.getFiles({ prefix: `${JOURNAL_PREFIX}${tag}/` });
  } catch (err) {
    onError(err);
    return { objekte: [], gefunden: 0, vollstaendig: true, ausgeschlossen: 0 };
  }
  const gefunden = dateien.length;
  // Neueste zuerst: bei einem sehr aktiven Tag will man die letzten Stunden
  // sehen, nicht die ersten.
  const sortiert = [...dateien].sort((a, b) =>
    a.name < b.name ? 1 : a.name > b.name ? -1 : 0,
  );

  const objekte: JournalObjekt[] = [];
  let ausgeschlossen = 0;
  let gelesen = 0;
  let naechste = 0;
  const budget = deckel * LESE_BUDGET;

  // Runden statt eines einzigen Schnitts: gefiltert werden kann erst nach dem
  // Download, also wird nachgeladen, solange der Deckel noch Platz hat und das
  // Lesebudget reicht. Ohne Eigen-Traffic bleibt es bei genau einer Runde —
  // der bisherige Fall kostet keinen zusätzlichen Roundtrip.
  while (naechste < sortiert.length && objekte.length < deckel && gelesen < budget) {
    const fehlt = Math.min(deckel - objekte.length, budget - gelesen);
    const runde = sortiert.slice(naechste, naechste + fehlt);
    naechste += runde.length;
    gelesen += runde.length;

    const geladen = await Promise.all(
      runde.map(async (datei) => {
        try {
          const [buf] = await datei.download();
          return JSON.parse(buf.toString("utf8")) as JournalObjekt;
        } catch (err) {
          if (!hasCode(err, 404)) onError(err);
          return null;
        }
      }),
    );
    for (const objekt of geladen) {
      if (objekt === null) continue;
      if (
        ausgeschlosseneNutzer &&
        typeof objekt.nutzer === "string" &&
        ausgeschlosseneNutzer.has(objekt.nutzer)
      ) {
        ausgeschlossen += 1;
        continue;
      }
      objekte.push(objekt);
    }
  }

  return {
    objekte,
    gefunden,
    // „Vollständig" heisst: jede Datei des Tages wurde angesehen. Was dabei als
    // Eigen-Traffic wegfiel, ist kein Loch in der Vorschau, sondern ihr Zweck.
    vollstaendig: naechste >= sortiert.length,
    ausgeschlossen,
  };
}

/** Wie oben, gegen den privaten Bucket. */
export async function ladeJournalTag(
  tag: string,
  deckel: number,
  ausgeschlosseneNutzer?: ReadonlySet<string>,
): Promise<JournalTag> {
  return ladeJournalTagAusBucket(
    getPrivateBucket() as unknown as JournalBucketLike,
    tag,
    (err) => {
      // Dynamischer Import wie in lib/protokoll/store.ts: hält den getesteten
      // Kern frei von der @/-Alias-Kette, die Vitest nicht auflöst.
      void import("../error-reporting/server-reporter").then(({ reportServerError }) =>
        reportServerError(err, {
          source: "server-manual",
          custom_context: { where: "journal-store.ladeJournalTag" },
        }),
      );
    },
    deckel,
    ausgeschlosseneNutzer,
  );
}
