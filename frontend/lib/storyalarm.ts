// Storyalarm: die EINE Stelle für Formulierungen und reine Logik der Ausgabewege
// (Liste /storyalarm, Fundseite /storyalarm/[fund], Hinweise auf anderen Seiten).
// Vertrag der Daten: docs/storyalarm.md. Kategorien und Signal-Labels kommen aus
// dem erzeugten Katalog (storyalarm_katalog.py → storyalarm-katalog.json), nie
// aus einer zweiten Liste hier. Was der Fund ist, entscheidet die Pipeline; hier
// steht nur, wie er heißt, wie er sortiert wird und was vom heutigen Datum oder
// vom Menschen abhängt (neu seit dem Besuch, aussortiert).
//
// Rein, ohne I/O: läuft im Browser wie auf dem Server.

import katalog from "./storyalarm-katalog.json";
import { buildPdfHref } from "./pdf-nav";
// Pfade über id-pfad direkt (Regel wie vorlagePfad/sitzungPfad/gremiumPfad),
// ohne die Detail-Module, die weitere Tabellen ins Client-Bundle zögen.
import { idZuPfad } from "./id-pfad";
import { GEBIETE, GEBIETS_LABEL, type GebietKey } from "./regionen";

// ---------------------------------------------------------------------------
// Daten (Vertrag docs/storyalarm.md)
// ---------------------------------------------------------------------------

export type Kategorie = "geld" | "aufsicht" | "vorhaben" | "abstimmungen" | "personen";
export type Staerke = "stark" | "mittel";
export type UrteilWert = "trifft_zu" | "kein_fund" | "bekannt";

/** Ein Eintrag aus `storyalarm/index/<slug>.json`. */
export type IndexEintrag = {
  id: string;
  slug: string;
  gebiet: string;
  kategorie: Kategorie;
  signale: string[];
  staerke: Staerke;
  titel: string;
  kurz: string;
  kennzahl?: string | null;
  ereignis_am?: string | null;
  gefunden_am: string;
  bestand: boolean;
  herkunft?: string;
  belege_n?: number;
  pressefragen_n?: number;
  person_ids?: string[];
  vorlage_ids?: string[];
  gremium_ids?: string[];
  sitzung_ids?: string[];
  /** Wörtlicher Abstimmungssatz bei Personen-Signalen. */
  satz?: string | null;
};

export type Beleg = {
  nr: number;
  zitat: string;
  quelle: string;
  hinweis?: string | null;
  gruppe?: string | null;
  vorlage_id?: string | null;
  docid?: string | null;
  pdf_url?: string | null;
  geprueft?: boolean;
};

export type VerlaufPunkt = {
  datum: string | null;
  wert: number;
  label?: string | null;
  vorlage_id?: string | null;
  status?: "beschlossen" | "kenntnis" | "beantragt" | "zitiert" | string;
  beleg_nr?: number | null;
};

export type Verlauf = {
  art: "kosten" | "zaehlung" | "quote" | string;
  einheit: "EUR" | "anzahl" | "prozent" | string;
  titel?: string | null;
  punkte: VerlaufPunkt[];
  /** `ausgang`: Anfang der Reihe ohne Datum (Titel „von X auf …“); `vergleich`: Grenze, Ziel, Summe. */
  referenz?: { wert: number; label?: string | null; rolle?: "ausgang" | "vergleich" | string | null } | null;
};

export type KontextBlock =
  | { art: "absatz"; text: string }
  | { art: "tabelle"; titel?: string | null; spalten: string[]; zeilen: string[][] };

export type OffenerPunkt = {
  text: string;
  frage_pressestelle?: string | null;
  abwesenheit_geprueft?: unknown;
};

export type Akte = {
  datum?: string | null;
  rolle?: string | null;
  titel: string;
  vorlage_id?: string | null;
  sitzung_id?: string | null;
  pdf_url?: string | null;
};

export type Beteiligter = {
  art: "person" | "fraktion" | "gremium" | "institution" | string;
  name: string;
  person_id?: string | null;
  gremium_id?: string | null;
  rolle_text?: string | null;
  zitat?: string | null;
};

/** Ein Fund, `storyalarm/funde/<slug>/<id>.json`. */
export type Fund = IndexEintrag & {
  v?: number;
  staerke_begruendung?: string | null;
  befund?: string | null;
  anker?: { vorlage_ids?: string[] } | null;
  belege?: Beleg[];
  verlauf?: Verlauf | null;
  kontext?: KontextBlock[];
  offen?: OffenerPunkt[];
  akten?: Akte[];
  beteiligte?: Beteiligter[];
  pruefung?: { belege_gesamt?: number; belege_verworfen?: number; qualitaet?: string } | null;
  aktualisiert?: string | null;
};

// ---------------------------------------------------------------------------
// Formulierungen
// ---------------------------------------------------------------------------

type KatalogSignal = { label: string; kategorie: string; frage: string };
const KAT = katalog.kategorien as Record<Kategorie, string>;
const SIG = katalog.signale as Record<string, KatalogSignal>;

