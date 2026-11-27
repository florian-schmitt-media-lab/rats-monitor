// Die GEBIETE des Ratsmonitors und ihre Regionen.
//
// Zwei Ebenen, die leicht durcheinandergehen:
//
//   GEBIET  — die Landkarte, auf der jemand arbeitet: genau eines der
//             Gebiete in `GEBIETE` (`GebietKey`). Exklusiv: es gibt
//             keinen Lokalredakteur, der zugleich den Landkreis Osnabrück und
//             Friesland betreut, also zeigt der Ratsmonitor auch nie beides. Das aktive
//             Gebiet steht im Profil (`preferences.region`).
//   REGION  — die Gliederung INNERHALB eines Gebiets („Wittlager Land",
//             „Amtsfreie Städte"), rein für die Auswahl-Kacheln.
//
// Welche Kommune zu welchem Gebiet gehört, ist redaktionelles Wissen
// (`GEBIET_FACETTEN`, s. dort). Ob ein Gebiet „erfasst" oder „geplant" ist,
// entscheiden dagegen allein die DATEN: liefert es Kommunen im Facettenstand
// von `explorer.json`, treten sie an die Stelle seiner Platzhalter-Registry
// (`gebietsReiter`). Ein Anschluss ist damit ein Pipeline-Ereignis, keine
// Code-Änderung.

export type PlatzhalterKommune = {
  name: string;
  /**
   * Öffentliche RIS-Adresse der Kommune (nur Beleg, im UI nicht verlinkt).
   *
   * Optional, weil ein Gebiet erst als Namensliste feststeht und die Portale
   * danach recherchiert werden. Eine geratene Adresse wäre schlimmer als keine:
   * sie sieht aus wie ein Beleg, ist aber keiner, und beim Anschluss der
   * Kommune würde niemand sie noch einmal prüfen.
   */
  ris?: string;
  /** Zweite Zeile, z.B. "Verwaltung: Amtes Landschaft Sylt". */
  hinweis?: string;
};

export type PlatzhalterGruppe = { titel: string; kommunen: PlatzhalterKommune[] };

// ---------------------------------------------------------------------------
// Gebiets-Gruppierung (Seite /gebiet)
// ---------------------------------------------------------------------------
//
// Die Zuordnung Kommune → Region ist REDAKTIONELLES WISSEN, keine Datenableitung:
// „Wittlager Land" und „Altkreis Bersenbrück" stehen in keiner Datenquelle, sie
// sind die Landkarte im Kopf der Lokalredaktion. Deshalb eine feste Liste — und
// ein Test, der sie gegen den echten Facettenstand hält, damit eine neu erfasste
// Kommune nicht still aus der Seite fällt.
//
// Die Einträge sind TOP-FACETTEN im Sinne von `filter-sort.stadtFacet`, nicht
// Anzeige-Namen. Die drei Samtgemeinden bündeln ihre Mitgliedsgemeinden: sie
// sind keine eigenen Kacheln, sondern Unter-Checkboxen.

export type RegionGruppe = { titel: string; kommunen: string[] };

/** Kommunen ohne Regionseintrag landen hier — sichtbar, nicht versteckt. */
export const REGION_WEITERE = "Weitere";

export const REGIONEN: RegionGruppe[] = [
  {
    titel: "Kreis",
    kommunen: ["Landkreis Osnabrück"],
  },
  {
    titel: "Nördlicher Landkreis",
    kommunen: [
      "Samtgemeinde Bersenbrück",
      "Samtgemeinde Fürstenau",
      "Samtgemeinde Neuenkirchen",
      "Bramsche",
      "Belm",
    ],
  },
  {
    titel: "Wittlager Land",
    kommunen: ["Bad Essen", "Bohmte"],
  },
  {
    titel: "Südlicher Landkreis",
    kommunen: [
      "Melle",
      "Georgsmarienhütte",
      "Bad Laer",
      "Bad Rothenfelde",
      "Glandorf",
      "Hilter a.T.W.",
    ],
  },
];

