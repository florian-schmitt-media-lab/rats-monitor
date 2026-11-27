// Gremien- und Sitzungs-Abos (Vertrag mockups/src/gremien-abos/umsetzung.md,
// Entwurf variante-G.html): Typen, Normalisierung und reine Anzeige-Logik.
//
// WICHTIG ZUR ARCHITEKTUR, wie in lib/abo.ts und lib/abo-person.ts: Was neu
// ist, was ein Abo trifft, wann eine Mail rausgeht, entscheidet Python
// (`abo_gremien_lauf.py`, `abo_service.py`). Hier steht nur, wie die Antworten
// aussehen und wie die Oberfläche sie in Sätze fasst. Einzige Ausnahme ist,
// was vom heutigen Datum abhängt (Ende, Verlauf, nächste Mail): das gehört nach
// frontend/CLAUDE.md ins Frontend, sonst wäre es morgens bis zu 14 h falsch.
//
// Dieses Modul importiert zur Laufzeit NICHTS aus lib/abo.ts (wie
// abo-person.ts): abo.ts benutzt `normalisiereGremienDaten`, ein Rückimport
// ergäbe einen Zyklus.

// ------------------------------------------------------------------ Typen

export type GremienAboTyp = "gremium" | "sitzung";

/** Die sechs Takte, die der Dienst kennt (`abo_gremien_lauf`). */
export type Takt = "sofort" | "taeglich" | "woechentlich" | "2wochen" | "3wochen" | "4wochen";

export type AusloeserSchluessel = "sitzung" | "vorlagen" | "tagesordnung" | "anlagen" | "protokoll";

export type GremienAusloeser = Record<AusloeserSchluessel, boolean>;

export type Empfaenger = {
  email: string;
  status: "aktiv" | "abgemeldet";
  seit: string;
  abgemeldet_am: string | null;
  quittiert: boolean;
};

export type GremiumRef = {
  slug: string;
  stadt: string;
  /** `<slug>:<source_id>` aus gremien.json, oder null, wenn der Name nicht sicher zuzuordnen war. */
  id: string | null;
  name: string;
  /** Mitgliedsgemeinde eines Amtsportals, sonst null. */
  kommune: string | null;
};

export type SitzungRef = {
  id: string;
  sitzungsdatum: string;
  uhrzeit: string | null;
  ort: string | null;
};

export type LetzteMeldung = { art: string; datum: string; titel: string };

/** Schlanke Form des Stand-Objekts, wie `GET /abos` sie anhängt (fail-open `null`). */
export type GremienStand = {
  erststand: string;
  letzte_zustellung: string | null;
  letzte_meldung: LetzteMeldung | null;
  mails_7_tage: number;
  sitzungen_n: number;
  naechste_sitzung: { id: string; sitzungsdatum: string } | null;
  protokoll_da: boolean;
  tagesordnung_da: boolean;
};

export type GremienAboDaten = {
  gremium: GremiumRef;
  sitzung: SitzungRef | null;
  takt: Takt;
  ausloeser: GremienAusloeser;
  empfaenger: Empfaenger[];
  stand: GremienStand | null;
};

// ------------------------------------------------------- Standardwerte

export const TAKT_WERTE: readonly Takt[] = [
  "sofort",
  "taeglich",
  "woechentlich",
  "2wochen",
  "3wochen",
  "4wochen",
];

/**
 * Die Voreinstellung je Typ (Tesler): das Gremium täglich und alles außer
 * Anlagen, die einzelne Sitzung sofort, weil eine Änderung kurz vor dem
 * Termin in einer Wochenmail zu spät käme. „Sitzung angesetzt" ist beim
 * Sitzungs-Abo immer aus, die Sitzung steht ja schon fest.
 */
export function standardAusloeser(typ: GremienAboTyp): GremienAusloeser {
  return {
    sitzung: typ === "gremium",
    vorlagen: true,
    tagesordnung: true,
    anlagen: false,
    protokoll: true,
  };
}

export function standardTakt(typ: GremienAboTyp): Takt {
  return typ === "sitzung" ? "sofort" : "taeglich";
}

// ------------------------------------------------------------ Hilfen

const BERLIN = "Europe/Berlin";

function alsText(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "number" && Number.isFinite(v)) return String(v);
  return "";
}

function textOderNull(v: unknown): string | null {
  const t = alsText(v).trim();
  return t ? t : null;
}

