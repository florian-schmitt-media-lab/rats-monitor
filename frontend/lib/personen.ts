// Reine Typen + Helfer rund um die Personenprofile (data/personen/<id>.json).
// Bewusst OHNE Server-/SDK-Importe, damit sie isoliert (Vitest) testbar sind.
// Den Fetch/fs-Zugriff macht lib/personen-data.ts.

import { memberFacetForName, stadtFacetForName } from "./filter-sort";
import { istImGebietAuswahl, type Gebiet } from "./gebiet";
import { gebietFuerFacette, type GebietKey } from "./regionen";

export type PersonQuelle = {
  slug: string;
  stadt: string;
  quelle: string;
  source_id: string;
  detail_url: string | null;
};

export type PersonMitgliedschaft = {
  slug: string;
  stadt: string;
  /**
   * Mitgliedsgemeinde des GREMIUMS („Gemeinde Beispielsand"). Optional: nur die
   * aufgeschlüsselten Portale führen sie, und ein Alt-Profil in GCS trägt das
   * Feld erst nach dem nächsten Lauf des wöchentlichen Personen-Jobs.
   */
  kommune?: string | null;
  gremium_id: string;
  gremium_name: string;
  gremium_art: string | null;
  rolle: string | null;
  fraktion: string | null;
  von: string | null;
  bis: string | null; // null = laufend
  wahlperiode: string | null;
  stimmrecht: boolean | null;
  aktuell: boolean;
  /**
   * Gewählt, noch nicht im Amt (`von` liegt in der Zukunft). Optional und nur
   * gesetzt, wenn wahr: ein Alt-Profil ohne das Feld liest sich wie bisher.
   */
  kuenftig?: boolean;
};

/**
 * Ein Amt der Person (Bürgermeisterin, Ratsvorsitz, Ausschussvorsitz …),
 * abgeleitet von `aemter.py` aus den LAUFENDEN Mitgliedschaften.
 *
 * `rang` ist die Rangfolge aus demselben Modul (1 = Spitzenamt … 5 =
 * Ausschussvorsitz); sie steht mit im Artefakt, damit die Anzeige „Bürgermeister"
 * von „Ausschussvorsitzender" unterscheiden kann, ohne die Beschriftung zu
 * interpretieren. `gremium` sagt nur beim Ausschussvorsitz etwas — dort steht
 * das Amt ohne den Ausschussnamen im Leeren.
 */
export type PersonAmt = {
  amt: string;
  rang: number;
  stadt: string | null;
  slug: string | null;
  gremium: string | null;
};

/** Rangfolge aus `aemter.py` — nur die Stufen, die das Frontend unterscheidet. */
export const RANG_SPITZE = 1;
export const RANG_RATSVORSITZ = 3;
export const RANG_AUSSCHUSSVORSITZ = 5;

export type PersonPossibleMatch = {
  canonical_id: string;
  name: string;
  reason: string;
};

export type PersonMerge = {
  confidence: "manual" | "high" | "medium" | null;
  basis: string;
  merged_from: PersonQuelle[];
  possible_matches: PersonPossibleMatch[];
};

export type PersonKontakt = {
  email: string | null;
  telefon: string | null;
  mobil: string | null;
  anschrift: string | null;
};

// Eine von dieser Person (bzw. ihrer Fraktion) eingebrachte Vorlage. `basis`
// macht die Urheberschaft transparent: "underDirectionOf" = strukturiert aus dem
// RIS (Antragsteller/Federfuehrung), "titel" = aus dem Vorlagentitel erkannt.
export type PersonUrheberVorlage = {
  vorlage_id: string;
  titel: string;
  datum: string | null;
  typ: string | null;
  slug: string;
  stadt: string;
  urheber_typ: "fraktion" | "person";
  basis: "underDirectionOf" | "titel";
};

// Eine Vorlage, die in einem Gremium behandelt wurde, dem diese Person angehoert.
export type PersonBehandelteVorlage = {
  vorlage_id: string;
  titel: string;
  datum: string | null;
  slug: string;
  gremium_name: string;
  rolle_im_gremium: string | null;
};