/**
 * Die Schnellauswahl-Chips über dem Kachelraster.
 *
 * „Altkreis Bersenbrück" meint die erfassten Samtgemeinden des historischen
 * Altkreises: Bersenbrück, Fürstenau und Neuenkirchen.
 */
export type SchnellauswahlGruppe = {
  titel: string;
  kommunen: string[] | "alle";
};

/**
 * „Alle" steht bewusst VORNE und ein Gegenstück „Keine" gibt es bewusst NICHT:
 * Ein Gebiet ohne jede Kommune ist kein sinnvolles Ziel eines Ein-Klick-Chips —
 * es leert Einstieg, Explorer und Mandatsträgerliste auf einen Schlag. Der
 * Zustand „bewusst alles abgewählt" (`[]`) bleibt über die Kacheln bzw. „alle
 * abwählen" je Gruppe erreichbar, nur eben nicht versehentlich.
 */
export const SCHNELLAUSWAHL: SchnellauswahlGruppe[] = [
  { titel: "Alle", kommunen: "alle" },
  {
    titel: "Altkreis Bersenbrück",
    kommunen: [
      "Samtgemeinde Bersenbrück",
      "Samtgemeinde Fürstenau",
      "Samtgemeinde Neuenkirchen",
    ],
  },
  { titel: "Wittlager Land", kommunen: ["Bad Essen", "Bohmte"] },
  {
    titel: "Südkreis",
    kommunen: REGIONEN.find((r) => r.titel === "Südlicher Landkreis")!.kommunen,
  },
];

/** Zu welcher Region gehört diese Top-Facette? Unbekannte landen unter „Weitere". */
/**
 * Die Region einer Kommune — oder „Weitere", wenn keine sie führt.
 *
 * Kein Aufrufer in der Oberfläche, und das ist Absicht: Die Gruppierung macht
 * `gruppiereKommunen` in einem Durchgang. Diese Funktion trägt den
 * Vollständigkeits-Test (`regionen.test.ts`, „ordnet jede erfasste Kommune
 * genau einer Region zu"), der eine vergessene Kommune findet, bevor sie stumm
 * unter „Weitere" landet. Wer sie als tot löscht, nimmt genau diese Prüfung
 * mit.
 */
export function regionFuer(topFacet: string): string {
  return (
    REGIONEN.find((r) => r.kommunen.includes(topFacet))?.titel ?? REGION_WEITERE
  );
}

/**
 * Gruppiert die tatsächlich vorhandenen Kommunen EINES GEBIETS in seine
 * Regionen — in der Reihenfolge von `gruppenFuer`, leere Gruppen fallen weg,
 * Unzugeordnetes kommt als letzte Gruppe „Weitere" dazu. Genau so erscheint
 * eine frisch erfasste Kommune sichtbar auf der Seite, statt still zu fehlen.
 *
 * Kommunen aus einem ANDEREN Gebiet fallen vorher heraus (`facettenImGebiet`),
 * nicht etwa unter „Weitere": sonst stünde Melle im Panel von
 * Schleswig-Holstein und die Trennung wäre schon in der Auswahl gebrochen.
 */
export function gruppiereKommunen(
  topFacetten: readonly string[],
  gebiet: GebietKey = STANDARD_GEBIET
): RegionGruppe[] {
  const eigene = facettenImGebiet(topFacetten, gebiet);
  const vorhanden = new Set(eigene);
  const gruppen: RegionGruppe[] = [];
  const zugeordnet = new Set<string>();

  for (const region of gruppenFuer(gebiet)) {
    const kommunen = region.kommunen.filter((k) => vorhanden.has(k));
    for (const k of kommunen) zugeordnet.add(k);
    if (kommunen.length > 0) gruppen.push({ titel: region.titel, kommunen });
  }

  const weitere = eigene.filter((k) => !zugeordnet.has(k));
  if (weitere.length > 0) gruppen.push({ titel: REGION_WEITERE, kommunen: [...weitere] });
  return gruppen;
}