function alsZahl(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

function alsObjekt(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

export function istTakt(v: unknown): v is Takt {
  return typeof v === "string" && (TAKT_WERTE as readonly string[]).includes(v);
}

// ------------------------------------------------------- Normalisierung

function normalisiereAusloeser(raw: unknown, typ: GremienAboTyp): GremienAusloeser {
  const basis = standardAusloeser(typ);
  const a = alsObjekt(raw);
  if (!a) return basis;
  const aus: GremienAusloeser = { ...basis };
  for (const k of Object.keys(basis) as AusloeserSchluessel[]) {
    if (typeof a[k] === "boolean") aus[k] = a[k] as boolean;
  }
  // Ein Sitzungs-Abo meldet keine „neue Sitzung": die Sitzung ist sein Gegenstand.
  if (typ === "sitzung") aus.sitzung = false;
  return aus;
}

function normalisiereEmpfaenger(raw: unknown): Empfaenger[] {
  if (!Array.isArray(raw)) return [];
  const liste: Empfaenger[] = [];
  for (const eintrag of raw) {
    // Der Dienst liefert Objekte; eine reine Adressliste (ältere Fassung oder
    // eine fremde Antwort) wird trotzdem angenommen statt verworfen.
    const e = typeof eintrag === "string" ? { email: eintrag } : alsObjekt(eintrag);
    if (!e) continue;
    const email = alsText(e.email).trim();
    if (!email) continue;
    liste.push({
      email,
      status: e.status === "abgemeldet" ? "abgemeldet" : "aktiv",
      seit: alsText(e.seit),
      abgemeldet_am: textOderNull(e.abgemeldet_am),
      quittiert: e.quittiert === true,
    });
  }
  return liste;
}

function normalisiereStand(raw: unknown): GremienStand | null {
  const s = alsObjekt(raw);
  if (!s) return null;
  const lm = alsObjekt(s.letzte_meldung);
  const ns = alsObjekt(s.naechste_sitzung);
  const nsId = ns ? alsText(ns.id).trim() : "";
  const nsDatum = ns ? alsText(ns.sitzungsdatum).trim() : "";
  return {
    erststand: alsText(s.erststand),
    letzte_zustellung: textOderNull(s.letzte_zustellung),
    letzte_meldung:
      lm && alsText(lm.datum).trim()
        ? { art: alsText(lm.art).trim(), datum: alsText(lm.datum).trim(), titel: alsText(lm.titel).trim() }
        : null,
    mails_7_tage: alsZahl(s.mails_7_tage),
    sitzungen_n: alsZahl(s.sitzungen_n),
    naechste_sitzung: nsId && nsDatum ? { id: nsId, sitzungsdatum: nsDatum } : null,
    protokoll_da: s.protokoll_da === true,
    tagesordnung_da: s.tagesordnung_da === true,
  };
}

/**
 * Die Gremien-Daten eines Abos aus der Dienst-Antwort, oder `null`, wenn
 * Gremiumsname oder Kommune fehlen: ohne sie ließe sich die Zeile weder
 * benennen noch verlinken. Ein Sitzungs-Abo braucht zusätzlich Id und Datum
 * der Sitzung, sonst gäbe es weder Verlauf noch Ende.
 */
export function normalisiereGremienDaten(raw: unknown): GremienAboDaten | null {
  const a = alsObjekt(raw);
  if (!a) return null;
  const typ: GremienAboTyp = a.typ === "sitzung" ? "sitzung" : "gremium";
  const g = alsObjekt(a.gremium);
  if (!g) return null;
  const name = alsText(g.name).trim();
  const slug = alsText(g.slug).trim();
  if (!name || !slug) return null;

  let sitzung: SitzungRef | null = null;
  const s = alsObjekt(a.sitzung);
  if (s) {
    const id = alsText(s.id).trim();
    const sitzungsdatum = alsText(s.sitzungsdatum).trim();
    if (id && sitzungsdatum) {
      sitzung = { id, sitzungsdatum, uhrzeit: textOderNull(s.uhrzeit), ort: textOderNull(s.ort) };
    }
  }
  if (typ === "sitzung" && !sitzung) return null;

  return {
    gremium: {
      slug,
      stadt: alsText(g.stadt).trim(),
      id: textOderNull(g.id),
      name,
      kommune: textOderNull(g.kommune),
    },
    sitzung,
    takt: istTakt(a.takt) ? a.takt : standardTakt(typ),
    ausloeser: normalisiereAusloeser(a.ausloeser, typ),
    empfaenger: normalisiereEmpfaenger(a.empfaenger),
    stand: normalisiereStand(a.stand),
  };
}

// ----------------------------------------------------------- Listen-Logik

/**
 * Ein Gremien- oder Sitzungs-Abo, nach Typ gefragt. Strukturell typisiert,
 * damit lib/heute.ts und lib/abo-person.ts es benutzen können, ohne die
 * vollen Abo-Typen zu kennen.
 */
export function istGremienAbo(abo: { typ?: string | null }): boolean {
  return abo.typ === "gremium" || abo.typ === "sitzung";
}

// ------------------------------------------------------------- Sätze

/** "a", "a und b", "a, b und c" (wie `aufzaehlung` in lib/abo.ts, hier ohne Import). */
function liste(teile: string[]): string {
  if (teile.length < 2) return teile.join("");
  return `${teile.slice(0, -1).join(", ")} und ${teile[teile.length - 1]}`;
}

/**
 * Die Auslöser in der Reihenfolge, in der eine Sitzung abläuft (Mental Model):
 * vor der Sitzung Termin, Vorlagen, Tagesordnung, Anlagen, danach das
 * Protokoll. `kurz` ist das Wort im Satz, `label` die Beschriftung am Schalter.
 */
export type AusloeserEintrag = {
  schluessel: AusloeserSchluessel;
  kurz: string;
  label: string;
  phase: "vor" | "nach";
};

const AUSLOESER_ALLE: AusloeserEintrag[] = [
  { schluessel: "sitzung", kurz: "Sitzungstermine", label: "Neue Sitzung angesetzt", phase: "vor" },
  { schluessel: "vorlagen", kurz: "Vorlagen", label: "Neue Vorlagen", phase: "vor" },
  { schluessel: "tagesordnung", kurz: "Tagesordnungen", label: "Tagesordnung neu oder geändert", phase: "vor" },
  { schluessel: "anlagen", kurz: "Anlagen", label: "Neue Anlagen", phase: "vor" },
  { schluessel: "protokoll", kurz: "Protokolle", label: "Protokoll veröffentlicht", phase: "nach" },
];

/** Die Schalter, die ein Abo dieses Typs zeigt: beim Sitzungs-Abo ohne „Sitzung angesetzt". */
export function ausloeserFuer(typ: GremienAboTyp): AusloeserEintrag[] {
  return typ === "sitzung" ? AUSLOESER_ALLE.filter((a) => a.schluessel !== "sitzung") : AUSLOESER_ALLE;
}

/**
 * Was das Abo meldet, in einem Satz, und was es NICHT meldet (Cognitive
 * Bias: ohne „aber keine Anlagen" wirkte die Voreinstellung vollständig).
 * Derselbe Satz steht in der Übersicht und im Panel.
 */
export function aboSatz(typ: GremienAboTyp, ausloeser: GremienAusloeser): string {
  const eintraege = ausloeserFuer(typ);
  const an = eintraege.filter((e) => ausloeser[e.schluessel]).map((e) => e.kurz);
  const aus = eintraege.filter((e) => !ausloeser[e.schluessel]).map((e) => e.kurz);
  if (an.length === 0) return "Meldet derzeit nichts.";
  if (aus.length === 0) return `Meldet alles: ${liste(an)}.`;
  return `Meldet ${liste(an)}, aber keine ${liste(aus)}.`;
}

export type TaktEintrag = { wert: Takt; label: string; etikett: string };

/** Die Takte samt Beschriftung: `label` für Zeilen, `etikett` für den Knopf („Abonniert täglich"). */
export const TAKTE: readonly TaktEintrag[] = [
  { wert: "sofort", label: "Sofort", etikett: "sofort" },
  { wert: "taeglich", label: "Täglich", etikett: "täglich" },
  { wert: "woechentlich", label: "Wöchentlich", etikett: "wöchentlich" },
  { wert: "2wochen", label: "Alle 2 Wochen", etikett: "alle 2 Wochen" },
  { wert: "3wochen", label: "Alle 3 Wochen", etikett: "alle 3 Wochen" },
  { wert: "4wochen", label: "Alle 4 Wochen", etikett: "alle 4 Wochen" },
];

export function taktLabel(takt: Takt): string {
  return TAKTE.find((t) => t.wert === takt)?.label ?? takt;
}

export function taktEtikett(takt: Takt): string {
  return TAKTE.find((t) => t.wert === takt)?.etikett ?? takt;
}

/**
 * An wen die Mails gehen, aus Sicht der Besitzerin („dich"). In der Zeile
 * „nur an dich", im Satz „an dich". Ab zwei Zusatz-Adressen nur die Zahl,
 * sonst würde die Zeile zur Adressliste.
 */
export function empfaengerSatz(zusatz: string[], form: "zeile" | "satz"): string {
  if (zusatz.length === 0) return form === "zeile" ? "nur an dich" : "an dich";
  if (zusatz.length === 1) return `an dich und ${zusatz[0]}`;
  return `an dich und ${zusatz.length} weitere Adressen`;
}

function wannSatz(takt: Takt): string {
  switch (takt) {
    case "sofort":
      return "Sofort eine Mail";
    case "taeglich":
      return "Täglich eine Sammelmail";
    case "woechentlich":
      return "Wöchentlich eine Sammelmail";
    default:
      return `${taktLabel(takt)} eine Sammelmail`;
  }
}

/** Der Satz im Panel und in der aufgeklappten Zeile: wie oft, an wen, was. */
export function panelSatz(
  typ: GremienAboTyp,
  takt: Takt,
  zusatz: string[],
  ausloeser: GremienAusloeser,
): string {
  return `${wannSatz(takt)} ${empfaengerSatz(zusatz, "satz")}. ${aboSatz(typ, ausloeser)}`;
}

// ------------------------------------------------------- Empfänger

// Grobe Adress-Erkennung wie `emailPlausibel` in lib/abo.ts, kein RFC-Parser.
// Global, damit sie aus „Mia Beispiel <m.beispiel@redaktion.example>" und eingefügten Listen
// jede Adresse einzeln herauszieht.
const RE_ADRESSE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

/**
 * Alle Adressen aus einem getippten oder eingefügten Text (Postel): mit Komma,
 * Zeilenumbruch oder aus einer Mail kopiert. Kleingeschrieben, ohne Dubletten,
 * ohne die schon eingetragenen (und die eigene, die der Aufrufer mitgibt).
 */
export function adressenAusText(text: string, schon: string[]): string[] {
  const vorhanden = new Set(schon.map((a) => a.trim().toLowerCase()));
  const neu: string[] = [];
  for (const treffer of (text ?? "").match(RE_ADRESSE) ?? []) {
    const a = treffer.toLowerCase();
    if (vorhanden.has(a)) continue;
    vorhanden.add(a);
    neu.push(a);
  }
  return neu;
}

/** Die Zusatz-Adressen, die Mails bekommen (abgemeldete zählen nicht). */
export function aktiveZusatzAdressen(empfaenger: Empfaenger[]): string[] {
  return empfaenger.filter((e) => e.status === "aktiv").map((e) => e.email);
}

export type Abweichung = { email: string; abgemeldet_am: string | null };

/**
 * Was die Besitzerin wissen muss (Selective Attention): eine Zusatz-Adresse
 * hat sich über den Link in der Mail abgemeldet, und das ist noch nicht
 * quittiert. Sonst verlässt sie sich weiter darauf, dass das Team mitliest.
 */
export function abweichungen(empfaenger: Empfaenger[]): Abweichung[] {
  return empfaenger
    .filter((e) => e.status === "abgemeldet" && !e.quittiert)
    .map((e) => ({ email: e.email, abgemeldet_am: e.abgemeldet_am }));
}

/** „02.10." aus einem ISO-Datum oder -Zeitstempel, im Kalender der Redaktion. */
export function tagMonat(iso: string | null | undefined): string {
  const roh = (iso ?? "").trim();
  if (!roh) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(roh)) return `${roh.slice(8, 10)}.${roh.slice(5, 7)}.`;
  const d = new Date(roh);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", timeZone: BERLIN }).format(d);
}

export function abweichungSatz(a: Abweichung): string {
  const wann = tagMonat(a.abgemeldet_am);
  return `${a.email} hat sich ${wann ? `am ${wann} ` : ""}über den Link in der Mail abgemeldet und bekommt dieses Abo nicht mehr.`;
}

// ------------------------------------------------- Datum, Ende, Verlauf
//
// Alles hier hängt am heutigen Datum und liegt deshalb im Frontend (s.
// Kopfkommentar). „Heute" kommt immer als ISO-Tag im Berliner Kalender herein
// (`isoDatumInBerlin`), nie aus `new Date()` im Modul: so bleibt jede Funktion
// rein, und eine ISR-Seite friert nichts ein.

/** Nachbeobachtung einer Sitzung: so lange kann noch ein Protokoll kommen. */
export const NACHBEOBACHTUNG_TAGE = 120;

const WOCHENTAG = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];

