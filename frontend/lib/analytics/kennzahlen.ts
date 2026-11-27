// Die exakten Berechnungsvorschriften der Statistik-Seite (SPEC §12.1).
//
// **Warum das ein eigenes Modul ist und nicht in der Seite steht.** Diese Zahlen
// werden vor der Chefredaktion gezeigt; jede einzelne muss nachvollziehbar und
// prüfbar sein. Alles hier ist eine reine Funktion über bereits normalisierte
// Rollup-Artefakte: kein Netz, kein Datum von der Systemuhr, keine Anzeige. Was
// in der Seite steht, ist nur noch das Rendern.
//
// **Warum hier NIRGENDS ein Pseudonym herauskommt.** Die Kennzahlen-Seite darf
// keine Kennung zeigen (SPEC §4.3, Entscheidung 5). Die Trennung wird nicht der
// Disziplin der Seite überlassen, sondern von den Rückgabetypen erzwungen: wo
// eine Verteilung „je Nutzer" entsteht, liefert die Funktion eine sortierte
// Liste von WERTEN oder eine Anzahl, nie eine Karte mit Kennungen. Wer ein
// Pseudonym auf der Seite braucht, hat einen Denkfehler.
//
// **Woher die Zahlen kommen.** Ausschliesslich aus den Tages-Aggregaten
// (`analytics/rollup/tage/`), den Nutzer-Profilen (`analytics/nutzer/`) und den
// Abo-Bestands-Snapshots (`analytics/rollup/bestand/`) — alle drei bereits
// nach Abzug der Ausschlussliste, das erledigt der Rollup.

import type {
  ArchivBucket,
  BestandSnapshot,
  NutzerProfil,
  ProfilTag,
  TagesAggregat,
} from "./rollup-lesen";
import { ARCHIV_BUCKETS } from "./rollup-lesen";
import { istArbeit } from "./registry";

/**
 * Die Zehn-Minuten-Schwelle des Funnel-Schritts „gearbeitet" (SPEC §12.1).
 *
 * Steht bewusst als EINE benannte Konstante da: die Zahl ist eine Annahme, kein
 * Naturgesetz, und wer sie ändert, ändert die Definition der wichtigsten Zahl
 * dieser Seite. Eine an drei Stellen verstreute `600000` liesse sich nicht
 * ehrlich diskutieren.
 */
export const ARBEIT_MIN_MS = 10 * 60 * 1000;

/** Fenster des Wiederkehr-Rhythmus in Tagen. */
export const RHYTHMUS_FENSTER = 28;

/**
 * Die Rhythmus-Bänder, absteigend (SPEC §12.1).
 *
 * `min` ist die untere Grenze aktiver Tage im 28-Tage-Fenster; das erste
 * passende Band gewinnt. Absteigend sortiert, damit genau diese Regel gilt und
 * nicht zusätzlich eine Obergrenze gepflegt werden muss.
 */
export const RHYTHMUS_BAENDER = [
  { min: 16, label: "praktisch täglich" },
  { min: 8, label: "mehrmals pro Woche" },
  { min: 4, label: "etwa wöchentlich" },
  { min: 2, label: "gelegentlich" },
  { min: 1, label: "einmalig" },
] as const;

/** Feature-Namen, die als Recherche-Ertrag gezählt werden (SPEC §12.1). Als
 *  Konstanten, damit eine Umbenennung im Rollup hier auffällt. */
export const FEATURE_PDF = "pdf_opened";
export const FEATURE_PERSON = "person_opened";
export const FEATURE_SUMMARY = "summary_regenerated";
export const FEATURE_FEEDBACK = "feedback_sent";
/** Abo-Anlagen zählt der Rollup aus den Protokoll-Arten in dieselbe
 *  Feature-Karte (SPEC §12.1, Zeile „Recherche-Output"). */
export const FEATURE_ABO_ANGELEGT = "abo_angelegt";

// ——— Zeit ————————————————————————————————————————————————————————————

const TAG_MS = 24 * 60 * 60 * 1000;

function alsUtc(tag: string): Date {
  return new Date(`${tag}T00:00:00Z`);
}