/**
 * Der Kreis Nordfriesland (erfasst: Sylt): Namensliste UND Platzhalter in einem.
 *
 * Zwei Rollen, und beide hängen an denselben Namen: Solange keine Kommune im
 * Facettenstand steht, zeigt `gebietsReiter` diese Liste ausgegraut an
 * („geplant"). Sobald die Pipeline liefert, verschwindet die Platzhalter-Rolle
 * von selbst und dieselben Namen dienen nur noch als Gebietszuordnung
 * (`GEBIET_FACETTEN`) — dann greift derselbe Code wie für Osnabrück.
 *
 * Deshalb MÜSSEN die Namen den Top-Facetten aus `explorer.json` entsprechen;
 * ein Test hält sie gegen einen eingefrorenen Stand (`regionen.test.ts`).
 */
export const SH_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Ämter",
    kommunen: [{ name: "Amt Landschaft Sylt", ris: "https://amt-sylt.gremien.info/" }],
  },
  {
    titel: "Amtsfreie Gemeinden",
    kommunen: [{ name: "Gemeinde Sylt", ris: "https://westerland.gremien.info/" }],
  },
];

/**
 * Landkreis Friesland und Stadt Wilhelmshaven — erfasst seit 2026-09-23.
 *
 * Dieselbe Doppelrolle wie `SH_PLATZHALTER`: die Namen sind die Top-Facetten
 * aus `explorer.json` (= `stadt` in `adapter_session.CITIES`, die Mandanten-
 * spalte dieser Portale ist leer) und damit die Gebietszuordnung. Sande und
 * Wangerland führen eigene RIS. Wilhelmshaven ist kreisfrei und gehört nicht
 * zum Landkreis.
 */
export const FRIESLAND_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Gemeinden im Landkreis Friesland",
    kommunen: [
      { name: "Gemeinde Sande", ris: "https://ratsinfo.sande.de/bi/info.asp" },
      { name: "Gemeinde Wangerland", ris: "https://ratsinfo.wangerland.org/bi/info.asp" },
    ],
  },
  {
    titel: "Kreisfreie Stadt",
    kommunen: [
      { name: "Stadt Wilhelmshaven", ris: "https://ratsinformation.wilhelmshaven.de/bi/info.asp" },
    ],
  },
];

/**
 * Emsland und Kreis Pinneberg: je eine Stadt, erfasst seit 2026-09-23.
 *
 * Dieselbe Doppelrolle wie `SH_PLATZHALTER`: die Namen sind die Top-Facetten
 * aus `explorer.json` (= `stadt` der Pipeline-Registries) und damit die
 * Gebietszuordnung.
 */
export const EMSLAND_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Städte",
    kommunen: [{ name: "Stadt Papenburg", ris: "https://papenburg.gremien.info/" }],
  },
];

export const PINNEBERG_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Städte",
    kommunen: [{ name: "Stadt Uetersen", ris: "https://ratsinfo.uetersen.de/" }],
  },
];

/**
 * Kreis Steinburg, erfasst seit 2026-10-01: das Amt Itzehoe-Land. Seine
 * Gemeinden schlüsselt `AMT_SLUGS` (`lib/filter-sort.ts`) aus den Daten auf.
 */
export const STEINBURG_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Ämter",
    kommunen: [
      { name: "Amt Itzehoe-Land", ris: "https://sessionnet.amt-itzehoe-land.de/bi/info.php" },
    ],
  },
];

/**
 * Landkreis Aurich, erfasst seit 2026-10-15: der Kreis, drei Städte (darunter
 * Norderney) und die Gemeinde Dornum.
 */
