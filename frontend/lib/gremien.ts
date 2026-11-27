// Reine Hilfsfunktionen rund um die Gremien-Stammdaten (data/gremien.json).
// Bewusst OHNE Server-/SDK-Importe, damit sie isoliert testbar sind. Den
// S3-Fetch macht lib/gremien-data.ts.
//
// **Dieses Modul bleibt IMPORT-FREI.** `scripts/gremien-abdeckung.mjs` lädt es
// per `node --experimental-strip-types`, und Nodes ESM-Auflösung kennt keine
// endungslosen TypeScript-Importe — ein einziger `import` hier lässt das
// Messwerkzeug mit ERR_MODULE_NOT_FOUND sterben (einmal passiert, 2026-08-27).
// Was Abhängigkeiten braucht, gehört in ein Nachbarmodul, z.B.
// `lib/gremien-besetzung.ts`.


export type Mitglied = {
  name: string;
  fraktion: string | null;
  rolle: string | null;
  // Referenz auf die kanonische Person (person_merge). Optional, weil aeltere
  // gremien.json-Staende (vor dem Personen-Feature) das Feld nicht tragen.
  person_ref?: string | null;
  // Partei — nur gesetzt, wenn die Fraktionsangabe sie nicht ohnehin nennt
  // ("fraktionslos" + Partei). Die Regel liegt in Python (s3gremien._partei_zusatz,
  // Zwilling von s3personen._parteien); die Ansicht rendert nur, was da ist.
  // Optional, weil aeltere gremien.json-Staende das Feld nicht tragen.
  partei?: string | null;
};

export type Gremium = {
  id: string;
  name: string;
  art: string | null;
  detail_url: string | null;
  vorsitz: string | null;
  mitglieder: Mitglied[];
  fraktionen: Record<string, number>;
  // Aufgeloest = das Gremium hatte Mitglieder, alle Mitgliedschaften sind
  // beendet (Ausschuesse/Fraktionen frueherer Wahlperioden). Optional und
  // bewusst NICHT aus `mitglieder.length === 0` ableitbar: Fachbereiche
  // eines OParl-Portals und Bürgerforen führen an der Quelle
  // ueberhaupt keine Mitglieder und laufen trotzdem (s3gremien).
  aufgeloest?: boolean;
  // Fuehrt das RIS dieser Kommune ueberhaupt Fraktionen? Nur im Ausnahmefall
  // gesetzt (`false`, Hilter a.T.W.). Optional, weil aeltere gremien.json-
  // Staende das Feld nicht tragen. Quelle: adapter_session.CITIES ->
  // scrape_stammdaten.weist_fraktionen_aus -> s3gremien.
  fraktionen_im_ris?: boolean;
  // Der Monat, ab dem mindestens die Haelfte der heutigen Mitglieder dem
  // Gremium angehoert (Median der Eintritte, s3gremien._besetzung_seit).
  // Optional: der GCS-Index bekommt das Feld erst mit dem naechsten Lauf des
  // woechentlichen Personen-Jobs, und undatierte Quellen (SOMACOS)
  // liefern es nie. Fehlt es, schweigt `besetzungHinweis`.
  besetzung_seit?: string;
  // Die Mitgliedsgemeinde eines AMTSPORTALS ("Gemeinde Beispielsand"). Nur dort
  // gesetzt: die 27 Ein-Kommune-Portale haetten hier nichts zu sagen, und
  // gremien.json geht komplett an jeden Client. Zeichengleich mit
  // Sitzung.kommune — beide Seiten leiten sie in Python aus derselben
  // Funktion ab (s3gremien / s3sitzungen), damit der Join hier greift.
  kommune?: string | null;
};

// Index pro Kommune-Slug (so wie data/gremien.json aufgebaut ist).
export type GremienIndex = Record<string, Gremium[]>;