function tagesZahl(iso: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) / 86_400_000;
}

function isoAusTagesZahl(n: number): string {
  return new Date(n * 86_400_000).toISOString().slice(0, 10);
}

/** Tage von `von` bis `bis` (beides ISO-Tage), positiv in die Zukunft. */
export function tageZwischen(von: string, bis: string): number | null {
  const a = tagesZahl(von);
  const b = tagesZahl(bis);
  return a === null || b === null ? null : Math.round(b - a);
}

/** „Do 22.10." aus einem ISO-Tag. */
export function wochentagKurz(iso: string): string {
  const n = tagesZahl(iso);
  if (n === null) return "";
  const wt = WOCHENTAG[new Date(n * 86_400_000).getUTCDay()];
  return `${wt} ${iso.slice(8, 10)}.${iso.slice(5, 7)}.`;
}

function datumLang(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${m[3]}.${m[2]}.${m[1]}` : "";
}

/**
 * Der letzte Tag eines Sitzungs-Abos: Sitzung + 120 Tage. Eine reine
 * Funktion statt eines Statusfelds (Vertrag): das Ende verschiebt sich mit,
 * wenn das Portal die Sitzung verlegt. Ein Gremien-Abo endet nie.
 */
export function ende(d: GremienAboDaten): string | null {
  if (!d.sitzung) return null;
  const n = tagesZahl(d.sitzung.sitzungsdatum);
  return n === null ? null : isoAusTagesZahl(n + NACHBEOBACHTUNG_TAGE);
}

/**
 * Lässt sich diese Sitzung noch abonnieren? Bis zum letzten Tag der
 * Nachbeobachtung: danach wäre das Abo sofort abgeschlossen.
 */
export function sitzungAbonnierbar(sitzungsdatum: string | null | undefined, heute: string): boolean {
  const n = tagesZahl(sitzungsdatum ?? "");
  if (n === null) return false;
  return heute <= isoAusTagesZahl(n + NACHBEOBACHTUNG_TAGE);
}

/**
 * Gehört das Abo ins „Abgeschlossen"? Ein Sitzungs-Abo nach seinem letzten
 * Tag, und jedes Abo, das die Besitzerin über den Link in der Mail beendet
 * hat (`aktiv: false`): es meldet nichts mehr, stünde zwischen den laufenden
 * aber wie eines, das noch meldet.
 */
export function istAbgeschlossen(
  abo: { aktiv: boolean; gremien: GremienAboDaten | null },
  heute: string,
): boolean {
  if (!abo.aktiv) return true;
  const letzter = abo.gremien ? ende(abo.gremien) : null;
  return !!letzter && heute > letzter;
}

export type VerlaufSchritt = {
  titel: string;
  text: string;
  zustand: "fertig" | "jetzt" | "offen";
};

function relativ(tage: number): string {
  if (tage === 0) return "heute";
  if (tage === 1) return "morgen";
  if (tage === -1) return "gestern";
  return tage > 0 ? `in ${tage} Tagen` : `vor ${-tage} Tagen`;
}

/**
 * Wie weit ein Sitzungs-Abo ist (Goal-Gradient): Tagesordnung, Sitzung,
 * Protokoll, Ende. Genau ein Schritt ist „jetzt", der nächste, der noch
 * aussteht. Fehlt der Stand (der Dienst joint ihn fail-open), fallen
 * Tagesordnung und Protokoll weg, statt „steht noch aus" zu behaupten.
 */
export function verlauf(d: GremienAboDaten, heute: string): VerlaufSchritt[] {
  if (!d.sitzung) return [];
  const datum = d.sitzung.sitzungsdatum;
  const bis = tageZwischen(heute, datum);
  const vorbei = bis !== null && bis < 0;
  const letzter = ende(d);
  const schritte: VerlaufSchritt[] = [];

  if (d.stand) {
    schritte.push({
      titel: "Tagesordnung",
      text: d.stand.tagesordnung_da ? "liegt vor" : vorbei ? "nicht erfasst" : "steht noch aus",
      zustand: d.stand.tagesordnung_da || vorbei ? "fertig" : "offen",
    });
  }
  schritte.push({
    titel: "Sitzung",
    text: [wochentagKurz(datum), bis === null ? "" : relativ(bis)].filter(Boolean).join(", "),
    zustand: vorbei ? "fertig" : "offen",
  });
  if (d.stand) {
    schritte.push({
      titel: "Protokoll",
      text: d.stand.protokoll_da ? "liegt vor" : "steht noch aus",
      zustand: d.stand.protokoll_da ? "fertig" : "offen",
    });
  }
  schritte.push({
    titel: "Ende",
    text: `${datumLang(letzter ?? "")}, ${NACHBEOBACHTUNG_TAGE} Tage nach der Sitzung`,
    zustand: letzter && heute > letzter ? "fertig" : "offen",
  });

  // Der erste noch offene Schritt ist der, auf den das Abo gerade wartet.
  const naechster = schritte.find((s) => s.zustand === "offen");
  if (naechster) naechster.zustand = "jetzt";
  return schritte;
}

/**
 * Die Art einer Meldung in Alltagssprache. Bewusst über Präfixe, damit eine
 * neue Feinheit des Laufs („tagesordnung_neu") nicht als Rohschlüssel in der
 * Oberfläche landet. Unbekanntes fällt auf den Titel zurück.
 */
function meldungsArt(art: string, titel: string): string {
  const a = art.toLowerCase();
  if (a.startsWith("tagesordnung")) return a.includes("geaendert") ? "Tagesordnung geändert" : "Tagesordnung";
  if (a.startsWith("protokollauszug")) return "Protokollauszug";
  if (a.startsWith("protokoll")) return "Protokoll";
  if (a.startsWith("beschlussuebersicht")) return "Beschlussübersicht";
  if (a.startsWith("sitzung")) return "Neue Sitzung";
  if (a.startsWith("vorlage")) return "Neue Vorlage";
  if (a.startsWith("anlage")) return "Neue Anlage";
  if (a.startsWith("einladung")) return "Einladung";
  return titel || "Neuigkeit";
}

/** „Tagesordnung geändert, 05.10." für die Zeile der Übersicht. */
export function letzteMeldungText(m: LetzteMeldung): string {
  return `${meldungsArt(m.art, m.titel)}, ${tagMonat(m.datum)}`;
}

/**
 * Der Abschluss eines beendeten Abos (Peak-End), statt dass es wortlos
 * verschwindet. Die Zahl der Mails nennt er nicht: der Stand liefert nur die
 * der letzten sieben Tage, eine Gesamtzahl wäre geraten.
 */
export function bilanz(abo: { aktiv: boolean; gremien: GremienAboDaten | null }): string {
  const d = abo.gremien;
  const teile: string[] = [];
  const letzter = d ? ende(d) : null;
  if (!abo.aktiv) teile.push("Über den Abmeldelink in der Mail beendet.");
  else if (letzter) {
    teile.push(`Abgeschlossen am ${datumLang(letzter)}, ${NACHBEOBACHTUNG_TAGE} Tage nach der Sitzung.`);
  }
  if (d?.stand) {
    const lm = d.stand.letzte_meldung;
    teile.push(
      lm
        ? `Zuletzt gemeldet: ${meldungsArt(lm.art, lm.titel)} am ${datumLang(lm.datum)}.`
        : "Gemeldet wurde in dieser Zeit nichts.",
    );
  }
  return teile.join(" ");
}

// ------------------------------------------------------- Nächste Mail
//
// Die Läufe (Vertrag): morgens um 6:35 Uhr für alle Takte, dazu stündlich zur
// 35. Minute von 8 bis 18 Uhr nur für „sofort". Ob dann wirklich eine Mail
// kommt, hängt daran, ob es etwas Neues gibt. Die Oberfläche sagt deshalb
// „frühestens", nie „kommt".

export const MORGENLAUF: [number, number] = [6, 35];
const SOFORT_STUNDEN = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18];

type Wandzeit = { iso: string; stunde: number; minute: number };

function inBerlin(zeit: Date): Wandzeit {
  const teile = new Intl.DateTimeFormat("en-GB", {
    timeZone: BERLIN,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(zeit);
  const t = (typ: string) => teile.find((p) => p.type === typ)?.value ?? "";
  return {
    iso: `${t("year")}-${t("month")}-${t("day")}`,
    stunde: Number(t("hour")),
    minute: Number(t("minute")),
  };
}

/** Der Zeitpunkt einer Berliner Uhrzeit an einem ISO-Tag (Sommer- und Winterzeit). */
export function berlinZeitpunkt(iso: string, stunde: number, minute: number): Date {
  const n = tagesZahl(iso) ?? 0;
  const wunsch = n * 86_400_000 + (stunde * 60 + minute) * 60_000;
  // Erst als UTC raten, dann um die Abweichung der Berliner Wanduhr korrigieren.
  // Zwei Runden genügen auch am Umstellungstag.
  let ms = wunsch;
  for (let i = 0; i < 2; i++) {
    const w = inBerlin(new Date(ms));
    const ist = (tagesZahl(w.iso) ?? 0) * 86_400_000 + (w.stunde * 60 + w.minute) * 60_000;
    ms += wunsch - ist;
  }
  return new Date(ms);
}

/**
 * Der erste Lauf nach `jetzt`, frühestens am Tag `abTag`, zu einer der
 * Uhrzeiten. Geteilt mit der Übersicht (Themen laufen um 6:30 Uhr).
 */
export function naechsterLauf(
  jetzt: Date,
  uhrzeiten: [number, number][],
  abTag?: string | null,
): Date {
  const heute = inBerlin(jetzt).iso;
  let tag = abTag && abTag > heute ? abTag : heute;
  const sortiert = [...uhrzeiten].sort((a, b) => a[0] * 60 + a[1] - (b[0] * 60 + b[1]));
  for (let i = 0; i < 400; i++) {
    for (const [h, m] of sortiert) {
      const z = berlinZeitpunkt(tag, h, m);
      if (z.getTime() > jetzt.getTime()) return z;
    }
    tag = isoAusTagesZahl((tagesZahl(tag) ?? 0) + 1);
  }
  return berlinZeitpunkt(tag, sortiert[0][0], sortiert[0][1]);
}

const TAKT_TAGE: Record<Takt, number> = {
  sofort: 0,
  taeglich: 1,
  woechentlich: 7,
  "2wochen": 14,
  "3wochen": 21,
  "4wochen": 28,
};

/**
 * Wann frühestens die nächste Mail dieses Abos kommt. Der Takt zählt ab dem
 * Tag der letzten Mail (wie `abo_zustellung.faellig` bei den Themen); ohne
 * letzte Mail ist der nächste Lauf der früheste.
 */
export function naechsteMail(d: GremienAboDaten, jetzt: Date): Date {
  if (d.takt === "sofort") {
    return naechsterLauf(jetzt, [MORGENLAUF, ...SOFORT_STUNDEN.map((h): [number, number] => [h, 35])]);
  }
  const letzte = d.stand?.letzte_zustellung;
  const letzteTag = letzte ? inBerlin(new Date(letzte)).iso : null;
  const abTag =
    letzteTag && tagesZahl(letzteTag) !== null
      ? isoAusTagesZahl((tagesZahl(letzteTag) as number) + TAKT_TAGE[d.takt])
      : null;
  return naechsterLauf(jetzt, [MORGENLAUF], abTag);
}

/** „heute, 14:35 Uhr", „morgen, 6:35 Uhr", sonst „Mo 12.10.". */
export function naechsteMailText(zeit: Date, jetzt: Date): string {
  const z = inBerlin(zeit);
  const tage = tageZwischen(inBerlin(jetzt).iso, z.iso) ?? 99;
  const uhr = `${z.stunde}:${String(z.minute).padStart(2, "0")} Uhr`;
  if (tage <= 0) return `heute, ${uhr}`;
  if (tage === 1) return `morgen, ${uhr}`;
  return wochentagKurz(z.iso);
}

// ------------------------------------------------- Abo zu einer Seite

type GremienAboArtig = {
  typ?: string | null;
  aktiv?: boolean;
  beispiel?: boolean;
  gremien?: GremienAboDaten | null;
};

function laeuft(a: GremienAboArtig): boolean {
  return a.aktiv !== false && !a.beispiel && !!a.gremien;
}

/**
 * Das laufende Gremien-Abo zu diesem Gremium, über die Id aus gremien.json.
 * Die Oberfläche matcht nur über Ids (Vertrag); Namensvarianten löst Python.
 */
export function aboFuerGremium<T extends GremienAboArtig>(
  abos: T[] | null | undefined,
  gremiumId: string,
): T | null {
  if (!abos || !gremiumId) return null;
  return abos.find((a) => a.typ === "gremium" && laeuft(a) && a.gremien?.gremium.id === gremiumId) ?? null;
}

/** Das laufende Sitzungs-Abo zu dieser Sitzung. */
export function aboFuerSitzung<T extends GremienAboArtig>(
  abos: T[] | null | undefined,
  sitzungId: string,
): T | null {
  if (!abos || !sitzungId) return null;
  return abos.find((a) => a.typ === "sitzung" && laeuft(a) && a.gremien?.sitzung?.id === sitzungId) ?? null;
}

// ------------------------------------------------------- Takt-Wahl

/** Die vier Pillen (Miller): erst „Seltener" öffnet 2, 3 oder 4 Wochen. */
export type TaktPille = "sofort" | "taeglich" | "woechentlich" | "seltener";

export function pilleFuerTakt(takt: Takt): TaktPille {
  return takt === "sofort" || takt === "taeglich" || takt === "woechentlich" ? takt : "seltener";
}

export function taktAusPille(pille: TaktPille, wochen: number): Takt {
  if (pille !== "seltener") return pille;
  return wochen === 3 ? "3wochen" : wochen === 4 ? "4wochen" : "2wochen";
}

export function wochenAusTakt(takt: Takt): number {
  return takt === "3wochen" ? 3 : takt === "4wochen" ? 4 : 2;
}

function mitAnderen(n: number, wort: string): string {
  if (n <= 0) return "";
  return n === 1
    ? ` Kommt zusammen mit deinem anderen ${wort} Gremien-Abo in einer Mail.`
    : ` Kommt zusammen mit deinen ${n} anderen ${wort} Gremien-Abos in einer Mail.`;
}

/**
 * Der Hinweis unter dem Takt. Wer „täglich" wählt, fragt sich, ob dann je
 * Gremium eine eigene Mail kommt; der Hinweis nennt, mit wie vielen anderen
 * Abos sie gebündelt kommt. Die Sofort-Zeiten stehen erst da, wenn Sofort
 * gewählt ist (Paradox of the Active User).
 */
export function taktHilfe(takt: Takt, andereGleicherTakt: number): string {
  switch (takt) {
    case "sofort":
      return "Sobald der Ratsmonitor es findet. Er sieht stündlich nach, 8 bis 18 Uhr; was abends auftaucht, kommt am nächsten Morgen.";
    case "taeglich":
      return `Einmal am Tag eine Sammelmail.${mitAnderen(andereGleicherTakt, "täglichen")}`;
    case "woechentlich":
      return `Einmal pro Woche eine Sammelmail.${mitAnderen(andereGleicherTakt, "wöchentlichen")}`;
    default:
      return `${taktLabel(takt)} eine Sammelmail mit allem, was seitdem dazukam.`;
  }
}

// ---------------------------------------------------------- Nutzlast

export type GremienAboNutzlast = {
  typ: GremienAboTyp;
  gremium: GremiumRef;
  sitzung?: SitzungRef;
  takt?: Takt;
  ausloeser?: GremienAusloeser;
  empfaenger?: string[];
};

/** Eine Änderung an Takt, Auslösern oder der Vollliste der Zusatz-Adressen. */
export type GremienEinstellungAenderung = {
  takt?: Takt;
  ausloeser?: GremienAusloeser;
  empfaenger?: string[];
};

/**
 * Ein Abo, das es noch nicht gibt: „Gremium hinzufügen" auf der Abos-Seite
 * zeigt erst die Einstellungen und legt erst mit „Abonnieren" an. Startwerte
 * wie beim Ein-Klick-Abo.
 */
export function entwurfDaten(typ: GremienAboTyp, gremium: GremiumRef, sitzung: SitzungRef | null = null): GremienAboDaten {
  return {
    gremium: { ...gremium },
    sitzung: sitzung ? { ...sitzung } : null,
    takt: standardTakt(typ),
    ausloeser: standardAusloeser(typ),
    empfaenger: [],
    stand: null,
  };
}

/** Eine Änderung in den Entwurf übernehmen, ohne etwas zu speichern. */
export function entwurfAendern(d: GremienAboDaten, aenderung: GremienEinstellungAenderung): GremienAboDaten {
  return {
    ...d,
    takt: aenderung.takt ?? d.takt,
    ausloeser: aenderung.ausloeser ? { ...aenderung.ausloeser } : d.ausloeser,
    empfaenger: aenderung.empfaenger
      ? aenderung.empfaenger.map((email) => ({
          email,
          status: "aktiv" as const,
          seit: "",
          abgemeldet_am: null,
          quittiert: false,
        }))
      : d.empfaenger,
  };
}

/**
 * Nutzlast für `POST /abo-gremium`. Ohne `einstellungen` bleiben Takt und
 * Auslöser weg: ein Klick legt das Abo mit den Standardwerten des Dienstes an
 * (Tesler), die Antwort bringt sie mit. Mit `einstellungen` (Entwurf auf der
 * Abos-Seite) gehen die gewählten Werte mit. Die Adresse der Besitzerin kommt
 * aus dem Token, nie aus der Nutzlast.
 */
export function baueGremienAboNutzlast(opts: {
  typ: GremienAboTyp;
  gremium: GremiumRef;
  sitzung?: SitzungRef | null;
  einstellungen?: GremienAboDaten;
}): GremienAboNutzlast {
  const n: GremienAboNutzlast = { typ: opts.typ, gremium: { ...opts.gremium } };
  if (opts.typ === "sitzung" && opts.sitzung) n.sitzung = { ...opts.sitzung };
  const e = opts.einstellungen;
  if (e) {
    n.takt = e.takt;
    n.ausloeser = { ...e.ausloeser };
    n.empfaenger = e.empfaenger.map((x) => x.email);
  }
  return n;
}

// ------------------------------------------------- Sätze rund um den Knopf

/** Der Satz unter dem Knopf, VOR dem Klick (Tesler): was der eine Klick anlegt. */
export function vorabSatz(typ: GremienAboTyp): string {
  return typ === "sitzung"
    ? `Ein Klick genügt: sofort eine Mail, wenn Vorlagen, Tagesordnung oder Protokoll dieser Sitzung neu sind. Das Abo endet ${NACHBEOBACHTUNG_TAGE} Tage nach der Sitzung von selbst.`
    : "Ein Klick genügt: einmal am Tag eine Mail, wenn ein Termin angesetzt wird oder Vorlagen, Tagesordnung oder Protokoll neu sind. Anpassen kannst du es danach.";
}

/** Nach „Abonniert." im Panel (Peak-End): was als Nächstes passiert. */
export function erledigtSatz(d: GremienAboDaten): string {
  const letzter = ende(d);
  if (letzter) {
    return `Das Abo endet von selbst am ${datumLang(letzter)}, ${NACHBEOBACHTUNG_TAGE} Tage nach der Sitzung, damit auch ein spätes Protokoll noch ankommt.`;
  }
  return "Die erste Mail kommt, sobald sich in diesem Gremium etwas tut. Alle Abos stehen unter „Abos“.";
}

/**
 * „Zuletzt genutzt": aktive Zusatz-Adressen aus den anderen Gremien-Abos, die
 * in diesem noch fehlen. Abgemeldete schlägt sie nicht vor, die wollen nicht.
 */
export function vorschlagsAdressen(
  abos: { gremien?: GremienAboDaten | null }[],
  schon: string[],
  max = 3,
): string[] {
  const vorhanden = new Set(schon.map((a) => a.toLowerCase()));
  const vorschlaege: string[] = [];
  for (const a of abos) {
    for (const e of a.gremien?.empfaenger ?? []) {
      const adresse = e.email.toLowerCase();
      if (e.status !== "aktiv" || vorhanden.has(adresse)) continue;
      vorhanden.add(adresse);
      vorschlaege.push(adresse);
    }
  }
  return vorschlaege.slice(0, max);
}

/**
 * Die dritte Angabe in der Zeile „Takt · an wen · …": beim Gremium die letzte
 * Meldung, ersatzweise die nächste Sitzung; beim Sitzungs-Abo Uhrzeit und Ort.
 * Ist nichts bekannt, bleibt sie leer.
 */
export function zeileZusatz(d: GremienAboDaten): string {
  if (d.sitzung) {
    return [d.sitzung.uhrzeit ? `${d.sitzung.uhrzeit} Uhr` : "", d.sitzung.ort ?? ""].filter(Boolean).join(", ");
  }
  const lm = d.stand?.letzte_meldung;
  if (lm) return `zuletzt: ${letzteMeldungText(lm)}`;
  const ns = d.stand?.naechste_sitzung;
  if (ns) return `nächste Sitzung: ${wochentagKurz(ns.sitzungsdatum)}`;
  return "";
}