export const AURICH_PLATZHALTER: PlatzhalterGruppe[] = [
  {
    titel: "Landkreis",
    kommunen: [
      { name: "Landkreis Aurich", ris: "https://session.landkreis-aurich.de/buergerinfo/info.php" },
    ],
  },
  {
    titel: "Städte",
    kommunen: [
      { name: "Stadt Aurich", ris: "https://sessionnet.aurich.de/bi/info.asp" },
      { name: "Stadt Norden", ris: "https://buergerinfo.norden.de/info.asp" },
      { name: "Stadt Norderney", ris: "https://norderney.ris.itebo.de/bi/info.asp" },
    ],
  },
  {
    titel: "Gemeinden",
    kommunen: [
      { name: "Gemeinde Dornum", ris: "https://dornum.gremien.info/" },
    ],
  },
];

// ---------------------------------------------------------------------------
// Die Gebiete des Ratsmonitors (Umschalter im Modal „Mein Gebiet")
// ---------------------------------------------------------------------------
//
// Der Umschalter STELLT UM — er blättert nicht bloß. Ein Klick auf ein
// ERFASSTES Gebiet macht es zum eigenen: die Kommunen-Auswahl beginnt dort von
// vorn (alle Kommunen des neuen Gebiets), und Explorer, Feed, Sitzungen,
// Mandatsträgerliste und Volltextsuche zeigen ab da nichts anderes mehr.
// Bis 2026-08-24 wechselte er nur die sichtbare Liste; das war richtig, solange
// es genau ein erfasstes Gebiet gab.
//
// Ein GEPLANTES Gebiet lässt sich weiterhin nur ansehen. Es zu übernehmen
// hiesse, sich selbst auf eine leere App zu stellen — dort gibt es nichts zu
// holen, deshalb bleibt die Vorschau folgenlos und sagt das auch.
//
// Der Umschalter steht im Modal und NICHT in der Explorer-Seitenleiste: dort
// grenzt man die laufende Suche ein, hier wechselt man die Landkarte. Das
// gehört dorthin, wo man das Gebiet auch ändert.

export type GebietKey =
  | "osnabrueck"
  | "sh"
  | "friesland"
  | "emsland"
  | "pinneberg"
  | "steinburg"
  | "aurich";

/** Alle Gebiete in Anzeige-Reihenfolge. */
export const GEBIETE: readonly GebietKey[] = [
  "osnabrueck",
  "sh",
  "friesland",
  "emsland",
  "pinneberg",
  "steinburg",
  "aurich",
];

/**
 * Das Gebiet, in dem jemand ohne eigene Wahl arbeitet.
 *
 * Bis zur Antwort auf die einmalige Frage gilt der Landkreis Osnabrück. Ein
 * gespeichertes Profil mit einem Gebiet, das es nicht mehr gibt, liest
 * `istGebietKey` als „nie gewählt" (`preferences.region === null`), und damit
 * gilt wieder dieses Gebiet.
 */
export const STANDARD_GEBIET: GebietKey = "osnabrueck";

export function istGebietKey(wert: unknown): wert is GebietKey {
  return typeof wert === "string" && (GEBIETE as readonly string[]).includes(wert);
}

// ---------------------------------------------------------------------------
// Welche Kommune gehört in welches Gebiet?
// ---------------------------------------------------------------------------
//
// Genau wie `REGIONEN` ist das REDAKTIONELLES WISSEN: in keiner Datenquelle
// steht, dass „Amt Landschaft Sylt" nach Nordfriesland gehört und „Melle" nicht. Deshalb
// eine feste Liste — plus ein Test, der sie gegen den echten Facettenstand
// hält.
//
// Zwei Regeln, die man dem Code sonst nicht ansieht:
//
// 1. **Aufgezählt werden nur die NICHT-Standard-Gebiete.** Was in keiner Liste
//    steht, gehört zum Standard-Gebiet. So erscheint eine neu erfasste
//    Osnabrücker Kommune von selbst in Auswahl, Explorer und Feed, statt still
//    aus der Oberfläche zu fallen — dieselbe Zusage, die `gruppiereKommunen`
//    mit „Weitere" gibt. Der Preis: eine neue Kommune eines ANDEREN Gebiets
//    landete zunächst falsch bei Osnabrück. Genau davor steht der Test.
// 2. **Die Namen kommen aus der Platzhalter-Registry**, nicht aus einer
//    zweiten Liste daneben: Registry und Gebietszuordnung müssen dieselben
//    Namen führen, sonst zeigt die eine Kommunen an, die die andere nicht
//    kennt.

