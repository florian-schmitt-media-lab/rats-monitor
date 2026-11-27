// Der Lesepfad auf die Rollup-Artefakte im privaten Bucket (SPEC §4.5, §4.6,
// §8.4). Geschrieben werden sie nachts von `analytics_rollup.py`; hier werden
// sie nur gelesen.
//
// **Warum die Artefakte OPEN-WORLD gelesen werden.** Das Schema wächst: der
// Rollup bekommt eine neue Kennzahl, ein neues Feature bringt einen neuen
// Zähler mit, ein alter Tag kennt ein Feld noch gar nicht. Ein strenges
// Parsen hiesse, dass ein einziger unbekannter Schlüssel einen ganzen Tag
// unsichtbar macht — und Tage lassen sich nicht nachträglich erzeugen, die
// Journal-Rohdaten liegen zwar noch da, aber die Seite wäre bis zum nächsten
// Deploy leer. Deshalb gilt hier dieselbe Regel wie im Draht-Schema: unbekannte
// Schlüssel werden ignoriert, fehlende Felder bekommen einen Null-Wert, und was
// strukturell Unfug ist (Text, wo eine Zahl stehen muss), fällt einzeln weg
// statt den ganzen Tag zu kosten.
//
// **Warum eine fehlende Datei KEIN Fehler ist.** Für jeden Tag ohne Lauf (heute
// selbst, das Wochenende vor dem ersten Deploy, ein nachgeholter Zeitraum) gibt
// es schlicht kein Objekt. Ein Report je fehlendem Tag wäre bei `?range=90` eine
// Mail-Lawine über einen Normalzustand. Gemeldet wird nur, was da ist und sich
// nicht lesen lässt.
//
// Muster für die injizierbaren `FileLike`/`BucketLike`-Sichten und den
// dynamischen Import des Error-Reporters: `lib/protokoll/store.ts`.

import { getPrivateBucket } from "../gcs-private-bucket";

/** SPEC §4.4. Der Rollup-Job schreibt hierhin, die Seite liest nur. */
export const ROLLUP_TAGE_PREFIX = "analytics/rollup/tage/";
export const ROLLUP_BESTAND_PREFIX = "analytics/rollup/bestand/";
export const NUTZER_PREFIX = "analytics/nutzer/";
/** Fortschritts-Marker des Rollups — nur zur Anzeige „Stand von". */
export const ROLLUP_STAND_KEY = "analytics/rollup/stand.json";

/** Altersklassen der aufgerufenen Dokumente (SPEC §8.2). Die Reihenfolge ist
 *  die Anzeigereihenfolge: von frisch nach alt, „unbekannt" zuletzt. */
export const ARCHIV_BUCKETS = [
  "u7t",
  "u30t",
  "u90t",
  "u365t",
  "mehr_als_1j",
  "unbekannt",
] as const;
export type ArchivBucket = (typeof ARCHIV_BUCKETS)[number];

export type DokumentZaehler = { id: string; n: number };
export type KommuneZaehler = { slug: string; n: number };

/**
 * Alert-Versand eines Tages, gesamt und je Abo-Art.
 *
 * ACHTUNG: `empfaenger` ist NICHT `empfaenger_thema + empfaenger_person` —
 * wer beide Arten abonniert hat, zählt je Art einmal, gesamt aber nur einmal.
 * Für Mails und Dokumente ergeben die Teile die Summe, allerdings erst ab dem
 * Tag, an dem der Rollup die Aufteilung schreibt; ältere Tage haben hier Nullen.
 */
export type VersandZaehler = {
  mails: number;
  empfaenger: number;
  dokumente: number;
  mails_thema: number;
  mails_person: number;
  empfaenger_thema: number;
  empfaenger_person: number;
  dokumente_thema: number;
  dokumente_person: number;
};