export function normalizeGremiumName(name: string): string {
  return (
    name
      .toLowerCase()
      // Ein alleinstehendes "&" faellt weg: Glandorfs Sitzungskalender laesst
      // es aus ("Kultur-, Sport-  Sozialausschuss"), die Stammdaten fuehren es
      // ("Kultur-, Sport- & Sozialausschuss"). Beide Seiten laufen durch
      // dieselbe Normalform, der Vergleich bleibt also symmetrisch. Ein "&"
      // MITTEN im Wort ("GmbH & Co. KG" bleibt hier erhalten, weil es von
      // Leerzeichen umgeben ist und nur entfernt, nicht ersetzt wird — die
      // uebrigen Woerter unterscheiden die Gremien weiterhin).
      .replace(/\s+&\s+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
  );
}

// Ist das Gremium aufgeloest? Liest allein das Kennzeichen aus dem Index —
// eine leere Mitgliederliste ist KEIN Beleg dafuer (s. Gremium.aufgeloest).
export function istAufgeloest(g: Gremium): boolean {
  return g.aufgeloest === true;
}

// Fuehrt das RIS dieser Kommune ueberhaupt keine Fraktionen? Liest allein das
// Kennzeichen aus dem Index. Eine leere `fraktionen`-Zaehlung ist KEIN Beleg:
// Ortsraete, Beiraete und beratende Mitglieder haben auch in Fraktions-Kommunen
// zu Recht keine. Nur die Quelle weiss, ob sie die Angabe gar nicht fuehrt.
export function fuehrtKeineFraktionen(g: Gremium): boolean {
  return g.fraktionen_im_ris === false;
}


// Alle Gremien eines normalisierten Namens, fuer das Aufloesen der
// (Freitext-)Beratungsfolge auf die kanonischen Stammdaten.
//
// WARUM eine LISTE und nicht ein Gewinner je Name: in einem Amtsportal ist der
// Gremiumsname nicht eindeutig. Ein Amt führt die meisten seiner Gremien unter
// einem mehrfach vergebenen Namen (je Mitgliedsgemeinde eine "Gemeindevertretung"
// und ein "Rechnungsprüfungsausschuss"), andere Ämter immerhin einen Teil. Wer hier vorab einen Gewinner kuert, zeigt auf der
// Sitzungsseite die Mitglieder einer FREMDEN Gemeinde — nicht etwa gar keine.
// Entschieden wird deshalb erst in `waehleGremium`, das die Kommune kennt.
export type GremiumLookup = Map<string, Gremium[]>;

export function buildGremiumLookup(gremien: Gremium[]): GremiumLookup {
  const map: GremiumLookup = new Map();
  for (const g of gremien) {
    const key = normalizeGremiumName(g.name);
    const liste = map.get(key);
    if (liste) liste.push(g);
    else map.set(key, [g]);
  }
  return map;
}

function gleicheKommune(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

// Ein besetztes Gremium schlaegt eine leere Huelse: ein Portal führt dieselbe
// Fraktion zweimal, ein anderes den "Feuerwehrausschuss" je Wahlperiode. Ohne die
// Regel entschiede die Reihenfolge im Index, ob das Popover Mitglieder zeigt.
function besetztZuerst(kandidaten: Gremium[]): Gremium {
  return kandidaten.find((g) => g.mitglieder.length > 0) ?? kandidaten[0];
}

/**
 * Welches der gleichnamigen Gremien ist gemeint? `null` = keines sicher.
 *
 * Die Regel ist die des ganzen Projekts: bei Mehrdeutigkeit KEIN Treffer. Eine
 * falsche Besetzung ist schlimmer als gar keine — sie sieht richtig aus.
 *
 * - Ein einziger Kandidat: er gewinnt. Abgelehnt wird er nur, wenn BEIDE Seiten
 *   eine Kommune nennen und sie sich widersprechen (sonst zeigte eine Sitzung
 *   aus Gemeinde A die Besetzung des gleichnamigen Gremiums aus Gemeinde B,
 *   nur weil A's Gremium in den Stammdaten fehlt).
 * - Mehrere Kandidaten OHNE Kommune: das Ein-Kommune-Portal von frueher, dort
 *   entscheidet weiter die Besetzung.
 * - Mehrere Kandidaten MIT Kommune: es zaehlt allein die Kommune. Nennt die
 *   Sitzung keine, bleibt es beim Nicht-Treffer.
 */
export function waehleGremium(
  kandidaten: Gremium[],
  kommune?: string | null,
): Gremium | null {
  if (kandidaten.length === 0) return null;
  if (kandidaten.length === 1) {
    const g = kandidaten[0];
    if (g.kommune && kommune && !gleicheKommune(g.kommune, kommune)) return null;
    return g;
  }
  const mitKommune = kandidaten.filter((g) => !!g.kommune);
  if (mitKommune.length === 0) return besetztZuerst(kandidaten);
  if (!kommune) return null;
  const treffer = mitKommune.filter((g) => gleicheKommune(g.kommune!, kommune));
  if (treffer.length === 0) return null;
  return besetztZuerst(treffer);
}

/**
 * Genitiv-Varianten einer Wortfolge — je Wort auf -es/-s eine gekuerzte Form.
 *
 * Welches Wort den Genitiv traegt, steht nicht fest: bei "Schul- und
 * Sportausschusses" ist es das dritte. Deshalb bekommt JEDES passende Wort
 * seine Variante, und der Index entscheidet — "Rate" oder "de" stehen dort
 * nie und fallen von selbst durch. Erfunden wird nichts, nur weggenommen:
 * ein an der Quelle FEHLENDES "s" ("Aufsichtrates") bleibt zu Recht ungemappt.
 */
function ohneGenitiv(text: string): string[] {
  const formen: string[] = [];
  const woerter = text.split(" ");
  for (let i = 0; i < woerter.length; i++) {
    for (const endung of ["es", "s"]) {
      const w = woerter[i];
      if (!w.endsWith(endung) || w.length - endung.length < 3) continue;
      const variante = [...woerter];
      variante[i] = w.slice(0, -endung.length);
      formen.push(variante.join(" "));
    }
  }
  return formen;
}

/**
 * Schreibweisen desselben Gremiums, in der Reihenfolge, in der sie probiert
 * werden. Der erste Kandidat ist immer der unveraenderte Name — eine Regel
 * greift nur als RUECKFALL, wenn der Index den Namen nicht ohnehin so fuehrt.
 *
 * WARUM ueberhaupt: der Sitzungskalender und die Gremien-Stammdaten kommen aus
 * verschiedenen Masken desselben RIS und schreiben denselben Namen anders. Ein
 * exakter Vergleich fand rund vier Fünftel der Sitzungen; ein Portal lag bei
 * null, weil sein RIS den Sitzungszähler anhängt.
 *
 * Jeder Kandidat wird gegen den Index geprueft — eine Regel, die daneben
 * greift, findet schlicht nichts. Deshalb ist Raten hier ungefaehrlich, und
 * deshalb steht KEINE unscharfe Suche darin: sie fiele auf ein anderes,
 * echtes Gremium.
 */
export function gremiumKandidaten(name: string): string[] {
  const kandidaten: string[] = [];
  const merke = (n: string) => {
    const k = normalizeGremiumName(n);
    if (k && !kandidaten.includes(k)) kandidaten.push(k);
  };

  merke(name);

  // Sitzungszaehler am Ende: "Schul- und Kulturausschuss, 4/2026".
  const ohneZaehler = name.replace(/,?\s+\d{1,2}\/\d{4}$/, "");
  if (ohneZaehler !== name) merke(ohneZaehler);

  // Klammerzusatz am Ende: "(39)", "(Konstit. Sitzung)". NACH dem
  // unveraenderten Namen, damit ein Gremium, das die Klammer wirklich fuehrt
  // ("Fachbereich Finanzen (alt)"), nicht von seiner eigenen Kurzform
  // verdraengt wird.
  const ohneKlammer = ohneZaehler.replace(/\s*\([^)]*\)$/, "");
  if (ohneKlammer !== ohneZaehler) merke(ohneKlammer);

  // Praefix "Sitzung des/der ..." (OParl/cc-eGov, ALLRIS): der Sitzungstitel
  // nennt das Gremium im Genitiv, die Stammdaten im Nominativ.
  const ohnePraefix = ohneKlammer
    .replace(/^\s*sitzung\s+(?:des|der)\s+/i, "")
    .replace(/^\s*sitzung\s+/i, "");
  if (ohnePraefix === ohneKlammer) return kandidaten;
  merke(ohnePraefix);

  for (const form of ohneGenitiv(ohnePraefix)) merke(form);

  // Traegerumstellung: der Sitzungstitel sagt "Verwaltungsrat DER Sparkasse",
  // der Index fuehrt "Sparkasse Osnabrück - Verwaltungsrat" (bei manchen ohne
  // Bindestrich: "Verwaltungsrat MaßArbeit kAöR"). Betrifft die externen
  // Gremien des Landkreises. Erst hier, damit ein direkter Treffer vorgeht.
  for (const form of [ohnePraefix, ...ohneGenitiv(ohnePraefix)]) {
    const m = form.match(/^(\S+) (?:der|des) (.*)$/);
    if (!m) continue;
    const [, amt, traeger] = m;
    for (const t of [traeger, ...ohneGenitiv(traeger)]) {
      merke(`${t} - ${amt}`);
      merke(`${amt} ${t}`);
    }
  }

  return kandidaten;
}

export function matchGremium(
  lookup: GremiumLookup,
  gremiumName: string | null | undefined,
  kommune?: string | null,
): Gremium | null {
  if (!gremiumName) return null;
  for (const k of gremiumKandidaten(gremiumName)) {
    const treffer = waehleGremium(lookup.get(k) ?? [], kommune);
    if (treffer) return treffer;
    // Kein `return null` hier: verwirft die Kommune diese Schreibvariante,
    // darf die naechste es noch versuchen. Jeder Kandidat wird ohnehin gegen
    // die Kommune geprueft, ein Weitersuchen kann also nur finden, was passt.
  }
  return null;
}

// Fraktionsverteilung als Liste [Name, Anzahl], groesste zuerst (Gleichstand
// alphabetisch). Fuer den Gremien-Steckbrief und die Popover-Kopfzeile.
export function fraktionEntries(g: Gremium): [string, number][] {
  return Object.entries(g.fraktionen).sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0])
  );
}

