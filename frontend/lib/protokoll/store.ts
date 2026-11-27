// Nutzungs-Protokoll: was Nutzer eingegeben haben und was dabei herauskam.
//
// Zwei Schreiber, ein Ordner. Der Python-Abo-Dienst legt dort seine
// Themen-Monitoring-Ereignisse ab (`abo_protokoll.py`, Vorschau mit voller
// Trefferliste, Abo angelegt/gelöscht, Rückblick); dieses Modul legt die
// Explorer-Suchbegriffe daneben und liest zum Anzeigen auf /statistik alles
// gemeinsam wieder heraus.
//
// Vier Dinge, die man dem Code sonst nicht ansieht:
//
// 1. **Warum der Prefix `abos/protokoll/` heißt, obwohl auch Suchbegriffe darin
//    liegen.** Nicht Nachlässigkeit, sondern IAM: Der Abo-Dienst läuft als
//    `ratsmonitor-app` und hat auf dem privaten Bucket eine BEDINGTE
//    Schreib-Bindung, die exakt auf `abos/` endet. Er kann also gar nicht
//    woandershin schreiben. Beide Schreiber in denselben Ordner zu legen ist
//    der Preis dafür, dass die Statistik-Seite mit EINEM Prefix-Listing
//    auskommt statt mit zweien; `art` trennt die Ereignisse sauber.
//
// 2. **Ein Objekt je Ereignis, kein Tages-Aggregat.** Anders als die
//    anonymen Zähler nebenan (`lib/analytics/`) ist das hier ein Journal: nur
//    Anhängen, nie Ändern. Das erspart den Read-Merge-Write samt Precondition
//    und macht gleichzeitige Schreiber unmöglich kollidierbar.
//
// 3. **Der Schlüssel trägt die Zeit VOR der Zufalls-Id.** Damit sortiert das
//    Prefix-Listing von GCS bereits chronologisch, und ein Zeitraum lässt sich
//    lesen, ohne erst alle Inhalte herunterzuladen.
//
// 4. **PII.** Hier stehen Klartext-Eingaben und (soweit bekannt) Adressen. Das
//    Protokoll liegt deshalb im PRIVATEN Bucket und wird ausschließlich über
//    die passwortgeschützte /statistik gezeigt. IPs stehen nirgends drin.

import { getPrivateBucket } from "../gcs-private-bucket";
// Derselbe Riegel wie beim Live-Nachschlag, und derselbe Grund: gefiltert
// werden kann erst nach dem Download, nachgeladen wird deshalb begrenzt.
import { LESE_BUDGET } from "../analytics/journal-store";

export const PROTOKOLL_PREFIX = "abos/protokoll/";

export type ProtokollEintrag = {
  id: string;
  zeit: string;
  art: string;
  [feld: string]: unknown;
};

// Schmale Sichten auf @google-cloud/storage — injizierbar für Tests.
export type ProtokollFileLike = {
  name: string;
  download(): Promise<[Buffer]>;
  save(data: string, options?: unknown): Promise<unknown>;
};

export type ProtokollBucketLike = {
  file(key: string): ProtokollFileLike;
  getFiles(opts: { prefix: string }): Promise<[ProtokollFileLike[]]>;
};

function hasCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/** Sekundengenaue UTC-Zeit im selben Format wie der Python-Schreiber. */
function zeitstempel(jetzt: Date): string {
  return `${jetzt.toISOString().slice(0, 19)}Z`;
}

function zufallsId(): string {
  return typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID().replace(/-/g, "").slice(0, 12)
    : Math.random().toString(16).slice(2, 14);
}

export function protokollEintrag(
  art: string,
  felder: Record<string, unknown>,
  jetzt: Date = new Date()
): ProtokollEintrag {
  return { id: zufallsId(), zeit: zeitstempel(jetzt), art, ...felder };
}

/** `abos/protokoll/<YYYY-MM-DD>/<zeit>-<id>.json` — Spiegel von `abo_protokoll.schluessel`. */
export function protokollSchluessel(eintrag: ProtokollEintrag): string {
  const tag = eintrag.zeit.slice(0, 10);
  const zeit = eintrag.zeit.replace(/[:-]/g, "");
  return `${PROTOKOLL_PREFIX}${tag}/${zeit}-${eintrag.id}.json`;
}

export async function schreibeEintragInBucket(
  bucket: ProtokollBucketLike,
  eintrag: ProtokollEintrag
): Promise<void> {
  await bucket.file(protokollSchluessel(eintrag)).save(JSON.stringify(eintrag), {
    contentType: "application/json; charset=utf-8",
    resumable: false,
    metadata: { cacheControl: "no-store" },
  });
}

/** Schreibt ein Ereignis in den privaten Bucket. */
export async function schreibeEintrag(eintrag: ProtokollEintrag): Promise<void> {
  await schreibeEintragInBucket(
    getPrivateBucket() as unknown as ProtokollBucketLike,
    eintrag
  );
}

/**
 * Reiner Lade-Kern: neueste zuerst. Ein einzelnes kaputtes oder verschwundenes
 * Objekt darf nie den ganzen Zeitraum kosten — es wird gemeldet und
 * übersprungen (dasselbe Prinzip wie in `lib/analytics/store.ts`).
 */