export type PersonProfil = {
  canonical_id: string;
  name: string;
  vorname: string | null;
  nachname: string | null;
  titel: string | null;
  gender: string | null;
  foto: string | null;
  fraktionen: string[];
  /**
   * Partei/Waehlergemeinschaft, sofern die Fraktionsangabe sie nicht schon nennt
   * ("fraktionslos" + Partei). Optional: der GCS-Index traegt das Feld erst nach
   * dem naechsten Lauf des woechentlichen Personen-Jobs.
   */
  parteien?: string[];
  kommunen: string[];
  /**
   * Kommunen dieses Profils, deren RIS Fraktionen ueberhaupt nicht fuehrt
   * (Hilter a.T.W.). Optional und nur im Ausnahmefall gesetzt; der GCS-Index
   * traegt das Feld erst nach dem naechsten Lauf des Personen-Jobs. Bewusst
   * eine Liste: ein zusammengefuehrtes Profil kann Quellen in mehreren
   * Kommunen haben, und der Hinweis gilt dann nur fuer die genannte.
   */
  kommunen_ohne_fraktionen?: string[];
  kontakt: PersonKontakt;
  geburtsdatum: string | null;
  beruf: string | null;
  status: string | null;
  quellen: PersonQuelle[];
  merge: PersonMerge;
  mitgliedschaften: PersonMitgliedschaft[];
  eingebracht: PersonUrheberVorlage[]; // Phase 2
  behandelt: PersonBehandelteVorlage[]; // Phase 2
  /**
   * Ämter aus den laufenden Mitgliedschaften, nach Rang sortiert. Optional und
   * additiv: die weitaus meisten Mandatsträger haben keins, und ein alter Stand
   * in GCS trägt das Feld erst nach dem nächsten Lauf des wöchentlichen
   * Personen-Jobs.
   */
  aemter?: PersonAmt[];
};

export type PersonIndexEntry = {
  canonical_id: string;
  name: string;
  /**
   * Akademischer Grad/Ehrentitel („Dr. h. c.", „Dipl.Ing. (FH)"). Optional —
   * ein Alt-Index in GCS trägt das Feld nicht, dann steht wie bisher nur der
   * Name. Bewusst NEBEN `name` statt darin: `lib/summary-person-links.ts`
   * matcht Namen im Fließtext einer Zusammenfassung, und „Dr. h. c. Lene
   * Tammen" stünde dort nie.
   */
  titel?: string | null;
  /**
   * Hat die Person mindestens eine laufende Mitgliedschaft (bzw. keine
   * abgelaufene, die das Gegenteil belegt)? Optional und additiv: fehlt das
   * Feld, gilt der Eintrag als amtierend — ein Alt-Index verhält sich damit
   * exakt wie vor der Trennung (s. `istAmtierend`).
   */
  aktuell?: boolean;
  /**
   * Frühester künftiger Beginn einer Person, die heute nirgends sitzt
   * (nach der Kommunalwahl Erstgewählte, ISO-Tag). Optional und additiv: nur
   * gesetzt, wenn es ihn gibt (s. `istGewaehlt`).
   */
  ab?: string;
  /** Zahl der Gremien mit laufender Mitgliedschaft (Unterscheidungsmerkmal). */
  gremien?: number;
  fraktionen: string[];
  parteien?: string[];
  kommunen: string[];
  /**
   * Mitgliedsgemeinden aus den Gremien der Person („Gemeinde Beispielsand"). Nur bei
   * den aufgeschlüsselten Portalen gesetzt — ein Amtsportal trägt die Gremien
   * mehrerer Gemeinden, `kommunen` kennt aber nur das Portal („Amt
   * Beispielheide"). Optional und ADDITIV: fehlt das Feld (Alt-Index in GCS, und
   * jede nicht aufgeschlüsselte Kommune), filtert und rendert die
   * Liste exakt wie vorher.
   */
  gemeinden?: string[];
  hat_foto: boolean;
  /**
   * Foto-URL fuer die kleine Vorschau in der Liste. Optional: der GCS-Index
   * traegt das Feld erst nach dem naechsten Lauf des woechentlichen
   * Personen-Jobs. Bis dahin bleibt es undefined und die Liste zeigt wie bisher
   * die Initialen — kein Bruch, nur noch keine Bilder.
   */
  foto?: string | null;
  // Beste Fraktion pro Kommune (Portal-Stadt -> Fraktion), von s3personen
  // geschrieben. Optional: der GCS-Index traegt das Feld erst nach dem naechsten
  // Lauf des woechentlichen Personen-Jobs -> rueckwaertskompatibel behandeln.
  fraktion_je_kommune?: Record<string, string>;
  /**
   * Pro Kommune das wichtigste Amt (`aemter.je_kommune`). Bewusst nur
   * Beschriftung und Rang, kein Gremium: der Index geht komplett an jeden
   * Client. Optional wie `fraktion_je_kommune` — fehlt das Feld, zeigt die
   * Liste wie bisher kein Amt.
   */
  aemter_je_kommune?: Record<string, { amt: string; rang: number }>;
  /**
   * Die Fraktionen als Anzeigeschlüssel („CDU" für „CDU-Fraktion", „Grüne"
   * für alle Bündnis-90-Schreibweisen). Die Regel steht in Python an der
   * Quelle (s3personen); optional und additiv wie die Felder oben: ohne sie
   * filtert die Mandatsträger-Seite nach der rohen Schreibweise.
   */
  fraktionen_norm?: string[];
  fraktion_norm_je_kommune?: Record<string, string>;
  /** Kontakt aus dem Voll-Profil (RIS-öffentlich); optional und additiv. */
  email?: string | null;
  telefon?: string | null;
};