/** Tages-Aggregat, SPEC §4.5. */
export type TagesAggregat = {
  v: number;
  tag: string;
  erzeugt: string;
  /** Aktive Pseudonyme des Tages (nach Ausschlussliste). */
  nutzer: string[];
  /** Gedeckelte Segmentsummen je Pseudonym. */
  zeitMsJeNutzer: Record<string, number>;
  /** Seitenaufrufe je ROHEM Pfad-Segment; das Label macht erst die Registry. */
  seiten: Record<string, number>;
  /** Feature-Zähler je ROHEM Event-Namen. */
  features: Record<string, number>;
  suchen: number;
  klicksMail: {
    gesamt: number;
    jeMail: Record<string, number>;
    /** Klicks je Abo-Art. `unbekannt` sind Klicks aus Tokens von vor der
     *  Aufteilung (ohne Feld `a`); die Summe ist `gesamt`. Tage, die der
     *  Rollup vor der Aufteilung geschrieben hat, tragen hier nur Nullen. */
    jeArt: { thema: number; person: number; unbekannt: number };
  };
  topDokumente: DokumentZaehler[];
  topKommunen: KommuneZaehler[];
  archivTiefe: Record<ArchivBucket, number>;
  logins: number;
  versand: VersandZaehler;
  verworfen: {
    duplikate: number;
    ausgeschlossen: number;
    kaputt: number;
    gekappteSegmente: number;
  };
};

/** Nutzer-Profil, SPEC §4.6. */
export type ProfilTag = {
  zeitMs: number;
  events: number;
  suchen: number;
  pdf: number;
  /** Gab es an diesem Tag ÜBERHAUPT eine Aktion?
   *
   *  ACHTUNG, das ist NICHT der Funnel-Schritt „gearbeitet": der Rollup ist
   *  label-agnostisch und kennt die Registry nicht, `arbeit` steht hier also
   *  schon bei einem blossen `login` oder `abo_klick`. Welche Ereignisse als
   *  Recherchearbeit zählen, entscheidet allein der Leser über
   *  `registry.istArbeit` — und dafür braucht er `features`. */
  arbeit: boolean;
  /** Rohe Feature-Namen des Tages mit ihrer Zahl. Die einzige Grundlage, auf
   *  der der Funnel das Registry-Flag `arbeit: true` exakt anwenden kann. */
  features: Record<string, number>;
};

export type NutzerProfil = {
  v: number;
  pseudonym: string;
  ersterTag: string;
  letzterTag: string;
  tage: Record<string, ProfilTag>;
};

/** Abo-Bestands-Snapshot, SPEC §8.4. */
export type BestandSnapshot = {
  tag: string;
  themenAbos: number;
  personenAbos: number;
  aktiveAbos: number;
  /** Pseudonyme mit mindestens einem aktiven Abo — der Join-Schlüssel des
   *  Funnel-Schritts „abonniert". */
  nutzerMitAbo: string[];
  /** Pseudonyme mit mindestens einem Themen- bzw. Personen-Abo. Wer beides
   *  hat, steht in beiden Listen; `nutzerMitAbo` ist die Vereinigung. Ältere
   *  Snapshots von vor der Aufteilung haben hier leere Listen. */
  nutzerMitThemenAbo: string[];
  nutzerMitPersonenAbo: string[];
};

// ——— Bausteine der offenen Welt ———————————————————————————————————————

function istObjekt(wert: unknown): wert is Record<string, unknown> {
  return typeof wert === "object" && wert !== null && !Array.isArray(wert);
}

/** Eine nicht-negative endliche Zahl, sonst 0. Ein Text („41") wird bewusst
 *  NICHT umgerechnet: käme so etwas an, wäre der Schreiber kaputt, und eine
 *  stille Rettung verstellte den Blick darauf. */
function zahl(wert: unknown): number {
  return typeof wert === "number" && Number.isFinite(wert) && wert >= 0 ? wert : 0;
}

function text(wert: unknown): string {
  return typeof wert === "string" ? wert : "";
}