const namenAus = (gruppen: PlatzhalterGruppe[]): string[] =>
  gruppen.flatMap((g) => g.kommunen.map((k) => k.name));

export const GEBIET_FACETTEN: Record<GebietKey, readonly string[]> = {
  // Leer mit Absicht: Osnabrück ist das Standard-Gebiet und nimmt alles auf,
  // was keinem anderen zugeordnet ist (s. Regel 1).
  osnabrueck: [],
  sh: namenAus(SH_PLATZHALTER),
  friesland: namenAus(FRIESLAND_PLATZHALTER),
  emsland: namenAus(EMSLAND_PLATZHALTER),
  pinneberg: namenAus(PINNEBERG_PLATZHALTER),
  steinburg: namenAus(STEINBURG_PLATZHALTER),
  aurich: namenAus(AURICH_PLATZHALTER),
};

// Umgekehrte Karte, einmal gebaut. `applyRegion` fragt sie je DATENSATZ —
// im Explorer sind das über 4.000 Aufrufe pro Filterwechsel, und eine lineare
// Suche über die Namenslisten wäre dort spürbar.
const FACETTE_ZU_GEBIET: Map<string, GebietKey> = new Map(
  GEBIETE.filter((k) => k !== STANDARD_GEBIET).flatMap((k) =>
    GEBIET_FACETTEN[k].map((name) => [name, k] as [string, GebietKey])
  )
);

/** In welches Gebiet gehört diese Top-Facette? Unbekanntes → Standard-Gebiet. */
export function gebietFuerFacette(topFacet: string): GebietKey {
  return FACETTE_ZU_GEBIET.get(topFacet) ?? STANDARD_GEBIET;
}

// Die Osnabrücker Facetten stehen in keiner Gebietsliste (Regel 1), aber in
// der redaktionellen Landkarte `REGIONEN`, deren Vollständigkeit ein Test hält.
const OSNABRUECK_FACETTEN = new Set(REGIONEN.flatMap((g) => g.kommunen));

/**
 * Wie `gebietFuerFacette`, aber ohne Auffangbecken: eine unbekannte Facette
 * ergibt `null` statt des Standard-Gebiets. Für Stellen, die aus einer Facette
 * etwas SCHLIESSEN (lib/link-gebiet), wo ein Tippfehler sonst „Osnabrück" hieße.
 */
export function gebietFuerFacetteBekannt(topFacet: string): GebietKey | null {
  return FACETTE_ZU_GEBIET.get(topFacet) ?? (OSNABRUECK_FACETTEN.has(topFacet) ? STANDARD_GEBIET : null);
}

/** Die Top-Facetten eines Bestands, die zu diesem Gebiet gehören (in Reihenfolge). */
export function facettenImGebiet(
  topFacetten: readonly string[],
  gebiet: GebietKey
): string[] {
  return topFacetten.filter((t) => Boolean(t) && gebietFuerFacette(t) === gebiet);
}

/**
 * Filtert Datensätze auf das aktive Gebiet.
 *
 * Bewusst eine EIGENE Stufe neben `applyGebiet` (lib/gebiet.ts) und nicht in
 * die Auswahl-Menge hineingerechnet: „nie gewählt" (`gebiet === null`) heißt
 * „alle Kommunen des Gebiets" und muss eine neu erfasste Kommune mit
 * einschließen. Eine vorab materialisierte Menge könnte das nicht — sie kennt
 * nur die Namen, die beim Schreiben dieser Datei bekannt waren.
 *
 * Fällt nichts weg, kommt die identische Array-Referenz zurück (stabile
 * useMemo-Abhängigkeiten, gleiche Zusage wie `applyGebiet`).
 */