/** Die fünf Kategorien in der Reihenfolge des Katalogs. */
export const KATEGORIEN = Object.keys(KAT) as Kategorie[];

export type KatWahl = Kategorie | "alle";

export function istKategorie(wert: unknown): wert is Kategorie {
  return typeof wert === "string" && wert in KAT;
}

export function kategorieName(kat: KatWahl): string {
  return kat === "alle" ? "Alle Funde" : KAT[kat] ?? kat;
}

/** Kurzform für die Metazeile der Liste (das erste Wort des Kategorienamens). */
export function kategorieKurz(kat: Kategorie): string {
  return (KAT[kat] ?? kat).split(/[ ,]/)[0];
}

export function istSignal(wert: unknown): wert is string {
  return typeof wert === "string" && wert in SIG;
}

export function signalLabel(signal: string): string {
  return SIG[signal]?.label ?? signal.replace(/_/g, " ");
}

export function staerkeWort(s: Staerke): string {
  return s === "stark" ? "stark" : "mittel";
}

/** Zahl der gefüllten Balken (von drei). */
export function staerkeBalken(s: Staerke): number {
  return s === "stark" ? 3 : 2;
}

export const KI_ETIKETT = "KI-ausgearbeitet, Zitate geprüft";
export const KI_ETIKETT_TITEL =
  "Ein Recherche-Agent hat den Fund ausgearbeitet. Jedes Zitat ist wörtlich mit dem PDF abgeglichen.";

export const UNTERTITEL =
  "Auffälligkeiten in den Ratsunterlagen, die eine Geschichte sein könnten. Jeden Fund arbeitet ein Recherche-Agent mit wörtlichen Zitaten aus.";