/** Zähler-Karte: nur Einträge mit brauchbarer Zahl überleben. */
function zaehlerKarte(wert: unknown): Record<string, number> {
  if (!istObjekt(wert)) return {};
  const raus: Record<string, number> = {};
  for (const [schluessel, v] of Object.entries(wert)) {
    if (typeof v === "number" && Number.isFinite(v) && v >= 0) raus[schluessel] = v;
  }
  return raus;
}

/** Liste nicht-leerer Texte, dedupliziert unter Beibehaltung der Reihenfolge. */
function textListe(wert: unknown): string[] {
  if (!Array.isArray(wert)) return [];
  const gesehen = new Set<string>();
  for (const v of wert) {
    if (typeof v !== "string") continue;
    const t = v.trim();
    if (t) gesehen.add(t);
  }
  return [...gesehen];
}

export function normalisiereTagesAggregat(roh: unknown, tag: string): TagesAggregat {
  const o = istObjekt(roh) ? roh : {};
  const klicks = istObjekt(o.klicksMail) ? o.klicksMail : {};
  const klicksJeArt = istObjekt(klicks.jeArt) ? klicks.jeArt : {};
  const versand = istObjekt(o.versand) ? o.versand : {};
  const verworfen = istObjekt(o.verworfen) ? o.verworfen : {};
  const tiefe = istObjekt(o.archivTiefe) ? o.archivTiefe : {};

  const archivTiefe = {} as Record<ArchivBucket, number>;
  for (const b of ARCHIV_BUCKETS) archivTiefe[b] = zahl(tiefe[b]);

  return {
    v: zahl(o.v) || 1,
    tag: text(o.tag) || tag,
    erzeugt: text(o.erzeugt),
    nutzer: textListe(o.nutzer),
    zeitMsJeNutzer: zaehlerKarte(o.zeitMsJeNutzer),
    seiten: zaehlerKarte(o.seiten),
    features: zaehlerKarte(o.features),
    suchen: zahl(o.suchen),
    klicksMail: {
      gesamt: zahl(klicks.gesamt),
      jeMail: zaehlerKarte(klicks.jeMail),
      jeArt: {
        thema: zahl(klicksJeArt.thema),
        person: zahl(klicksJeArt.person),
        unbekannt: zahl(klicksJeArt.unbekannt),
      },
    },
    topDokumente: Array.isArray(o.topDokumente)
      ? o.topDokumente
          .filter(istObjekt)
          .filter((e) => text(e.id))
          .map((e) => ({ id: text(e.id), n: zahl(e.n) }))
      : [],
    topKommunen: Array.isArray(o.topKommunen)
      ? o.topKommunen
          .filter(istObjekt)
          .filter((e) => text(e.slug))
          .map((e) => ({ slug: text(e.slug), n: zahl(e.n) }))
      : [],
    archivTiefe,
    logins: zahl(o.logins),
    versand: {
      mails: zahl(versand.mails),
      empfaenger: zahl(versand.empfaenger),
      dokumente: zahl(versand.dokumente),
      mails_thema: zahl(versand.mails_thema),
      mails_person: zahl(versand.mails_person),
      empfaenger_thema: zahl(versand.empfaenger_thema),
      empfaenger_person: zahl(versand.empfaenger_person),
      dokumente_thema: zahl(versand.dokumente_thema),
      dokumente_person: zahl(versand.dokumente_person),
    },
    verworfen: {
      duplikate: zahl(verworfen.duplikate),
      ausgeschlossen: zahl(verworfen.ausgeschlossen),
      kaputt: zahl(verworfen.kaputt),
      gekappteSegmente: zahl(verworfen.gekappteSegmente),
    },
  };
}

/**
 * Ein Nutzer-Profil, `null` wenn gar kein Objekt ankam.
 *
 * `pseudonymAusSchluessel` ist der Dateiname ohne `.json`: das Pseudonym steht
 * im Objekt UND im Schlüssel, und der Schlüssel ist die verlässlichere Quelle
 * (er entsteht beim Schreiben aus demselben Wert, kann aber nicht durch einen
 * halb geschriebenen Inhalt verlorengehen).
 */