// Gueltige canonical_id (Schutz vor Path-Traversal / SSRF im Loader).
export function isValidPersonId(id: string): boolean {
  return /^p-[0-9a-f]{6,}$/.test(id);
}

// Initialen fuer den Avatar-Platzhalter (kein Foto vorhanden).
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

// Trennt Mitgliedschaften in aktuelle, kuenftige und fruehere (je eine
// Sektion). Kuenftig ist ein Mandat, dessen Beginn noch aussteht: nach der
// Kommunalwahl tragen die RIS die neue Wahlperiode vorab ein.
export function partitionMitgliedschaften(list: PersonMitgliedschaft[]): {
  aktuell: PersonMitgliedschaft[];
  kuenftig: PersonMitgliedschaft[];
  frueher: PersonMitgliedschaft[];
} {
  const aktuell: PersonMitgliedschaft[] = [];
  const kuenftig: PersonMitgliedschaft[] = [];
  const frueher: PersonMitgliedschaft[] = [];
  for (const m of list) (m.aktuell ? aktuell : m.kuenftig ? kuenftig : frueher).push(m);
  return { aktuell, kuenftig, frueher };
}

export type KommuneGruppe = { stadt: string; items: PersonMitgliedschaft[] };

/**
 * Gruppiert Mitgliedschaften nach Kommune (Reihenfolge des ersten Auftretens).
 *
 * Überschrift ist die Mitgliedsgemeinde des Gremiums, sobald es eine hat: Ein
 * Amtsportal trägt die Gremien mehrerer Gemeinden, und unter der einen
 * Überschrift „Amt Beispielheide" stünden drei Zeilen „Gemeindevertretung"
 * nebeneinander, die nicht auseinanderzuhalten sind. Die Gremien des Amts
 * selbst (Amtsausschuss, Schulverband) führen keine und behalten den
 * Portalnamen.
 */
export function groupByKommune(list: PersonMitgliedschaft[]): KommuneGruppe[] {
  const groups: KommuneGruppe[] = [];
  const byStadt = new Map<string, KommuneGruppe>();
  for (const m of list) {
    const stadt = m.kommune || m.stadt;
    let g = byStadt.get(stadt);
    if (!g) {
      g = { stadt, items: [] };
      byStadt.set(stadt, g);
      groups.push(g);
    }
    g.items.push(m);
  }
  return groups;
}

// Ob die Merge-Info einen echten Cross-Quellen-Merge beschreibt (Banner zeigen).
export function isMerged(merge: PersonMerge): boolean {
  return merge.merged_from.length > 1;
}

// Akzent-armer Suchschluessel: nur NFKD + kombinierende Zeichen entfernt (ue->u,
// ae->a). Erlaubt Treffer, wenn der Nutzer den Umlaut ganz weglaesst ("jurgen").
export function foldAccents(s: string): string {
  return s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
}