/** `2026-09-21` → `21.09.2026`; Unlesbares bleibt leer. */
export function datumDe(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${m[3]}.${m[2]}.${m[1]}` : "";
}

export function gefundenAm(iso: string): string {
  return `gefunden am ${datumDe(iso)}`;
}

// ---------------------------------------------------------------------------
// Filter ↔ URL
// ---------------------------------------------------------------------------

export type StaerkeWahl = Staerke | "alle";

export type Filter = {
  kat: KatWahl;
  staerke: StaerkeWahl;
  gemerkt: boolean;
  signal: string | null;
};

export const FILTER_STANDARD: Filter = { kat: "alle", staerke: "alle", gemerkt: false, signal: null };

export function filterAusUrl(search: string): Filter {
  const p = new URLSearchParams(search);
  const kat = p.get("kat");
  const staerke = p.get("staerke");
  const signal = p.get("signal");
  return {
    kat: istKategorie(kat) ? kat : "alle",
    staerke: staerke === "stark" || staerke === "mittel" ? staerke : "alle",
    gemerkt: p.get("gemerkt") === "1",
    signal: istSignal(signal) ? signal : null,
  };
}

/** `?kat=…&staerke=…&gemerkt=1&signal=…`, nur Abweichungen vom Standard; leer ohne Filter. */
export function filterZuQuery(f: Filter): string {
  const p = new URLSearchParams();
  if (f.kat !== "alle") p.set("kat", f.kat);
  if (f.staerke !== "alle") p.set("staerke", f.staerke);
  if (f.gemerkt) p.set("gemerkt", "1");
  if (f.signal) p.set("signal", f.signal);
  const q = p.toString();
  return q ? `?${q}` : "";
}

// ---------------------------------------------------------------------------
// Neu seit dem letzten Besuch
// ---------------------------------------------------------------------------

const TAG_BERLIN = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Europe/Berlin",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const WOCHENTAG = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", weekday: "long" });
const TAG_MONAT = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", day: "2-digit", month: "2-digit" });

/** Kalendertag (Europe/Berlin) eines Zeitpunkts als `YYYY-MM-DD`, oder null. */
function tagBerlin(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : TAG_BERLIN.format(d);
}

/**
 * Ist der Fund neu seit dem letzten Besuch? Nur Funde aus dem Nachtlauf
 * (`bestand: false`), gefunden NACH dem Besuchstag: der Nachtlauf schreibt
 * nur einen Tag, kein Uhrzeit. Ohne früheren Besuch ist nichts neu, sonst
 * stünde beim ersten Öffnen der ganze Bestand als neu da.
 */
export function istNeu(f: Pick<IndexEintrag, "bestand" | "gefunden_am">, zuletztBesucht: string | null): boolean {
  if (f.bestand) return false;
  const tag = tagBerlin(zuletztBesucht);
  if (!tag) return false;
  return f.gefunden_am > tag;
}

/** „3 neue Funde“ + „ seit deinem letzten Besuch am Donnerstag, 08.10.“; null ohne Neues. */
export function neuSeitBesuchSatz(
  anzahl: number,
  zuletztBesucht: string | null,
): { fett: string; rest: string } | null {
  if (anzahl <= 0 || !zuletztBesucht) return null;
  const d = new Date(zuletztBesucht);
  if (Number.isNaN(d.getTime())) return null;
  return {
    fett: anzahl === 1 ? "1 neuer Fund" : `${anzahl} neue Funde`,
    rest: ` seit deinem letzten Besuch am ${WOCHENTAG.format(d)}, ${TAG_MONAT.format(d)}`,
  };
}

// ---------------------------------------------------------------------------
// Liste: filtern, ordnen, zählen
// ---------------------------------------------------------------------------

/** Persönlicher Stand je Fund (Ausschnitt aus `storyalarm/nutzer/<schlüssel>.json`). */
export type PersoenlichJeFund = { gemerkt?: boolean; urteil?: { wert: UrteilWert } | null };
export type Persoenlich = Record<string, PersoenlichJeFund | undefined>;

/** „kein Fund“ und „schon bekannt“ dimmen den Fund, nur für diese Person. */
export function istAussortiert(p: PersoenlichJeFund | undefined): boolean {
  const w = p?.urteil?.wert;
  return w === "kein_fund" || w === "bekannt";
}

function passt(f: IndexEintrag, filter: Filter, p: Persoenlich): boolean {
  if (filter.kat !== "alle" && f.kategorie !== filter.kat) return false;
  if (filter.staerke !== "alle" && f.staerke !== filter.staerke) return false;
  if (filter.gemerkt && !p[f.id]?.gemerkt) return false;
  if (filter.signal && !f.signale.includes(filter.signal)) return false;
  return true;
}

/** Neu gefunden zuerst; bei gleichem Fundtag das jüngere Ereignis, dann der Titel. */
function vergleiche(a: IndexEintrag, b: IndexEintrag): number {
  if (a.gefunden_am !== b.gefunden_am) return a.gefunden_am < b.gefunden_am ? 1 : -1;
  const ea = a.ereignis_am ?? "";
  const eb = b.ereignis_am ?? "";
  if (ea !== eb) return ea < eb ? 1 : -1;
  return a.titel.localeCompare(b.titel, "de");
}

export function listeOrdnen(
  funde: readonly IndexEintrag[],
  filter: Filter,
  p: Persoenlich,
): { liste: IndexEintrag[]; aussortiert: IndexEintrag[] } {
  const treffer = funde.filter((f) => passt(f, filter, p)).sort(vergleiche);
  return {
    liste: treffer.filter((f) => !istAussortiert(p[f.id])),
    aussortiert: treffer.filter((f) => istAussortiert(p[f.id])),
  };
}

export type Zaehler = { anzahl: number; neu: number };

export function kachelZaehler(
  funde: readonly IndexEintrag[],
  zuletztBesucht: string | null,
): Record<KatWahl, Zaehler> {
  const z = { alle: { anzahl: 0, neu: 0 } } as Record<KatWahl, Zaehler>;
  for (const k of KATEGORIEN) z[k] = { anzahl: 0, neu: 0 };
  for (const f of funde) {
    const neu = istNeu(f, zuletztBesucht) ? 1 : 0;
    z.alle.anzahl++;
    z.alle.neu += neu;
    if (z[f.kategorie]) {
      z[f.kategorie].anzahl++;
      z[f.kategorie].neu += neu;
    }
  }
  return z;
}

export function fundeWort(n: number): string {
  return n === 1 ? "1 Fund" : `${n} Funde`;
}

/** Trefferzahl über der Liste; grenzt ein Filter innerhalb der Kategorie ein, mit Gesamtzahl. */
export function trefferZahl(treffer: number, gesamt: number, f: Filter): string {
  const eingegrenzt = f.staerke !== "alle" || f.gemerkt || Boolean(f.signal);
  return eingegrenzt ? `${treffer} von ${gesamt}` : fundeWort(treffer);
}

export const SORTIER_HINWEIS = "Neu gefundene zuerst.";
export const AUSSORTIERT_KOPF = "Von dir aussortiert";

export type Leer =
  | { art: "aus" }
  | { art: "nichts" }
  | { art: "fehler" }
  | { art: "filter"; filter: Filter; ohneGemerkt: number };

export function leerText(l: Leer): { titel: string; text: string } {
  // Die Abdeckung im Katalog ist leer: Es gibt nichts, was die Seite anbieten könnte.
  if (l.art === "aus") return { titel: "Für dieses Gebiet ist der Storyalarm nicht eingerichtet.", text: "" };
  if (l.art === "nichts") {
    return { titel: "Noch keine Funde.", text: "Der Nachtlauf prüft jede Nacht die neuen Unterlagen." };
  }
  if (l.art === "fehler") {
    return {
      titel: "Die Funde ließen sich gerade nicht laden.",
      text: "Lade die Seite in ein paar Minuten neu.",
    };
  }
  const f = l.filter;
  const staerke = f.staerke === "stark" ? "starken " : f.staerke === "mittel" ? "mittleren " : "";
  const was = `${f.gemerkt ? "gemerkten " : ""}${staerke}Funde`;
  const ort = f.signal ? `mit dem Signal „${signalLabel(f.signal)}“` : `in ${kategorieName(f.kat)}`;
  return {
    titel: `Keine ${was} ${ort}.`,
    text: f.gemerkt
      ? `Ohne „Nur gemerkte“ wären es ${l.ohneGemerkt}. Merken kannst du jeden Fund mit dem Lesezeichen am Zeilenende.`
      : "Andere Stärke oder alle Kategorien zeigen mehr.",
  };
}

// ---------------------------------------------------------------------------
// Abdeckung und Leiste „nur in Gebiet X“
// ---------------------------------------------------------------------------

/**
 * Welches Gebiet (GebietKey) welche Slugs im Storyalarm hat, aus dem Katalog
 * (`storyalarm_katalog.ABDECKUNG`). Leer heißt: nirgends eingerichtet. Die
 * Funktionen hier nehmen sie als Parameter, damit Tests eine eigene mitgeben.
 */
export type Abdeckung = Readonly<Record<string, readonly string[]>>;

export const ABDECKUNG: Abdeckung = katalog.abdeckung as Abdeckung;

/** Die Gebiete mit Storyalarm, in der Reihenfolge von `GEBIETE`. */
export function abgedeckteGebiete(abdeckung: Abdeckung = ABDECKUNG): GebietKey[] {
  return GEBIETE.filter((g) => (abdeckung[g]?.length ?? 0) > 0);
}

/** Läuft der Storyalarm in irgendeinem Gebiet? */
export function storyalarmEingerichtet(abdeckung: Abdeckung = ABDECKUNG): boolean {
  return abgedeckteGebiete(abdeckung).length > 0;
}

/** Wo es den Storyalarm gibt, als Ortsangabe: „im Gebiet X“ oder „in den Gebieten X und Y“. */
function abdeckungsOrt(gebiete: readonly GebietKey[]): { im: string; aus: string } {
  const namen = aufzaehlung(gebiete.map((g) => GEBIETS_LABEL[g]));
  return gebiete.length === 1
    ? { im: `im Gebiet ${namen}`, aus: `aus dem Gebiet ${namen}` }
    : { im: `in den Gebieten ${namen}`, aus: `aus den Gebieten ${namen}` };
}

export type AbdeckungsLeiste = {
  titel: string;
  text: string;
  /** Beschriftung des Ein-Klick-Knopfs. */
  knopf: string;
  /** Wofür der Ein-Klick-Wunsch gilt, im Satz („Emsland“). */
  ziel: string;
  /** Der Wunsch als Klartext für die Mail an die Redaktion des Ratsmonitors. */
  wunschText: string;
  /** Überschrift über den Kacheln: Die Liste stammt nicht aus dem eigenen Gebiet. */
  herkunft: string;
  vorgemerkt: (wofuer: string, email: string | null) => string;
};

/**
 * Die Leiste über den Kacheln, wenn das Gebiet der Ansicht keinen Storyalarm
 * hat, andere Gebiete aber schon: Sie nennt diese und nimmt den Wunsch fürs
 * eigene an. `null`, wenn das Gebiet abgedeckt ist oder der Storyalarm
 * nirgends läuft (dann zeigt die Seite ihren Leerzustand).
 */
export function abdeckungsLeiste(region: GebietKey, abdeckung: Abdeckung = ABDECKUNG): AbdeckungsLeiste | null {
  const gebiete = abgedeckteGebiete(abdeckung);
  if (!gebiete.length || gebiete.includes(region)) return null;
  const ort = abdeckungsOrt(gebiete);
  const gebietName = GEBIETS_LABEL[region];
  return {
    titel: `Den Storyalarm gibt es zurzeit nur ${ort.im}.`,
    text: `Sollen wir dir Bescheid geben, wenn es ihn auch für ${gebietName} gibt?`,
    knopf: `Benachrichtige mich für ${gebietName}`,
    ziel: gebietName,
    wunschText: `Storyalarm für ${gebietName}`,
    herkunft: `Funde ${ort.aus}`,
    vorgemerkt: (wofuer, email) =>
      email
        ? `Wir melden uns an ${email}, wenn der Storyalarm für ${wofuer} startet.`
        : `Dein Wunsch für ${wofuer} ist notiert.`,
  };
}

function aufzaehlung(namen: string[]): string {
  return namen.join(", ").replace(/, ([^,]*)$/, " und $1");
}

/**
 * Was die Leiste aus den gespeicherten Wünschen (Nutzerzustand `wuensche`) zeigt.
 * Erledigt („fest“) ist ein Gebiet erst mit Bescheid, oder ohne Adresse, weil es
 * dann keinen Bescheid geben kann; ein Wunsch ohne Bescheid lässt sich nachträglich
 * mit Bescheid stellen. `eigenes`: das Gebiet der Ansicht ist fest, statt des Knopfs
 * steht `satz`. Sonst bleibt der Knopf, und `andere` nennt, was schon vorgemerkt ist.
 * `fest`: Gebiete, die im Formular angehakt feststehen.
 */
export function wunschStand(
  region: GebietKey,
  wuensche: Partial<Record<GebietKey, { bescheid: boolean; am?: string }>> | undefined,
  email: string | null,
  abdeckung: Abdeckung = ABDECKUNG,
): { eigenes: boolean; satz: string | null; andere: string | null; fest: GebietKey[] } {
  const gebiete = (Object.keys(wuensche ?? {}) as GebietKey[]).filter((g) => g in GEBIETS_LABEL);
  const fest = gebiete.filter((g) => wuensche?.[g]?.bescheid || !email);
  if (!gebiete.length) return { eigenes: false, satz: null, andere: null, fest };
  const leiste = abdeckungsLeiste(region, abdeckung);
  if (fest.includes(region) && leiste) {
    const reihe = [region, ...gebiete.filter((g) => g !== region)];
    const bescheid = reihe.some((g) => wuensche?.[g]?.bescheid);
    return {
      eigenes: true,
      satz: leiste.vorgemerkt(aufzaehlung(reihe.map(wunschGebietName)), bescheid ? email : null),
      andere: null,
      fest,
    };
  }
  return {
    eigenes: false,
    satz: null,
    andere: `Schon vorgemerkt: ${aufzaehlung(gebiete.map(wunschGebietName))}.`,
    fest,
  };
}

/** Name eines Gebiets in Leiste und Wunschformular. */
export function wunschGebietName(g: GebietKey): string {
  return GEBIETS_LABEL[g];
}

// ---------------------------------------------------------------------------
// Links
// ---------------------------------------------------------------------------

/**
 * Die Sprungstelle eines Zitats: das erste zusammenhängende Stück ohne die
 * umschließenden Anführungszeichen. „[…]“ und „…“ verbinden im Zitat Sätze,
 * die im PDF nicht nebeneinander stehen; mit ihnen fände der Viewer nichts.
 */
export function sprungStelle(zitat: string): string {
  const erstes = (zitat ?? "").split(/\s*(?:\[…\]|\[\.\.\.\]|…)\s*/)[0] ?? "";
  return erstes.replace(/^[\s„“"‚‘']+|[\s„“"‚‘']+$/g, "").trim();
}

export function pdfHref(b: { pdf_url?: string | null; zitat?: string | null }): string | null {
  if (!b.pdf_url) return null;
  return buildPdfHref(b.pdf_url, "", { stelle: sprungStelle(b.zitat ?? ""), newTab: true });
}

export function vorlageHref(id: string | null | undefined): string | null {
  return id ? idZuPfad("/vorlage", id) : null;
}

export function sitzungHref(id: string | null | undefined): string | null {
  return id ? idZuPfad("/sitzung", id) : null;
}

/** Link eines Beteiligten, nur mit Kennung: lieber kein Link als der falsche. */
export function beteiligtenHref(b: Pick<Beteiligter, "art" | "person_id" | "gremium_id" | "name">): string | null {
  if (b.person_id) return `/person/${encodeURIComponent(b.person_id)}`;
  if (b.gremium_id) return idZuPfad("/gremium", b.gremium_id);
  return null;
}

export function fundHref(id: string): string {
  return `/storyalarm/${encodeURIComponent(id)}`;
}

// ---------------------------------------------------------------------------
// Querverweise auf anderen Seiten (Vorlage, Person, Gremium, Sitzung, Heute)
// ---------------------------------------------------------------------------

/** Was ein Hinweis auf einer anderen Seite von einem Fund braucht, mehr reist nicht. */
export type HinweisFund = Pick<
  IndexEintrag,
  "id" | "titel" | "kategorie" | "staerke" | "herkunft" | "gefunden_am" | "bestand"
>;

function schlank(f: IndexEintrag): HinweisFund {
  return {
    id: f.id,
    titel: f.titel,
    kategorie: f.kategorie,
    staerke: f.staerke,
    herkunft: f.herkunft,
    gefunden_am: f.gefunden_am,
    bestand: f.bestand,
  };
}

/**
 * Die Funde, auf die eine Seite verweist: Join über `storyalarm/verweise.json`
 * (`{kennung: [fund_id]}`) mit dem Index. Mehrere Kennungen derselben Sache
 * (ein zusammengeführtes Profil) zählen jeden Fund einmal. Eine Fund-Id, die
 * der Index nicht kennt, fällt weg: lieber kein Hinweis als einer ohne Titel.
 * Neu gefundene zuerst, wie in der Liste.
 */
export function verweisFunde(
  index: readonly IndexEintrag[],
  verweise: Record<string, string[]> | undefined,
  kennungen: readonly string[],
): HinweisFund[] {
  if (!verweise || index.length === 0) return [];
  const ids = new Set<string>();
  for (const k of kennungen) for (const id of verweise[k] ?? []) ids.add(id);
  if (ids.size === 0) return [];
  return index
    .filter((f) => ids.has(f.id))
    .sort(vergleiche)
    .map(schlank);
}

/**
 * Kopf eines Hinweises: bei einem Fund steht der Titel als Link dahinter
 * („Storyalarm: <Titel>“), bei mehreren die Zahl, und die Titel folgen als Liste.
 */
export function hinweisKopf(anzahl: number): string {
  return anzahl === 1 ? "Storyalarm:" : `Storyalarm: ${fundeWort(anzahl)}`;
}

/** Wie weit der Kasten auf Heute zurückschaut. */
export const HEUTE_TAGE = 14;

export const HEUTE_KASTEN = {
  titel: "Storyalarm",
  zeitraum: `Neu in den letzten ${HEUTE_TAGE} Tagen`,
  alle: "Alle Funde im Storyalarm",
} as const;

/** Hat dieses Gebiet (GebietKey) den Storyalarm? Aus der Abdeckung des Katalogs. */
export function storyalarmImGebiet(gebiet: string, abdeckung: Abdeckung = ABDECKUNG): boolean {
  return (abdeckung[gebiet]?.length ?? 0) > 0;
}

/**
 * Der Kasten auf Heute: neue Funde aus dem Nachtlauf (`bestand: false`) der
 * letzten 14 Tage aus den Slugs, die die Abdeckung dem Gebiet zuordnet. Ein
 * Gebiet ohne Storyalarm bekommt nichts, auch keinen Fund aus einem anderen
 * Gebiet: Heute zeigt nur das eigene. `heuteIso` ist der Kalendertag in Berlin.
 */
export function heuteFunde(
  index: readonly IndexEintrag[],
  gebiet: string,
  heuteIso: string,
  abdeckung: Abdeckung = ABDECKUNG,
): HinweisFund[] {
  const slugs = abdeckung[gebiet];
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(heuteIso);
  if (!slugs?.length || !m) return [];
  // 14 Kalendertage einschließlich heute.
  const ab = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] - (HEUTE_TAGE - 1))).toISOString().slice(0, 10);
  return index
    .filter((f) => !f.bestand && slugs.includes(f.slug) && f.gefunden_am >= ab)
    .sort(vergleiche)
    .map(schlank);
}

export type { GebietKey };

// ---------------------------------------------------------------------------
// Fundseite
// ---------------------------------------------------------------------------

export type AbschnittId = "befund" | "verlauf" | "belege" | "kontext" | "offen" | "presse" | "akten" | "beteiligte";

const ABSCHNITT_LABEL: Record<AbschnittId, string> = {
  befund: "Befund",
  verlauf: "Verlauf",
  belege: "Belege",
  kontext: "Kontext",
  offen: "Offen und zu prüfen",
  presse: "Pressestelle",
  akten: "Akten",
  beteiligte: "Beteiligte",
};

/**
 * Die Fragen an die Pressestelle: die vorformulierten aus „Offen und zu
 * prüfen“; gibt es keine, die allgemeine Frage des Hauptsignals aus dem
 * Katalog (dort als Rückfall gedacht).
 */
export function pressefragen(f: Fund): { fragen: string[]; ausKatalog: boolean } {
  const eigene = (f.offen ?? []).map((o) => (o.frage_pressestelle ?? "").trim()).filter(Boolean);
  if (eigene.length) return { fragen: eigene, ausKatalog: false };
  const frage = f.signale.map((s) => SIG[s]?.frage).find(Boolean);
  return { fragen: frage ? [frage] : [], ausKatalog: Boolean(frage) };
}

/** Abschnitte mit Daten, in fester Reihenfolge; ohne Daten entfällt auch die Sprungmarke. */
export function abschnitte(f: Fund): { id: AbschnittId; label: string }[] {
  const da: Record<AbschnittId, boolean> = {
    befund: Boolean((f.befund ?? "").trim() || (f.staerke_begruendung ?? "").trim()),
    verlauf: (f.verlauf?.punkte?.length ?? 0) >= 2,
    belege: (f.belege?.length ?? 0) > 0,
    kontext: (f.kontext?.length ?? 0) > 0,
    offen: (f.offen ?? []).some((o) => o.text?.trim()),
    presse: pressefragen(f).fragen.length > 0,
    akten: (f.akten?.length ?? 0) > 0,
    beteiligte: (f.beteiligte?.length ?? 0) > 0,
  };
  return (Object.keys(ABSCHNITT_LABEL) as AbschnittId[])
    .filter((id) => da[id])
    .map((id) => ({ id, label: ABSCHNITT_LABEL[id] }));
}

const ROLLE_LABEL: Record<string, string> = {
  vorlage: "Vorlage",
  protokoll: "Protokoll",
  anfrage: "Anfrage",
  antrag: "Antrag",
  anlage: "Anlage",
  bericht: "Bericht",
  sitzung: "Sitzung",
};

export function rolleLabel(rolle: string | null | undefined): string {
  return (rolle && ROLLE_LABEL[rolle]) || "Akte";
}

/** Die jüngste datierte Akte, in Worten; ohne Akten das Ereignisdatum des Funds. */
export function letzteAkteSatz(f: Fund): string {
  const datiert = (f.akten ?? []).filter((a) => datumDe(a.datum));
  const letzte = datiert.sort((a, b) => ((a.datum ?? "") < (b.datum ?? "") ? 1 : -1))[0];
  if (letzte) return `letzte Akte: ${rolleLabel(letzte.rolle)} vom ${datumDe(letzte.datum)}`;
  return f.ereignis_am ? `letzte Akte vom ${datumDe(f.ereignis_am)}` : "";
}

const ZAHL = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 });

/** Ein Wert mit Einheit, Zahl und Einheit mit geschütztem Leerzeichen. */
export function betrag(wert: number, einheit: string): string {
  const z = ZAHL.format(wert);
  if (einheit === "EUR") return `${z} €`;
  if (einheit === "prozent") return `${z} %`;
  return z;
}

/** Kopf der Wertspalte im Verlauf: kurz, nach der Einheit. Der Titel steht in der Überschrift. */
export function verlaufWertSpalte(einheit: string): string {
  if (einheit === "EUR") return "Betrag";
  if (einheit === "anzahl") return "Anzahl";
  if (einheit === "prozent") return "Anteil";
  return "Wert";
}

export type VerlaufZeile = {
  label: string;
  datum: string;
  wert: string;
  schritt: string;
  vorlage_id: string | null;
  status: string | null;
};

/** Der Ausgangswert ohne Datum, sofern kein Punkt ihn schon trägt. */
function ausgang(v: Verlauf, punkte: VerlaufPunkt[]): { wert: number; label?: string | null } | null {
  const r = v.referenz;
  if (!r || r.rolle !== "ausgang" || !punkte.length || r.wert === punkte[0].wert) return null;
  return r;
}

/** Chronologisch; ein Punkt ohne Datum steht hinten, in der Reihenfolge des Funds. */
function chronologisch(punkte: VerlaufPunkt[]): VerlaufPunkt[] {
  return [...punkte].sort((a, b) => ((a.datum ?? "9999") < (b.datum ?? "9999") ? -1 : (a.datum ?? "9999") > (b.datum ?? "9999") ? 1 : 0));
}

export function verlaufZeilen(v: Verlauf): VerlaufZeile[] {
  const punkte = chronologisch(v.punkte);
  const a = ausgang(v, punkte);
  const start: VerlaufZeile[] = a
    ? [{ label: a.label || "Ausgangswert", datum: "", wert: betrag(a.wert, v.einheit), schritt: "Ausgangswert", vorlage_id: null, status: null }]
    : [];
  return start.concat(punkte.map((p, i) => {
    const vorher = i === 0 ? (a ? a.wert : null) : punkte[i - 1].wert;
    const diff = vorher === null ? null : p.wert - vorher;
    return {
      label: p.label || datumDe(p.datum),
      datum: datumDe(p.datum),
      wert: betrag(p.wert, v.einheit),
      schritt:
        diff === null
          ? "Ausgangswert"
          : `${diff >= 0 ? "+" : "−"} ${betrag(Math.abs(diff), v.einheit)}`,
      vorlage_id: p.vorlage_id ?? null,
      status: p.status ?? null,
    };
  }));
}

export type VerlaufGrafik = {
  breite: number;
  hoehe: number;
  /** Stufen (Kosten gelten bis zur nächsten Vorlage) statt Linie. */
  stufen: boolean;
  raster: { y: number; label: string }[];
  jahre: { x: number; label: string }[];
  pfad: string;
  punkte: { cx: number; cy: number; kenntnis: boolean; wertKurz: string; tx: number; ty: number; rechts: boolean }[];
  /** Gestrichelte Referenz; `wertKurz` nur, wenn kein Punkt denselben Wert schon beschriftet. */
  bezug: { pfad: string; y: number; x1: number; wertKurz: string | null; ty: number } | null;
  beschreibung: string;
};

function schoeneSchrittweite(roh: number): number {
  if (roh <= 0) return 1;
  const mag = 10 ** Math.floor(Math.log10(roh));
  for (const m of [1, 2, 2.5, 4, 5, 10]) if (m * mag >= roh) return m * mag;
  return 10 * mag;
}

const KURZ = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Geometrie der Verlaufsgrafik (viewBox 400 × 200); die Ansicht zeichnet nur.
 *  Ohne zwei datierte Punkte gibt es keine Zeitachse, also keine Grafik (die Tabelle bleibt). */
export function verlaufGrafik(v: Verlauf): VerlaufGrafik | null {
  const B = 400;
  const H = 200;
  const L = 44;
  const R = 386;
  const O = 22;
  const U = 174;
  const punkte = chronologisch(v.punkte).filter((p): p is VerlaufPunkt & { datum: string } =>
    /^\d{4}-\d{2}-\d{2}/.test(p.datum ?? ""),
  );
  if (punkte.length < 2) return null;
  const millionen = v.einheit === "EUR" && Math.max(...punkte.map((p) => p.wert)) >= 1_000_000;
  const max = Math.max(...punkte.map((p) => p.wert), v.referenz?.wert ?? 0);
  const schritt = schoeneSchrittweite(max / 3);
  const oben = Math.max(schritt * Math.ceil(max / schritt), schritt);
  const y = (w: number) => U - (w / oben) * (U - O);
  const ersteJahr = Number(punkte[0].datum.slice(0, 4));
  const letzteJahr = Number(punkte[punkte.length - 1].datum.slice(0, 4));
  const t0 = Date.UTC(ersteJahr, 0, 1);
  const t1 = Date.UTC(letzteJahr + 1, 0, 1);
  const x = (iso: string) => L + ((Date.parse(iso) - t0) / (t1 - t0)) * (R - L);
  const r = (n: number) => Math.round(n * 10) / 10;

  const raster: VerlaufGrafik["raster"] = [];
  for (let w = 0; w <= oben + 1e-9; w += schritt) {
    raster.push({
      y: r(y(w)),
      label: millionen ? `${ZAHL.format(w / 1_000_000)} Mio.` : betrag(w, v.einheit),
    });
  }
  const anzahlJahre = letzteJahr - ersteJahr + 1;
  const jahre: VerlaufGrafik["jahre"] = [];
  for (let j = ersteJahr; j <= letzteJahr; j++) {
    if (anzahlJahre > 8 && (j - ersteJahr) % 2) continue;
    jahre.push({ x: r(x(`${j}-07-01`)), label: String(j) });
  }

  const kurz = (w: number) => (millionen ? KURZ.format(Math.round(w / 10_000) / 100) : ZAHL.format(w));
  const pts = punkte.map((p) => ({ px: r(x(p.datum)), py: r(y(p.wert)), p }));
  // Der Ausgangswert liegt vor dem ersten Punkt: seine Linie beginnt an der Achse und steigt
  // (oder fällt) beim ersten Punkt auf dessen Wert. Eine Vergleichsgröße läuft über die ganze Breite.
  const bezugslinie = (wert: number): NonNullable<VerlaufGrafik["bezug"]> => {
    const by = r(y(wert));
    const vorn = ausgang(v, punkte) !== null;
    const x1 = vorn ? L : pts[0].px;
    return {
      pfad: vorn ? `M${x1},${by} H${pts[0].px} V${pts[0].py}` : `M${x1},${by} H${R}`,
      y: by,
      x1,
      wertKurz: punkte.some((p) => p.wert === wert) ? null : kurz(wert),
      ty: vorn ? by - 5 : by + 13,
    };
  };
  const stufen = v.art === "kosten";
  let pfad = `M${pts[0].px},${pts[0].py}`;
  for (const q of pts.slice(1)) pfad += stufen ? ` H${q.px} V${q.py}` : ` L${q.px},${q.py}`;

  return {
    breite: B,
    hoehe: H,
    stufen,
    raster,
    jahre,
    pfad,
    punkte: pts.map(({ px, py, p }) => {
      const rechts = px > (L + R) / 2 + 60;
      return {
        cx: px,
        cy: py,
        kenntnis: p.status === "kenntnis",
        wertKurz: kurz(p.wert),
        tx: rechts ? px - 8 : px + 7,
        ty: py - 8,
        rechts,
      };
    }),
    bezug: v.referenz ? bezugslinie(v.referenz.wert) : null,
    beschreibung: `${v.titel || "Verlauf"}: ${punkte
      .map((p) => `${betrag(p.wert, v.einheit)} am ${datumDe(p.datum)}`)
      .join(", ")}`,
  };
}

/** Text der Rückmeldung nach einem Urteil (Ansicht und Mail-Landung). */
export const URTEIL_LABEL: Record<UrteilWert, string> = {
  trifft_zu: "trifft zu",
  kein_fund: "kein Fund",
  bekannt: "schon bekannt",
};

export function urteilQuittung(wert: UrteilWert | null): string {
  if (!wert) return "Einschätzung entfernt.";
  if (wert === "trifft_zu") return "Danke. „Trifft zu“ hilft, den Storyalarm zu schärfen.";
  return `Vermerkt: ${URTEIL_LABEL[wert]}. In deiner Liste steht der Fund jetzt gedimmt unten. Nur du siehst das.`;
}

const STAND = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  hour: "numeric",
  minute: "2-digit",
});

/** „Nachtlauf 12.10., 4:12 Uhr“ aus dem `stand` des Index; leer ohne Stand. */
export function standSatz(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const teile = Object.fromEntries(STAND.formatToParts(d).map((p) => [p.type, p.value]));
  return `Nachtlauf ${teile.day}.${teile.month}., ${teile.hour}:${teile.minute} Uhr`;
}

/** Die Vorlagennummer aus `<slug>:<source_id>`; `VL_2025_123` als `VL/2025/123`. */
export function vorlageNummer(id: string): string {
  const quelle = id.slice(id.indexOf(":") + 1);
  if (/^\d+$/.test(quelle)) return "Vorlage"; // interne Zahl des RIS, keine Nummer
  return /^[A-Z]+_\d{4}_\d+$/.test(quelle) ? quelle.replace(/_/g, "/") : quelle;
}

/** Nummer eines Belegs: vorn in der Quellenangabe („VL/2025/123, …“), sonst aus der Kennung. */
export function belegNummer(b: { quelle: string; vorlage_id?: string | null }): string {
  const m = /^([A-ZÄÖÜ]{1,6}\/\d{4}\/[\w.-]+?)(?=[,;:\s]|$)/.exec((b.quelle ?? "").trim());
  if (m) return m[1];
  return b.vorlage_id ? vorlageNummer(b.vorlage_id) : "Vorlage";
}

/** Die Quellenangabe ohne die vorangestellte Nummer, die daneben schon als Link steht. */
export function quelleOhneNummer(quelle: string, nummer: string): string {
  const q = (quelle ?? "").trim();
  return q.startsWith(nummer) ? q.slice(nummer.length).replace(/^[\s,:;]+/, "") : q;
}