export function normalisiereProfil(
  roh: unknown,
  pseudonymAusSchluessel: string,
): NutzerProfil | null {
  if (!istObjekt(roh)) return null;
  const rohTage = istObjekt(roh.tage) ? roh.tage : {};
  const tage: Record<string, ProfilTag> = {};
  for (const [tag, wert] of Object.entries(rohTage)) {
    const t = istObjekt(wert) ? wert : {};
    tage[tag] = {
      zeitMs: zahl(t.zeitMs),
      events: zahl(t.events),
      suchen: zahl(t.suchen),
      pdf: zahl(t.pdf),
      arbeit: t.arbeit === true,
      // Alt-Profile aus der Zeit vor diesem Feld tragen es nicht; dann bleibt
      // die Karte leer, und der Funnel fällt für diesen Tag auf `arbeit`
      // zurück (s. `kennzahlen.funnel`).
      features: zaehlerKarte(t.features),
    };
  }
  const sortiert = Object.keys(tage).sort();
  return {
    v: zahl(roh.v) || 1,
    pseudonym: text(roh.pseudonym) || pseudonymAusSchluessel,
    // Fehlt die Angabe, wird sie aus den Tagen abgeleitet statt erfunden.
    ersterTag: text(roh.ersterTag) || sortiert[0] || "",
    letzterTag: text(roh.letzterTag) || sortiert[sortiert.length - 1] || "",
    tage,
  };
}

export function normalisiereBestand(roh: unknown, tag: string): BestandSnapshot {
  const o = istObjekt(roh) ? roh : {};
  return {
    tag: text(o.tag) || tag,
    themenAbos: zahl(o.themenAbos),
    personenAbos: zahl(o.personenAbos),
    aktiveAbos: zahl(o.aktiveAbos),
    nutzerMitAbo: textListe(o.nutzerMitAbo),
    nutzerMitThemenAbo: textListe(o.nutzerMitThemenAbo),
    nutzerMitPersonenAbo: textListe(o.nutzerMitPersonenAbo),
  };
}

// ——— Lesepfad ————————————————————————————————————————————————————————

export type RollupFileLike = {
  name: string;
  download(): Promise<[Buffer]>;
};

export type RollupBucketLike = {
  file(key: string): RollupFileLike;
  getFiles(opts: { prefix: string }): Promise<[RollupFileLike[]]>;
};

function hasCode(err: unknown, code: number): boolean {
  return Boolean(err) && (err as { code?: unknown }).code === code;
}

/** Lädt ein JSON-Objekt; `null` bei 404 (still) und bei kaputtem Inhalt
 *  (gemeldet). Kein Wurf: ein einzelner Tag darf nie die Seite kosten. */
async function ladeJson(
  bucket: RollupBucketLike,
  key: string,
  onError: (err: unknown) => void,
): Promise<unknown | null> {
  try {
    const [buf] = await bucket.file(key).download();
    return JSON.parse(buf.toString("utf8")) as unknown;
  } catch (err) {
    if (!hasCode(err, 404)) onError(err);
    return null;
  }
}

/**
 * Tages-Aggregate der angefragten Tage, in der Reihenfolge der Anfrage
 * (also aufsteigend, wie `berlinDayRange` sie liefert — die Tagesreihe im
 * Diagramm hängt daran).
 */
export async function ladeTagesAggregateAusBucket(
  bucket: RollupBucketLike,
  tage: string[],
  onError: (err: unknown) => void,
): Promise<TagesAggregat[]> {
  const geladen = await Promise.all(
    tage.map(async (tag) => {
      const roh = await ladeJson(bucket, `${ROLLUP_TAGE_PREFIX}${tag}.json`, onError);
      return roh === null ? null : normalisiereTagesAggregat(roh, tag);
    }),
  );
  return geladen.filter((a): a is TagesAggregat => a !== null);
}