// Umlaut-Suchschluessel wie person_merge.normalize_name: deutsche Umlaute in
// Digraphen (ae/oe/ue/ss) VOR dem Akzent-Strippen, damit "Jürgen"=="Juergen".
export function foldUmlaut(s: string): string {
  let t = s.toLowerCase();
  for (const [a, b] of [["ä", "ae"], ["ö", "oe"], ["ü", "ue"], ["ß", "ss"]] as const) {
    t = t.split(a).join(b);
  }
  return foldAccents(t);
}

// Ob `needle` im `hay` steckt — umlaut-/akzent-tolerant. Ein Match gilt, wenn er
// unter der Umlaut-Faltung ODER der reinen Akzent-Faltung greift. So finden alle
// drei Schreibweisen einander: "Jürgen"=="Juergen" (Umlaut-Faltung) und
// "Jürgen"=="jurgen" (Akzent-Faltung, ü->u).
// Exportiert, damit die Summary-Anreicherung (lib/summary-person-links.ts) den
// "Fraktion steht schon im Text?"-Test umlaut-tolerant fahren kann, statt die
// Fold-Logik zu duplizieren.
export function tolerantIncludes(hay: string, needle: string): boolean {
  return (
    foldUmlaut(hay).includes(foldUmlaut(needle)) ||
    foldAccents(hay).includes(foldAccents(needle))
  );
}

/**
 * Der Name, wie ihn die Person überall trägt — inklusive Titel.
 *
 * Das Dossier setzte den Titel schon immer davor („Dr. h. c. Lene
 * Tammen"), die Liste zeigte den blanken `name` („Lene Tammen") —
 * dieselbe Person hieß an zwei Orten verschieden. Eine Stelle, beide Orte.
 */
export function anzeigeName(e: Pick<PersonIndexEntry, "name" | "titel">): string {
  const t = (e.titel ?? "").trim();
  return t ? `${t} ${e.name}` : e.name;
}

/**
 * Sitzt die Person heute noch in einem Gremium?
 *
 * **Ein fehlendes Feld heißt „ja".** Der GCS-Index trägt `aktuell` erst nach
 * dem nächsten Lauf des wöchentlichen Personen-Jobs; bis dahin darf die Liste
 * nicht auf einen Schlag leer sein. Nur ein ausdrückliches `false` blendet aus.
 */
export function istAmtierend(e: PersonIndexEntry): boolean {
  return e.aktuell !== false;
}

/**
 * Gewählt, aber noch nicht im Amt? Dann ist die Person weder amtierend noch
 * ehemalig, und die Liste nennt den Beginn (`ab`) statt „ehemalig".
 */
export function istGewaehlt(e: PersonIndexEntry): boolean {
  return !istAmtierend(e) && !!e.ab;
}

/**
 * Steht die Person ohne den Ehemaligen-Schalter in der Liste? Amtierende und
 * Gewählte: wer neu in den Rat kommt, ist für die Redaktion die Nachricht, und
 * die Zeile nennt den Beginn. Zahl und Zeilen der Liste lesen beide diese Regel.
 */
export function inStandardliste(e: PersonIndexEntry): boolean {
  return istAmtierend(e) || istGewaehlt(e);
}

/**
 * Das wichtigste Amt einer Person über alle ihre Kommunen hinweg.
 *
 * Kleinerer Rang gewinnt; bei Gleichstand entscheidet die Beschriftung
 * alphabetisch, damit die Zeile nicht je nach Reihenfolge im Index anders
 * aussieht. Ohne Amt (und bei einem Alt-Index ohne das Feld) `null`.
 */
export function hoechstesAmt(
  e: PersonIndexEntry,
): { amt: string; rang: number; stadt: string } | null {
  let best: { amt: string; rang: number; stadt: string } | null = null;
  for (const [stadt, a] of Object.entries(e.aemter_je_kommune ?? {})) {
    if (!best || a.rang < best.rang || (a.rang === best.rang && a.amt < best.amt)) {
      best = { amt: a.amt, rang: a.rang, stadt };
    }
  }
  return best;
}