export async function ladeAusDateien(
  dateien: ProtokollFileLike[],
  onError: (err: unknown) => void
): Promise<ProtokollEintrag[]> {
  const ergebnisse = await Promise.all(
    dateien.map(async (datei) => {
      try {
        const [buf] = await datei.download();
        return JSON.parse(buf.toString("utf8")) as ProtokollEintrag;
      } catch (err) {
        if (!hasCode(err, 404)) onError(err);
        return null;
      }
    })
  );
  return ergebnisse
    .filter((e): e is ProtokollEintrag => e !== null)
    .sort((a, b) => (a.zeit < b.zeit ? 1 : a.zeit > b.zeit ? -1 : 0));
}

/**
 * Obergrenze je Seitenaufruf. Der Deckel ist kein Sparzwang, sondern
 * Selbstschutz: ein Vorschau-Eintrag trägt die volle Trefferliste (5-30 KB),
 * und 90 Tage × Tageskontingent wären im schlimmsten Fall über 13.000 Objekte,
 * die die Seite einzeln herunterlädt. Gedeckelt wird am NEUEN Ende — die
 * jüngsten Ereignisse sind die, die man sehen will.
 */
export const MAX_EINTRAEGE = 400;

/**
 * Lädt die Ereignisse der angegebenen Tage (Schlüssel `YYYY-MM-DD`), neueste
 * zuerst. Ein Prefix-Listing je Tag statt eines großen über den ganzen Ordner:
 * so wächst die Antwort mit dem gewählten Zeitraum und nicht mit dem Alter des
 * Dienstes.
 */
export async function ladeProtokollAusBucket(
  bucket: ProtokollBucketLike,
  tage: string[],
  onError: (err: unknown) => void,
  deckel: number = MAX_EINTRAEGE,
  ausgeschlossenePseudonyme?: ReadonlySet<string>
): Promise<ProtokollEintrag[]> {
  const listen = await Promise.all(
    tage.map(async (tag) => {
      try {
        const [dateien] = await bucket.getFiles({
          prefix: `${PROTOKOLL_PREFIX}${tag}/`,
        });
        return dateien;
      } catch (err) {
        onError(err);
        return [] as ProtokollFileLike[];
      }
    })
  );
  // Erst über den Schlüssel (= chronologisch) sortieren und DANN deckeln:
  // sonst lädt die Seite bei einem vollen Zeitraum tausende Objekte herunter,
  // nur um die meisten wegzuwerfen.
  const sortiert = listen
    .flat()
    .sort((a, b) => (a.name < b.name ? 1 : a.name > b.name ? -1 : 0));

  // Ob ein Eintrag Eigen-Traffic ist, steht in seinem INHALT — filtern lässt
  // er sich also erst nach dem Download. Zählte er trotzdem gegen den Deckel,
  // verdrängte ein Tag eigener Testerei die Redaktion aus ihrem eigenen
  // Protokoll. Also wird in Runden nachgeladen, begrenzt durch `LESE_BUDGET`.
  const behalten: ProtokollEintrag[] = [];
  let gelesen = 0;
  let naechste = 0;
  const budget = deckel * LESE_BUDGET;

  while (naechste < sortiert.length && behalten.length < deckel && gelesen < budget) {
    const fehlt = Math.min(deckel - behalten.length, budget - gelesen);
    const runde = sortiert.slice(naechste, naechste + fehlt);
    naechste += runde.length;
    gelesen += runde.length;
    for (const eintrag of await ladeAusDateien(runde, onError)) {
      if (istAusgeschlossen(eintrag, ausgeschlossenePseudonyme)) continue;
      behalten.push(eintrag);
    }
  }
  // Zum Schluss über ALLE Runden nach `zeit` sortieren, nicht nur innerhalb
  // einer: die Runden werden nach Objekt-NAME geschnitten, und wo Name und
  // Zeitstempel auseinanderlaufen, stünde an der Rundengrenze sonst ein
  // älterer Eintrag über einem jüngeren.
  return behalten.sort((a, b) => (a.zeit < b.zeit ? 1 : a.zeit > b.zeit ? -1 : 0));
}

/** Trägt der Eintrag ein ausgeschlossenes Pseudonym? Verglichen wird in der
 *  Normalform des Nutzer-Filters (`ansicht.filtereNachPseudonym`); ein Wert,
 *  der kein Pseudonym ist, kann in der Menge ohnehin nicht vorkommen. */
function istAusgeschlossen(
  eintrag: ProtokollEintrag,
  pseudonyme?: ReadonlySet<string>
): boolean {
  if (!pseudonyme || pseudonyme.size === 0) return false;
  const roh = eintrag.pseudonym;
  if (typeof roh !== "string") return false;
  return pseudonyme.has(roh.trim().toLowerCase());
}

/** Wie oben, gegen den privaten Bucket; meldet Lesefehler per Error-Reporting. */
export async function ladeProtokoll(
  tage: string[],
  ausgeschlossenePseudonyme?: ReadonlySet<string>
): Promise<ProtokollEintrag[]> {
  return ladeProtokollAusBucket(
    getPrivateBucket() as unknown as ProtokollBucketLike,
    tage,
    (err) => {
      // Dynamischer Import wie in lib/analytics/store.ts: hält den getesteten
      // Kern frei von der @/-Alias-Kette, die Vitest nicht auflöst.
      void import("../error-reporting/server-reporter").then(({ reportServerError }) =>
        reportServerError(err, {
          source: "server-manual",
          custom_context: { where: "protokoll.ladeProtokoll" },
        })
      );
    },
    MAX_EINTRAEGE,
    ausgeschlossenePseudonyme
  );
}