// Laeuft eine Vorlage (ueber ihre Beratungsfolge) durch dieses Gremium? Basis
// fuer den kanonischen Gremien-Filter (Option 2).
export function beratungenIncludeGremium(
  beratungGremiumNames: (string | null | undefined)[],
  gremium: Gremium
): boolean {
  const target = normalizeGremiumName(gremium.name);
  return beratungGremiumNames.some(
    (n) => !!n && normalizeGremiumName(n) === target
  );
}

// Zaehlt je Gremium (normalisierter Name), durch wie viele Vorlagen es laeuft.
// Eingabe: pro Vorlage die Liste ihrer Beratungsfolge-Gremiennamen. Eine Vorlage
// wird je Gremium nur einmal gezaehlt. Fuer den Filter "nur Gremien mit Treffern".
export function countVorlagenPerGremium(
  perVorlageGremiumNames: (string | null | undefined)[][]
): Map<string, number> {
  const counts = new Map<string, number>();
  for (const names of perVorlageGremiumNames) {
    const distinct = new Set<string>();
    for (const n of names) {
      if (n) distinct.add(normalizeGremiumName(n));
    }
    for (const key of distinct) {
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
  }
  return counts;
}

export type FraktionsGruppe = { fraktion: string | null; mitglieder: Mitglied[] };

// Fraktionsangaben, die in Wahrheit "keine Fraktion" bedeuten. Manche Portale
// führen beides nebeneinander — bei einem Teil der Mitglieder steht das Wort
// woertlich in der Spalte, beim Rest gar nichts. Ohne Zusammenfassung stehen
// zwei gleich beschriftete Ueberschriften direkt untereinander.
const OHNE_FRAKTION = new Set(["ohne fraktion", "fraktionslos"]);

function istOhneFraktion(fraktion: string | null | undefined): boolean {
  return !fraktion || OHNE_FRAKTION.has(fraktion.trim().toLowerCase());
}

// Mitglieder nach Fraktion gruppiert (Reihenfolge des ersten Auftretens je
// Fraktion erhalten); Mitglieder ohne Fraktion kommen ans Ende.
export function groupMitgliederByFraktion(g: Gremium): FraktionsGruppe[] {
  const groups: FraktionsGruppe[] = [];
  const byKey = new Map<string, FraktionsGruppe>();
  let ohne: FraktionsGruppe | null = null;
  for (const m of g.mitglieder) {
    if (m.fraktion && !istOhneFraktion(m.fraktion)) {
      let grp = byKey.get(m.fraktion);
      if (!grp) {
        grp = { fraktion: m.fraktion, mitglieder: [] };
        byKey.set(m.fraktion, grp);
        groups.push(grp);
      }
      grp.mitglieder.push(m);
    } else {
      if (!ohne) ohne = { fraktion: null, mitglieder: [] };
      ohne.mitglieder.push(m);
    }
  }
  return ohne ? [...groups, ohne] : groups;
}

/**
 * So viele Mitglieder zeigt die Seitenspalte, bevor der Aufklapp-Knopf kommt.
 *
 * Die Seitenspalte erbt vom globalen `aside` eine feste Viewport-Hoehe mit
 * `overflow-y:auto`. Beim Rat einer großen Stadt sind davon
 * nur wenige Zeilen sichtbar, der Rest steckt hinter einem Innen-Scroll ohne sichtbaren
 * Balken — die Liste sieht aus, als waere sie zu Ende. Gut ein Drittel der Sitzungen
 * führt mehr als 12 Mitglieder. Der Deckel haelt die Spalte kurz genug, dass
 * gar nichts erst abgeschnitten wird, und der Knopf sagt, wie viele fehlen.
 */
export const MITGLIEDER_DECKEL = 12;

/**
 * Der sichtbare Ausschnitt der Fraktionsgruppen und die Zahl dahinter.
 *
 * Gezaehlt werden MITGLIEDER, nicht Gruppen: der Deckel soll die Hoehe der
 * Spalte begrenzen, und die haengt an den Zeilen. Eine Gruppe, von der keine
 * Zeile mehr in den Deckel passt, faellt ganz weg statt als leere Ueberschrift
 * stehenzubleiben.
 *
 * `versteckt` bleibt auch im aufgeklappten Zustand gefuellt — der Knopf muss
 * sagen koennen, wie viele wieder verschwinden (Muster `heute.ausschnitt`).
 */
export function mitgliederAusschnitt(
  gruppen: readonly FraktionsGruppe[],
  offen: boolean,
  deckel: number = MITGLIEDER_DECKEL,
): { gruppen: FraktionsGruppe[]; versteckt: number } {
  const gesamt = gruppen.reduce((n, g) => n + g.mitglieder.length, 0);
  const versteckt = Math.max(0, gesamt - deckel);
  if (offen || versteckt === 0) return { gruppen: [...gruppen], versteckt };

  const sichtbar: FraktionsGruppe[] = [];
  let rest = deckel;
  for (const g of gruppen) {
    if (rest <= 0) break;
    sichtbar.push({ ...g, mitglieder: g.mitglieder.slice(0, rest) });
    rest -= g.mitglieder.length;
  }
  return { gruppen: sichtbar, versteckt };
}

/**
 * Foto-URLs der Mitglieder eines Gremiums, verbunden ueber `person_ref`.
 *
 * WARUM eine eigene Verbindung: `gremien.json` fuehrt je Mitglied nur Name,
 * Fraktion und Rolle (s3gremien.build_for_slug) — das Foto haengt am
 * kanonischen Personen-Eintrag in `personen-index.json`. Ohne diesen Schnitt
 * zeigte die Seitenspalte der Sitzungsseite auch dann Initialen, wenn das
 * Dossier derselben Person ein Bild hat.
 *
 * Geschnitten wird SERVERSEITIG (Muster `personen-stamm.stammAusIndex`): der
 * Index hat 1.668 Eintraege und geht nie in den Browser, in die Seite wandern
 * nur die Fotos dieses einen Gremiums.
 *
 * Ein Mitglied ohne `person_ref` (regisafe liefert Zeilen ohne
 * Personen-Link) bleibt bei den Initialen — geraten wird nichts.
 */
export function fotosFuerMitglieder(
  mitglieder: readonly Mitglied[],
  index: readonly { canonical_id: string; foto?: string | null }[],
): Record<string, string> {
  const gesucht = new Set(
    mitglieder.map((m) => m.person_ref).filter((ref): ref is string => !!ref),
  );
  const karte: Record<string, string> = {};
  if (gesucht.size === 0) return karte;
  for (const e of index) {
    if (!gesucht.has(e.canonical_id) || !e.foto) continue;
    karte[e.canonical_id] = e.foto;
  }
  return karte;
}