/**
 * Das Amt dieser Person IN dieser Kommune — aber nur bis `maxRang`.
 *
 * Für den Klammerzusatz hinter einem verlinkten Namen im Fließtext: dort ist
 * „(Bürgermeisterin)" die Angabe, die weiterhilft, während
 * „(Ausschussvorsitzender)" ohne den Ausschussnamen nichts sagt.
 */
export function amtFuerStadt(
  e: PersonIndexEntry,
  stadt: string,
  maxRang: number,
): string | null {
  const a = e.aemter_je_kommune?.[stadt];
  return a && a.rang <= maxRang ? a.amt : null;
}

// Alle Felder, über die gesucht wird (Name inkl. Titel, Fraktion, Partei,
// Kommune, Mitgliedsgemeinde, Amt). Das Amt gehört dazu, weil
// „Bürgermeisterin" ein naheliegender Suchbegriff ist, wenn man den Namen
// gerade nicht parat hat; die Gemeinde, weil bei einem Amtsportal in `kommunen`
// nur „Amt Beispielheide" steht — wer für Beispielsand zuständig ist, tippt „Beispielsand".
function haystacks(e: PersonIndexEntry): string[] {
  return [
    anzeigeName(e),
    ...e.fraktionen,
    ...(e.parteien ?? []),
    ...e.kommunen,
    ...(e.gemeinden ?? []),
    ...Object.values(e.aemter_je_kommune ?? {}).map((a) => a.amt),
  ];
}

/**
 * Trifft die Eingabe diesen Eintrag? JEDES Wort der Eingabe muss in
 * irgendeinem Feld sitzen.
 *
 * Wortweise statt als ein Teilstring, weil „Dr. Tammen" sonst ins Leere
 * liefe: der volle Name lautet „Dr. h. c. Lene Tammen", und niemand tippt
 * einen Ehrentitel vollständig ab. Nebeneffekt, der genauso gewollt ist:
 * „Weber CDU" findet die Person über zwei Felder hinweg.
 */
function trifft(e: PersonIndexEntry, query: string): boolean {
  const felder = haystacks(e);
  return query
    .trim()
    .split(/\s+/)
    .every((wort) => felder.some((h) => tolerantIncludes(h, wort)));
}

// Filtert den Personen-Index nach der Freitext-Query (clientseitige Suche).
// Matcht in Name (inkl. Titel), Fraktion(en), Partei(en) und Kommune(n),
// case-insensitive und umlaut-tolerant. Leere/whitespace-Query -> [] (die Seite
// zeigt bewusst erst bei Eingabe Treffer, statt initial die ganze Liste zu
// rendern). Reihenfolge bleibt.
export function searchPersonIndex(index: PersonIndexEntry[], query: string): PersonIndexEntry[] {
  const q = query.trim();
  if (!q) return [];
  return index.filter((e) => trifft(e, q));
}

/**
 * Die kurze Zeile unter dem Namen in der Mandatstraeger-Liste.
 *
 * Fraktion und Partei sind nicht dasselbe: "ohne Fraktion" ist in manchen Räten
 * eine echte Organisation, und ein Einzelvertreter saß dort ohne jeden Hinweis
 * darauf, fuer wen er im Rat sitzt. Die Partei steht deshalb in Klammern
 * dahinter — aber nur, wenn der Index sie ueberhaupt fuehrt (sie faellt weg,
 * sobald die Fraktionsangabe sie schon nennt, s. s3personen._parteien).
 */
export function fraktionsZeile(
  fraktionen: readonly string[],
  parteien: readonly string[] | undefined,
): string {
  const frak = fraktionen[0] ?? "";
  const partei = (parteien ?? [])[0] ?? "";
  if (frak && partei) return `${frak} (${partei})`;
  return frak || partei;
}

/**
 * Die Kommunen, fuer die das Dossier die fehlende Fraktion erklaeren muss.
 *
 * Nimmt bewusst nur das Feld aus dem Profil und leitet nichts ab: Ein Profil
 * ohne Fraktion ist der Normalfall (Buergermeister, beratende Mitglieder,
 * Ortsratsmitglieder). Nur die Quelle weiss, ob ihr RIS die Angabe ueberhaupt
 * fuehrt. Fehlt das Feld (alter GCS-Stand), erscheint kein Hinweis.
 */