function alsTag(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/**
 * ISO-Wochenkennung (`2026-W35`) eines Tages, Montag bis Sonntag.
 *
 * Gerechnet wird über den DONNERSTAG der Woche: er liegt nach ISO immer im
 * Jahr, zu dem die Woche zählt. Ohne diesen Umweg fiele der 31.12.2025 in die
 * „KW 1 von 2025" statt in die KW 1 von 2026, und der Jahreswechsel hätte zwei
 * verschiedene erste Wochen.
 */
export function isoWoche(tag: string): string {
  const d = alsUtc(tag);
  const wochentag = d.getUTCDay() || 7; // Montag = 1 .. Sonntag = 7
  d.setUTCDate(d.getUTCDate() + 4 - wochentag);
  const jahr = d.getUTCFullYear();
  const jahresbeginn = new Date(Date.UTC(jahr, 0, 1));
  const woche = Math.ceil(((d.getTime() - jahresbeginn.getTime()) / TAG_MS + 1) / 7);
  return `${jahr}-W${String(woche).padStart(2, "0")}`;
}

/** Montag der Woche, in der dieser Tag liegt. */
function montagVon(tag: string): string {
  const d = alsUtc(tag);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return alsTag(d);
}

export type WochenPunkt = {
  woche: string;
  /** Montag der Woche. */
  von: string;
  /** Sonntag der Woche. */
  bis: string;
  nutzer: number;
};

/**
 * WAU: distinct Pseudonyme je ISO-Woche, aus der Vereinigung der Tages-Listen.
 *
 * Randwochen sind bewusst NICHT gekennzeichnet: liegt der Zeitraum mitten in
 * einer Woche, zählt die Woche nur die Tage, die im Zeitraum liegen. Das ist
 * die Wahrheit der vorliegenden Daten; sie zu einer vollen Woche
 * hochzurechnen wäre eine Erfindung.
 */
export function wau(aggregate: TagesAggregat[]): WochenPunkt[] {
  const nachWoche = new Map<string, Set<string>>();
  for (const agg of aggregate) {
    const woche = isoWoche(agg.tag);
    const menge = nachWoche.get(woche) ?? new Set<string>();
    for (const n of agg.nutzer) menge.add(n);
    nachWoche.set(woche, menge);
  }
  return [...nachWoche.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([woche, menge]) => {
      // Aus der Kennung zurück auf den Montag: der erste Tag im Zeitraum, der
      // in diese Woche fällt, genügt dafür.
      const beispiel = aggregate.find((a) => isoWoche(a.tag) === woche)!.tag;
      const von = montagVon(beispiel);
      const bisDatum = alsUtc(von);
      bisDatum.setUTCDate(bisDatum.getUTCDate() + 6);
      return { woche, von, bis: alsTag(bisDatum), nutzer: menge.size };
    });
}

export type TagesPunkt = { tag: string; nutzer: number };

/** DAU: distinct Pseudonyme je Tag, in der Reihenfolge der Aggregate. */
export function dauReihe(aggregate: TagesAggregat[]): TagesPunkt[] {
  return aggregate.map((agg) => ({ tag: agg.tag, nutzer: agg.nutzer.length }));
}

/** Summe der gedeckelten Zeit je Pseudonym über den Zeitraum. Interner
 *  Baustein: die Karte verlässt das Modul nie. */
function zeitJeNutzer(aggregate: TagesAggregat[]): Map<string, number> {
  const summe = new Map<string, number>();
  for (const agg of aggregate) {
    for (const [nutzer, ms] of Object.entries(agg.zeitMsJeNutzer)) {
      summe.set(nutzer, (summe.get(nutzer) ?? 0) + ms);
    }
  }
  return summe;
}

export type AktiveZeit = {
  gesamtMs: number;
  aktiveNutzer: number;
  medianMs: number;
  mittelMs: number;
  /** Aufsteigend sortierte Einzelwerte OHNE Kennung — die anonyme Verteilung. */
  verteilungMs: number[];
};

/**
 * Aktive Arbeitszeit im Zeitraum.
 *
 * Der Median steht neben dem Mittel, weil beide etwas anderes sagen: ein
 * einzelner Vielnutzer zieht das Mittel hoch, der Median beschreibt den
 * typischen Menschen. Vor der Chefredaktion trägt nur die Zahl, die man
 * verteidigen kann, wenn jemand die Verteilung sehen will.
 */
export function aktiveZeit(aggregate: TagesAggregat[]): AktiveZeit {
  const werte = [...zeitJeNutzer(aggregate).values()].sort((a, b) => a - b);
  const gesamtMs = werte.reduce((s, v) => s + v, 0);
  const n = werte.length;
  if (n === 0) {
    return { gesamtMs: 0, aktiveNutzer: 0, medianMs: 0, mittelMs: 0, verteilungMs: [] };
  }
  const mitte = Math.floor(n / 2);
  const medianMs = n % 2 === 1 ? werte[mitte] : (werte[mitte - 1] + werte[mitte]) / 2;
  return { gesamtMs, aktiveNutzer: n, medianMs, mittelMs: gesamtMs / n, verteilungMs: werte };
}

// ——— Funnel ——————————————————————————————————————————————————————————

export type Funnel = {
  besucht: number;
  gearbeitet: number;
  /** Abonnenten, die im Zeitraum auch da waren — die Trichter-Stufe. */
  abonniert: number;
  /** Abonnenten insgesamt im jüngsten Snapshot. Steht daneben, damit der
   *  Unterschied sichtbar bleibt, statt sich in einer Zahl zu verstecken. */
  abonniertGesamt: number;
};

/**
 * Der Dreistufen-Trichter (SPEC §12.1).
 *
 * Zwei Dinge, die man dem Code nicht ansieht:
 *
 * 1. **„Gearbeitet" braucht zwei Quellen.** Die AKTION („mindestens ein Feature
 *    mit `arbeit: true`") steht je Tag im Nutzer-Profil, die ZEIT steht je
 *    Nutzer im Tages-Aggregat. Das Tages-Aggregat kennt die Features nur als
 *    Gesamtzähler, nicht je Nutzer — es allein könnte die Frage gar nicht
 *    beantworten. Fehlen die Profile (Rollup noch nie gelaufen), ist
 *    `gearbeitet` ehrlich 0, statt aus der Zeit allein eine Arbeit zu machen.
 * 2. **Der Trichter ist geschachtelt.** „Abonniert" zählt nur, wer im Zeitraum
 *    auch da war, sonst könnte die dritte Stufe breiter sein als die erste und
 *    das Bild eines Trichters wäre eine Lüge. Wer ein Abo hat und nicht kam,
 *    steckt in `abonniertGesamt`.
 */
/**
 * Zählt dieser Tag als Recherchearbeit?
 *
 * Der Rollup ist label-agnostisch: sein `arbeit`-Flag steht schon bei einem
 * blossen `login` oder einem Klick aus einer Alert-Mail. Ob ein Ereignis
 * wirklich Arbeit ist, weiss nur die Registry — und die lebt hier im Frontend.
 * Ohne diesen Schritt zählte jemand als „gearbeitet", der sich anmeldet und
 * den Tab zehn Minuten offen stehen lässt.
 *
 * Alt-Profile ohne `features` fallen auf das gröbere Flag zurück: sie
 * rückwirkend auf null zu setzen wäre schlimmer als die alte Ungenauigkeit.
 */
function istArbeitstag(wert: ProfilTag): boolean {
  const namen = Object.keys(wert.features ?? {});
  if (!namen.length) return wert.arbeit;
  return namen.some(istArbeit);
}

export function funnel(opts: {
  aggregate: TagesAggregat[];
  profile: NutzerProfil[];
  bestand: BestandSnapshot | null;
  tage: string[];
}): Funnel {
  const besucher = new Set<string>();
  for (const agg of opts.aggregate) for (const n of agg.nutzer) besucher.add(n);

  const zeit = zeitJeNutzer(opts.aggregate);
  const imZeitraum = new Set(opts.tage);

  let gearbeitet = 0;
  for (const profil of opts.profile) {
    if (!besucher.has(profil.pseudonym)) continue;
    const hatAktion = Object.entries(profil.tage).some(
      ([tag, wert]) => imZeitraum.has(tag) && istArbeitstag(wert),
    );
    if (!hatAktion) continue;
    if ((zeit.get(profil.pseudonym) ?? 0) < ARBEIT_MIN_MS) continue;
    gearbeitet += 1;
  }

  const mitAbo = opts.bestand?.nutzerMitAbo ?? [];
  return {
    besucht: besucher.size,
    gearbeitet,
    abonniert: mitAbo.filter((n) => besucher.has(n)).length,
    abonniertGesamt: mitAbo.length,
  };
}

// ——— Zähler ——————————————————————————————————————————————————————————

function summeFeature(aggregate: TagesAggregat[], name: string): number {
  return aggregate.reduce((s, agg) => s + (agg.features[name] ?? 0), 0);
}

export type RechercheOutput = {
  suchen: number;
  pdfGeoeffnet: number;
  personenGeoeffnet: number;
  zusammenfassungenNeu: number;
  feedback: number;
  aboAnlagen: number;
};

/** Was bei der Recherche herausgekommen ist — die Zahlen, die „benutzt" von
 *  „aufgerufen" unterscheiden. */
export function rechercheOutput(aggregate: TagesAggregat[]): RechercheOutput {
  return {
    suchen: aggregate.reduce((s, agg) => s + agg.suchen, 0),
    pdfGeoeffnet: summeFeature(aggregate, FEATURE_PDF),
    personenGeoeffnet: summeFeature(aggregate, FEATURE_PERSON),
    zusammenfassungenNeu: summeFeature(aggregate, FEATURE_SUMMARY),
    feedback: summeFeature(aggregate, FEATURE_FEEDBACK),
    aboAnlagen: summeFeature(aggregate, FEATURE_ABO_ANGELEGT),
  };
}

export type Abdeckung = {
  /** Alphabetisch, damit die Anzeige stabil ist. */
  slugs: string[];
  anzahl: number;
  /** Erfasste Portale; `null`, wenn der Bestand gerade nicht lesbar war. */
  gesamt: number | null;
  anteil: number | null;
};

/** Wie viele der erfassten Portale im Zeitraum überhaupt jemand angesehen
 *  hat. Die Kernzahl gegen „wir erfassen viele, gebraucht wird eins". Gezählt
 *  werden Slugs, also Portale, nicht Kommunen; `gesamt` ist deshalb die
 *  Portalzahl aus dem Bestand (lib/kommunen-zahl-server.portaleZahl). */
export function kommunenAbdeckung(
  aggregate: TagesAggregat[],
  gesamt: number | null,
): Abdeckung {
  const slugs = new Set<string>();
  for (const agg of aggregate) for (const k of agg.topKommunen) slugs.add(k.slug);
  const sortiert = [...slugs].sort();
  return {
    slugs: sortiert,
    anzahl: sortiert.length,
    gesamt,
    anteil: gesamt !== null && gesamt > 0 ? sortiert.length / gesamt : null,
  };
}

export type RhythmusBand = { min: number; label: string; nutzer: number };

/**
 * Verteilung der Wiederkehr über das 28-Tage-Fenster.
 *
 * Ein Tag zählt als aktiv, wenn das Profil für ihn mindestens EIN Ereignis
 * führt. Ein Tageseintrag mit null Ereignissen (den ein Rollup-Lauf beim
 * Nachziehen anlegen kann) ist kein Besuch — sonst zählte die blosse
 * Existenz einer Zeile als Anwesenheit.
 */
export function wiederkehrRhythmus(
  profile: NutzerProfil[],
  tage: string[],
): RhythmusBand[] {
  const fenster = new Set(tage);
  const baender: RhythmusBand[] = RHYTHMUS_BAENDER.map((b) => ({ ...b, nutzer: 0 }));
  for (const profil of profile) {
    let aktiveTage = 0;
    for (const [tag, wert] of Object.entries(profil.tage)) {
      if (fenster.has(tag) && wert.events > 0) aktiveTage += 1;
    }
    const band = baender.find((b) => aktiveTage >= b.min);
    if (band) band.nutzer += 1;
  }
  return baender;
}

export type ArchivTiefe = {
  buckets: Record<ArchivBucket, number>;
  gesamt: number;
  /** Zugriffe auf Dokumente, deren Alter bekannt ist. */
  bekannt: number;
  aelterAls90: number;
  anteilAelterAls90: number;
};

/**
 * Wie tief ins Archiv gegriffen wird — das Argument fürs 12-Jahres-Archiv.
 *
 * Der Anteil rechnet gegen die Zugriffe mit BEKANNTEM Alter, nicht gegen alle:
 * ein Dokument, dessen Datum der Rollup nicht auflösen konnte, ist weder ein
 * Beleg für noch gegen die Archivnutzung. Es im Nenner mitzuzählen würde die
 * Kernzahl systematisch kleinrechnen.
 */
export function archivTiefe(aggregate: TagesAggregat[]): ArchivTiefe {
  const buckets = {} as Record<ArchivBucket, number>;
  for (const b of ARCHIV_BUCKETS) buckets[b] = 0;
  for (const agg of aggregate) {
    for (const b of ARCHIV_BUCKETS) buckets[b] += agg.archivTiefe[b];
  }
  const gesamt = ARCHIV_BUCKETS.reduce((s, b) => s + buckets[b], 0);
  const bekannt = gesamt - buckets.unbekannt;
  const aelterAls90 = buckets.u365t + buckets.mehr_als_1j;
  return {
    buckets,
    gesamt,
    bekannt,
    aelterAls90,
    anteilAelterAls90: bekannt > 0 ? aelterAls90 / bekannt : 0,
  };
}

export type ErstloginPunkt = { tag: string; neu: number; kumuliert: number };

/**
 * „Bisher haben sich N verschiedene Personen je eingeloggt" (SPEC §12.1).
 *
 * Bewusst OHNE Nenner: eine Adoptionsrate bräuchte eine gepflegte Liste der
 * Redaktion, die es absichtlich nirgends gibt (SPEC §17).
 *
 * `tage` schneidet nur die ANZEIGE zu; die Vorgeschichte bleibt in `kumuliert`
 * enthalten. Ohne diese Trennung sähe eine 7-Tage-Ansicht so aus, als hätte
 * die App drei Nutzer.
 */
export function erstloginKurve(
  profile: NutzerProfil[],
  tage?: string[],
): ErstloginPunkt[] {
  const neuJeTag = new Map<string, number>();
  for (const profil of profile) {
    if (!profil.ersterTag) continue;
    neuJeTag.set(profil.ersterTag, (neuJeTag.get(profil.ersterTag) ?? 0) + 1);
  }
  if (!tage) {
    let kumuliert = 0;
    return [...neuJeTag.entries()]
      .sort(([a], [b]) => (a < b ? -1 : 1))
      .map(([tag, neu]) => {
        kumuliert += neu;
        return { tag, neu, kumuliert };
      });
  }
  const erster = tage[0];
  let kumuliert = 0;
  for (const [tag, neu] of neuJeTag) if (tag < erster) kumuliert += neu;
  return tage.map((tag) => {
    const neu = neuJeTag.get(tag) ?? 0;
    kumuliert += neu;
    return { tag, neu, kumuliert };
  });
}

export type MailKlicks = {
  gesamt: number;
  /** Versandte Mails im Zeitraum — der Nenner der Klickrate. */
  versandteMails: number;
  /** Klicks je versandter Mail. UNTERGRENZE: es gibt keine Öffnungsraten
   *  (SPEC §9.1), und ein Empfänger kann mehrfach klicken. */
  rate: number;
  jeTag: { tag: string; klicks: number }[];
  jeMail: { mail: string; klicks: number }[];
  /** Klicks und Mails je Abo-Art. Nur verlässlich, wenn
   *  `jeArtVollstaendig` gilt. */
  jeArt: {
    thema: ArtKlicks;
    person: ArtKlicks;
    /** Klicks aus Tokens ohne Art (Mails von vor der Aufteilung). */
    unbekannt: { klicks: number };
  };
  /**
   * Trägt die Aufteilung für den ganzen Zeitraum?
   *
   * Tage, die der Rollup vor der Aufteilung geschrieben hat, führen Mails und
   * Klicks nur gesamt. Liegt so ein Tag im Zeitraum, ergeben die Teilsummen
   * nicht mehr die Gesamtsumme, und die Art-Raten wären still zu klein. Dann
   * ist das Flag false und die Ansicht schweigt, statt eine falsche Rate zu
   * zeigen. Ohne versandte Mails gibt es nichts aufzuschlüsseln: ebenfalls
   * false.
   */
  jeArtVollstaendig: boolean;
};

export type ArtKlicks = {
  klicks: number;
  mails: number;
  /** Klicks je Mail dieser Art, dieselbe Untergrenze wie `rate`. */
  rate: number;
};

function artKlicks(klicks: number, mails: number): ArtKlicks {
  return { klicks, mails, rate: mails > 0 ? klicks / mails : 0 };
}

export function mailKlicks(aggregate: TagesAggregat[]): MailKlicks {
  const jeMail = new Map<string, number>();
  let gesamt = 0;
  let versandteMails = 0;
  const klicksArt = { thema: 0, person: 0, unbekannt: 0 };
  const mailsArt = { thema: 0, person: 0 };
  const jeTag = aggregate.map((agg) => {
    gesamt += agg.klicksMail.gesamt;
    versandteMails += agg.versand.mails;
    klicksArt.thema += agg.klicksMail.jeArt.thema;
    klicksArt.person += agg.klicksMail.jeArt.person;
    klicksArt.unbekannt += agg.klicksMail.jeArt.unbekannt;
    mailsArt.thema += agg.versand.mails_thema;
    mailsArt.person += agg.versand.mails_person;
    for (const [mail, n] of Object.entries(agg.klicksMail.jeMail)) {
      jeMail.set(mail, (jeMail.get(mail) ?? 0) + n);
    }
    return { tag: agg.tag, klicks: agg.klicksMail.gesamt };
  });
  return {
    gesamt,
    versandteMails,
    rate: versandteMails > 0 ? gesamt / versandteMails : 0,
    jeTag,
    jeMail: [...jeMail.entries()]
      .map(([mail, klicks]) => ({ mail, klicks }))
      .sort((a, b) => b.klicks - a.klicks || (a.mail < b.mail ? -1 : 1)),
    jeArt: {
      thema: artKlicks(klicksArt.thema, mailsArt.thema),
      person: artKlicks(klicksArt.person, mailsArt.person),
      unbekannt: { klicks: klicksArt.unbekannt },
    },
    jeArtVollstaendig:
      versandteMails > 0 &&
      mailsArt.thema + mailsArt.person === versandteMails &&
      klicksArt.thema + klicksArt.person + klicksArt.unbekannt === gesamt,
  };
}

export type AboPunkt = {
  tag: string;
  themenAbos: number;
  personenAbos: number;
  aktiveAbos: number;
  /** Anzahl, NICHT die Liste: auf dieser Seite erscheint kein Pseudonym. */
  nutzerMitAbo: number;
  /** Abonnenten mit mindestens einem Themen- bzw. Personen-Abo, als Anzahl.
   *  Wer beides hat, zählt in beiden; die Summe ist also nicht `nutzerMitAbo`. */
  nutzerMitThemenAbo: number;
  nutzerMitPersonenAbo: number;
  /**
   * Trägt dieser Snapshot die Aufteilung?
   *
   * Jeder Abonnent hat ein Themen- oder ein Personen-Abo, also muss jedes
   * Pseudonym aus `nutzerMitAbo` in mindestens einer der beiden Listen stehen.
   * Snapshots von vor der Aufteilung haben leere Art-Listen; dort wäre „0 mit
   * Themen-Abo" falsch. Ohne Abonnenten gibt es nichts aufzuschlüsseln: false.
   */
  jeArtVollstaendig: boolean;
};

function artListenDeckenAb(s: BestandSnapshot): boolean {
  if (s.nutzerMitAbo.length === 0) return false;
  const erfasst = new Set([...s.nutzerMitThemenAbo, ...s.nutzerMitPersonenAbo]);
  return s.nutzerMitAbo.every((n) => erfasst.has(n));
}

export function aboWachstum(bestand: BestandSnapshot[]): AboPunkt[] {
  return [...bestand]
    .sort((a, b) => (a.tag < b.tag ? -1 : a.tag > b.tag ? 1 : 0))
    .map((s) => ({
      tag: s.tag,
      themenAbos: s.themenAbos,
      personenAbos: s.personenAbos,
      aktiveAbos: s.aktiveAbos,
      nutzerMitAbo: s.nutzerMitAbo.length,
      nutzerMitThemenAbo: s.nutzerMitThemenAbo.length,
      nutzerMitPersonenAbo: s.nutzerMitPersonenAbo.length,
      jeArtVollstaendig: artListenDeckenAb(s),
    }));
}

/** Der jüngste Snapshot im Zeitraum — die Grundlage des Funnel-Schritts
 *  „abonniert" (SPEC §12.1). */
export function juengsterBestand(bestand: BestandSnapshot[]): BestandSnapshot | null {
  let juengster: BestandSnapshot | null = null;
  for (const s of bestand) if (!juengster || s.tag > juengster.tag) juengster = s;
  return juengster;
}