export function applyRegion<T>(
  data: T[],
  gebiet: GebietKey,
  facetOf: (d: T) => string
): T[] {
  // Ein Datensatz OHNE Kommune läuft über dieselbe Regel wie eine unbekannte
  // Kommune und bleibt damit im Standard-Gebiet stehen. Ihn wegzufiltern wäre
  // ein stiller Verlust: heute erscheint er in Explorer und Feed, und die
  // Gebietstrennung soll die Sicht schneiden, nicht den Bestand.
  const gefiltert = data.filter((d) => gebietFuerFacette(facetOf(d)) === gebiet);
  return gefiltert.length === data.length ? data : gefiltert;
}

export type GebietsReiter = {
  key: GebietKey;
  label: string;
  /** Wie viele Einträge das Gebiet zur Auswahl stellt bzw. stellen wird. */
  anzahl: number;
  /**
   * Die Platzhalter-Gruppen — oder `null`, wenn das Gebiet echt erfasst ist und
   * seine Kommunen aus `explorer.json` kommen. `null` ist damit die einzige
   * Stelle, an der „erfasst" und „geplant" auseinandergehalten werden; die
   * Oberfläche leitet die Marke „geplant" daraus ab, statt sie zu doppeln.
   */
  platzhalter: PlatzhalterGruppe[] | null;
};

function platzhalterAnzahl(gruppen: PlatzhalterGruppe[]): number {
  return gruppen.reduce((n, g) => n + g.kommunen.length, 0);
}

/**
 * Die Gliederung eines Gebiets für die Auswahl-Kacheln.
 *
 * Osnabrück hat eine gewachsene redaktionelle Landkarte (`REGIONEN`).
 * Nordfriesland hat sie nicht — dort ist die Verwaltungsgliederung
 * (Ämter / amtsfreie Städte / amtsfreie Gemeinden) die einzige Ordnung, die
 * belegt ist, und sie steht bereits in der Platzhalter-Registry. Sie von dort
 * abzuleiten hält beide Ansichten zusammen; eine zweite, handgepflegte Liste
 * liefe auseinander, sobald eine Kommune umgruppiert wird.
 */
function gruppenAusRegistry(gruppen: PlatzhalterGruppe[]): RegionGruppe[] {
  return gruppen.map((g) => ({
    titel: g.titel,
    kommunen: g.kommunen.map((k) => k.name),
  }));
}

const REGIONEN_JE_GEBIET: Record<GebietKey, RegionGruppe[]> = {
  osnabrueck: REGIONEN,
  sh: gruppenAusRegistry(SH_PLATZHALTER),
  friesland: gruppenAusRegistry(FRIESLAND_PLATZHALTER),
  emsland: gruppenAusRegistry(EMSLAND_PLATZHALTER),
  pinneberg: gruppenAusRegistry(PINNEBERG_PLATZHALTER),
  steinburg: gruppenAusRegistry(STEINBURG_PLATZHALTER),
  aurich: gruppenAusRegistry(AURICH_PLATZHALTER),
};

/** Die Regionen-Gliederung eines Gebiets. */
export function gruppenFuer(gebiet: GebietKey): RegionGruppe[] {
  return REGIONEN_JE_GEBIET[gebiet];
}

/**
 * Die Schnellauswahl-Chips eines Gebiets.
 *
 * Nur Osnabrück hat welche. Welche Nordfriesland-Kommunen redaktionell
 * zusammengehören, weiß hier niemand — geratene Chips wären schlimmer als
 * keine, und jede Gruppe trägt ohnehin ihr eigenes „alle auswählen".
 */
const NUR_ALLE: SchnellauswahlGruppe[] = [{ titel: "Alle", kommunen: "alle" }];