export function fraktionsHinweisKommunen(
  profil: Pick<PersonProfil, "kommunen_ohne_fraktionen"> & Partial<PersonProfil>,
): string[] {
  return profil.kommunen_ohne_fraktionen ?? [];
}

// Fuer die kompakte "behandelt"-Sektion: nach Datum absteigend (null ans Ende),
// auf `limit` gekappt. Mutiert die Eingabe nicht (kopiert vor dem Sortieren).
export function sortBehandelt(
  list: PersonBehandelteVorlage[],
  limit: number
): PersonBehandelteVorlage[] {
  return [...list]
    .sort((a, b) => {
      if (a.datum === b.datum) return 0;
      if (!a.datum) return 1; // null ans Ende
      if (!b.datum) return -1;
      return a.datum < b.datum ? 1 : -1; // absteigend
    })
    .slice(0, limit);
}

/**
 * Die Personenliste des Mandatsträger-Bereichs.
 *
 * Unterschied zu `searchPersonIndex`: Ohne Suchbegriff liefert die hier ALLE
 * Personen statt keiner. Das ist kein Detail, sondern der Kern der Ansicht —
 * die alte Seite bestand aus einem leeren Suchfeld und zeigte erst nach dem
 * Tippen etwas. Wer nicht weiß, wie jemand heißt, kam damit nicht weiter.
 *
 * `gebiet` ist dieselbe Auswahl wie im Explorer und auf der Heute-Ansicht
 * (s. lib/gebiet) — eine Person bleibt sichtbar, solange sie in mindestens
 * einer Kommune des Gebiets ein Mandat hat. `null` heißt „nie gewählt" und
 * lässt alles durch; `undefined` heißt „Gebiet hier nicht anwenden".
 *
 * **Achtung Namensraum:** Der Personen-Index führt Kommunen als reine NAMEN
 * ("Stadt Eichendorf"), das Gebiet dagegen als Facetten ("Samtgemeinde Lindental").
 * Deshalb läuft jeder Name erst durch `stadtFacetForName`/`memberFacetForName`.
 * Ohne diesen Schritt sähe man mit der Samtgemeinde Lindental im Gebiet keinen
 * einzigen Mandatsträger aus Stadt Eichendorf — und zwar ohne jede Fehlermeldung.
 *
 * `mitEhemaligen` ist **standardmäßig aus**: Ein Portal mit langer Historie liefert
 * die Mitgliedschaften weit zurück, dort hat die Mehrheit der
 * Einträge keine laufende Mitgliedschaft mehr. Ungetrennt standen sie
 * ununterscheidbar neben den amtierenden, dieselbe Bürgermeisterin zweimal,
 * eine Ratsfrau dreimal. Wer
 * jemanden sucht, meint fast immer den heutigen Rat; die Historie steht im
 * Dossier und ist über den Schalter erreichbar.
 */
export function personenListe(
  index: PersonIndexEntry[],
  {
    query = "",
    gebiet,
    region,
    nurMitFoto = false,
    mitEhemaligen = false,
  }: {
    query?: string;
    gebiet?: Gebiet;
    /**
     * Das aktive GEBIET des Umschalters. Es wirkt UNABHÄNGIG von `gebiet`:
     * Die Pille „Alle Kommunen" hebt die persönliche Auswahl auf, darf aber
     * nicht die Gebietsgrenze mit aufheben — sonst stünden Nordfriesen in der
     * Liste eines Osnabrücker Redakteurs.
     */
    region?: GebietKey;
    nurMitFoto?: boolean;
    mitEhemaligen?: boolean;
  }
): PersonIndexEntry[] {
  const q = query.trim();
  const gefiltert = index.filter((e) => {
    if (!mitEhemaligen && !inStandardliste(e)) return false;
    if (nurMitFoto && !e.hat_foto) return false;
    if (region !== undefined) {
      // Namensraum-Falle: der Personen-Index führt reine Kommunennamen
      // ("Stadt Eichendorf"), die Gebietszuordnung Top-Facetten
      // ("Samtgemeinde Lindental").
      const imGebiet = e.kommunen.some(
        (k) => gebietFuerFacette(stadtFacetForName(k)) === region
      );
      if (!imGebiet) return false;
    }
    if (gebiet !== undefined && gebiet !== null) {
      const imGebiet =
        e.kommunen.some((k) =>
          istImGebietAuswahl(stadtFacetForName(k), memberFacetForName(k), gebiet)
        ) ||
        // Die Gemeinde kommt aus den Gremien der Person und IST bereits die
        // Mitglieds-Facette („Gemeinde Beispielsand") — sie braucht die Ableitung
        // aus einem Kommunennamen nicht. Zusätzlich, nie stattdessen: wer das
        // ganze Amt gewählt hat, trifft schon oben.
        (e.gemeinden ?? []).some((g) => istImGebietAuswahl("", g, gebiet));
      if (!imGebiet) return false;
    }
    if (!q) return true;
    return trifft(e, q);
  });
  return gefiltert.sort((a, b) => nachname(a.name).localeCompare(nachname(b.name), "de"));
}