export async function ladeBestandsSnapshotsAusBucket(
  bucket: RollupBucketLike,
  tage: string[],
  onError: (err: unknown) => void,
): Promise<BestandSnapshot[]> {
  const geladen = await Promise.all(
    tage.map(async (tag) => {
      const roh = await ladeJson(bucket, `${ROLLUP_BESTAND_PREFIX}${tag}.json`, onError);
      return roh === null ? null : normalisiereBestand(roh, tag);
    }),
  );
  return geladen.filter((b): b is BestandSnapshot => b !== null);
}

/**
 * Obergrenze der gelesenen Nutzer-Profile.
 *
 * Kein Sparzwang: die Redaktion hat zwei- bis dreistellig viele Menschen, und
 * ein Profil ist wenige Kilobyte. Der Deckel ist Selbstschutz gegen einen
 * Ordner, der aus einem Fehler heraus voll läuft (ein Rollup, der versehentlich
 * je Batch ein Profil anlegt), damit die Seite dann langsam wird statt gar nicht
 * mehr zu antworten.
 */
export const MAX_PROFILE = 2000;

/**
 * ALLE Nutzer-Profile.
 *
 * Bewusst alle statt nur der aktiven des Zeitraums: die Erstlogin-Kurve
 * („bisher haben sich N verschiedene Personen je eingeloggt", SPEC §12.1) ist
 * eine kumulierte Zahl über die ganze Geschichte und wäre mit einem
 * Zeitraum-Filter systematisch zu klein.
 */
export async function ladeNutzerProfileAusBucket(
  bucket: RollupBucketLike,
  onError: (err: unknown) => void,
  deckel: number = MAX_PROFILE,
): Promise<NutzerProfil[]> {
  let dateien: RollupFileLike[] = [];
  try {
    [dateien] = await bucket.getFiles({ prefix: NUTZER_PREFIX });
  } catch (err) {
    onError(err);
    return [];
  }
  const geladen = await Promise.all(
    dateien.slice(0, deckel).map(async (datei) => {
      const pseudonym = datei.name.slice(NUTZER_PREFIX.length).replace(/\.json$/, "");
      const roh = await ladeJson(bucket, datei.name, onError);
      return roh === null ? null : normalisiereProfil(roh, pseudonym);
    }),
  );
  return geladen.filter((p): p is NutzerProfil => p !== null);
}

// ——— Gegen den echten Bucket ————————————————————————————————————————

function melde(wo: string) {
  return (err: unknown) => {
    // Dynamischer Import wie in lib/protokoll/store.ts: hält den getesteten
    // Kern frei von der @/-Alias-Kette, die Vitest nicht auflöst.
    void import("../error-reporting/server-reporter").then(({ reportServerError }) =>
      reportServerError(err, {
        source: "server-manual",
        custom_context: { where: wo },
      }),
    );
  };
}

export async function ladeTagesAggregate(tage: string[]): Promise<TagesAggregat[]> {
  return ladeTagesAggregateAusBucket(
    getPrivateBucket() as unknown as RollupBucketLike,
    tage,
    melde("rollup-lesen.ladeTagesAggregate"),
  );
}

export async function ladeBestandsSnapshots(tage: string[]): Promise<BestandSnapshot[]> {
  return ladeBestandsSnapshotsAusBucket(
    getPrivateBucket() as unknown as RollupBucketLike,
    tage,
    melde("rollup-lesen.ladeBestandsSnapshots"),
  );
}

export async function ladeNutzerProfile(
  deckel: number = MAX_PROFILE,
): Promise<NutzerProfil[]> {
  return ladeNutzerProfileAusBucket(
    getPrivateBucket() as unknown as RollupBucketLike,
    melde("rollup-lesen.ladeNutzerProfile"),
    deckel,
  );
}