export function schnellauswahlFuer(gebiet: GebietKey): SchnellauswahlGruppe[] {
  return gebiet === "osnabrueck" ? SCHNELLAUSWAHL : NUR_ALLE;
}

/** Anzeigename eines Gebiets — die eine Wahrheit für Reiter, Band und Karte.
 *
 *  `sh` heißt seit der Kartenauswahl (2026-10-12) „Nordfriesland": das Gebiet
 *  umfasst nur den Kreis Nordfriesland, und auf einer Karte, die daneben
 *  Steinburg und Pinneberg (beide ebenfalls Schleswig-Holstein) zeigt, behauptete
 *  „Schleswig-Holstein" ein Gebiet, das es so nicht gibt. Der Schlüssel bleibt
 *  `sh`, er steht in jedem gespeicherten Profil. */
export const GEBIETS_LABEL: Record<GebietKey, string> = {
  osnabrueck: "Landkreis Osnabrück",
  sh: "Nordfriesland",
  friesland: "Friesland/Wilhelmshaven",
  emsland: "Emsland",
  pinneberg: "Kreis Pinneberg",
  steinburg: "Kreis Steinburg",
  aurich: "Landkreis Aurich",
};

/** Kurzname eines Gebiets als Beschriftung auf der Übersichtskarte, wo der
 *  lange Name („Friesland/Wilhelmshaven") nicht in die Fläche passt. */
export const GEBIETS_KURZLABEL: Record<GebietKey, string> = {
  osnabrueck: "Osnabrück",
  sh: "Nordfriesland",
  friesland: "Friesland",
  emsland: "Emsland",
  pinneberg: "Pinneberg",
  steinburg: "Steinburg",
  aurich: "Aurich",
};

/** Die Platzhalter-Registry jedes Nicht-Standard-Gebiets; Anzeige nur, solange es keine Daten hat. */
const PLATZHALTER: Record<GebietKey, PlatzhalterGruppe[]> = {
  osnabrueck: [],
  sh: SH_PLATZHALTER,
  friesland: FRIESLAND_PLATZHALTER,
  emsland: EMSLAND_PLATZHALTER,
  pinneberg: PINNEBERG_PLATZHALTER,
  steinburg: STEINBURG_PLATZHALTER,
  aurich: AURICH_PLATZHALTER,
};

/**
 * Die Reiter des Modals, in fester Reihenfolge (`GEBIETE`).
 *
 * `alleTopFacetten` ist der Facettenstand aus `explorer.json`. Ob ein Gebiet
 * „erfasst" oder „geplant" ist, entscheiden allein DIESE Daten: liefert es
 * mindestens eine Kommune, verschwindet seine Platzhalter-Liste und die echten
 * Kommunen treten an ihre Stelle. Vorher stand hier eine feste Zuordnung, und
 * der Anschluss einer Region wäre eine Code-Änderung gewesen.
 */
export function gebietsReiter(alleTopFacetten: readonly string[]): GebietsReiter[] {
  return GEBIETE.map((key) => {
    const eigene = facettenImGebiet(alleTopFacetten, key);
    return eigene.length > 0
      ? { key, label: GEBIETS_LABEL[key], anzahl: eigene.length, platzhalter: null }
      : {
          key,
          label: GEBIETS_LABEL[key],
          anzahl: platzhalterAnzahl(PLATZHALTER[key]),
          platzhalter: PLATZHALTER[key],
        };
  });
}

/**
 * Die Gebiete, in denen wirklich etwas zu sehen ist — in der Reihenfolge von
 * `GEBIETE`.
 *
 * Grundlage der einmaligen Frage „In welchem Gebiet arbeitest du?": Ein
 * geplantes Gebiet als Antwort anzubieten hieße, jemanden auf eine leere App
 * zu schicken.
 */
export function erfassteGebiete(alleTopFacetten: readonly string[]): GebietKey[] {
  return GEBIETE.filter((key) => facettenImGebiet(alleTopFacetten, key).length > 0);
}