/**
 * Der Ort in der Unterzeile einer Listenzeile.
 *
 * Für einen Redakteur, der Beispielsand betreut, ist „Gemeinde Beispielsand" die
 * nützlichere Angabe als „Amt Beispielheide". Eindeutig ist sie aber nur bei
 * GENAU EINER Gemeinde; bei mehreren wäre eine davon eine falsche
 * Tatsachenbehauptung und beide nebeneinander zu lang für die Zeile. Dann
 * gewinnt das Amt — die Aussage, die für alle stimmt. Die einzelnen Gemeinden
 * stehen im Dossier an den Gremien.
 */
export function ortszeile(e: PersonIndexEntry): string {
  // Das Amt ist keine Gemeinde. Vier der acht Portale setzen `kommune` auch an
  // ihren AMTS-Gremien (Amtsausschuss, Schulverband), sodass der Amtsname in
  // `gemeinden` mitläuft; zählte er mit, verdeckte er bei 145 Personen ihre
  // einzige echte Gemeinde (gemessen 2026-08-26).
  const g = (e.gemeinden ?? []).filter((x) => !e.kommunen.includes(x));
  if (g.length === 1) return g[0];
  return e.kommunen[0] ?? "";
}

/**
 * Zusatz, der zwei sonst identische Zeilen auseinanderhält.
 *
 * Zwei Einträge gleichen Namens in derselben Kommune sind in der Liste optisch
 * nicht zu unterscheiden (Name, Fraktion, Kommune stehen bei beiden gleich) —
 * ein Klick ist dann Raten. Der Index kennt als Merkmal die Zahl der laufenden
 * Gremien; sie steht nur bei den betroffenen Zeilen und nur dann, wenn sie
 * wirklich unterscheidet. Zwei gleiche Zahlen helfen niemandem, und ein
 * Alt-Index ohne das Feld soll nicht „0 Gremien" behaupten.
 */
export function unterscheidungen(liste: PersonIndexEntry[]): Map<string, string> {
  const gruppen = new Map<string, PersonIndexEntry[]>();
  for (const e of liste) {
    const key = `${anzeigeName(e)}|${e.kommunen[0] ?? ""}`;
    const g = gruppen.get(key);
    if (g) g.push(e);
    else gruppen.set(key, [e]);
  }
  const out = new Map<string, string>();
  for (const gruppe of gruppen.values()) {
    if (gruppe.length < 2) continue;
    const werte = gruppe.map((e) => e.gremien);
    if (werte.some((v) => typeof v !== "number")) continue;
    if (new Set(werte).size < 2) continue;
    for (const e of gruppe) {
      out.set(e.canonical_id, `${e.gremien} ${e.gremien === 1 ? "Gremium" : "Gremien"}`);
    }
  }
  return out;
}

// Sortiert wird nach dem Nachnamen — eine Redaktion sucht „Meyer", nicht
// „Andrea". Bei gleichem Nachnamen entscheidet der volle Name.
function nachname(name: string): string {
  const teile = name.trim().split(/\s+/);
  return teile.length > 1 ? `${teile[teile.length - 1]} ${name}` : name;
}
