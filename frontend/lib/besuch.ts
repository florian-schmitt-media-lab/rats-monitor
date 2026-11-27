// „Dein letzter Besuch war …" — Zeitstempel des vorigen Aufrufs und der daraus
// abgeleitete Gelesen-Zustand der Heute-Ansicht.
//
// Bewusst NUR im Browser (localStorage), ohne Dienst und ohne Konto: Es geht um
// eine Lesehilfe („was ist seit gestern dazugekommen?"), nicht um eine
// gesicherte Zustellung. Ein serverseitiger Gelesen-Zustand wäre ein eigenes
// Feature mit eigener Datenhaltung — die Heute-Ansicht soll den vorhandenen
// Bestand schön zeigen, nicht neue Daten anlegen.
//
// Die try/catch um jeden Speicherzugriff fangen eine ERWARTETE
// Umgebungsbedingung, keinen Fehler: In Safaris privatem Modus und bei
// blockierten Site-Daten wirft schon der Zugriff auf `localStorage`. Ohne
// Speicher sieht der Nutzer die Ansicht wie beim ersten Besuch — alles neu.
// Genau deshalb steht hier kein reportError: es ist nichts kaputt.

/** Der schmale Teil von `localStorage`, den dieses Modul braucht.
 *  Als Typ hier statt in einer eigenen Datei: seit `lib/besucher.ts` entfallen
 *  ist (die Browser-Kennung hat der Login abgelöst), ist dies der einzige
 *  Verwender. */
export type EinfacherSpeicher = {
  getItem(schluessel: string): string | null;
  setItem(schluessel: string, wert: string): void;
  removeItem?(schluessel: string): void;
};

export const BESUCH_KEY = "ratsmonitor-letzter-besuch";
export const GELESEN_KEY = "ratsmonitor-gelesen";
/**
 * Ausdrücklich wieder auf UNGELESEN gesetzte Einträge.
 *
 * Eine eigene Menge, kein Entfernen aus `gelesen`: Ein Eintrag gilt schon dann
 * als gelesen, wenn er älter ist als der letzte Besuch — ihn aus `gelesen` zu
 * streichen brächte ihn deshalb nicht zurück. Die Merkzettel-Geste („das schau
 * ich mir später noch mal an") braucht ein Signal, das über beides gewinnt.
 */
export const UNGELESEN_KEY = "ratsmonitor-ungelesen";

/** Zeitpunkt des vorigen Besuchs (ISO) oder `null` beim ersten Mal. */
export function leseLetztenBesuch(
  speicher: EinfacherSpeicher | null | undefined
): string | null {
  if (!speicher) return null;
  try {
    const wert = (speicher.getItem(BESUCH_KEY) ?? "").trim();
    return wert || null;
  } catch {
    return null;
  }
}

/** Hält den aktuellen Besuch fest. */
export function merkeBesuch(
  speicher: EinfacherSpeicher | null | undefined,
  jetztIso: string
): void {
  if (!speicher) return;
  try {
    speicher.setItem(BESUCH_KEY, jetztIso);
  } catch {
    // s. Kopfkommentar — kein Speicher, keine Lesehilfe, kein Fehler.
  }
}

/**
 * Bis zu welchem Stand der vorige Besuch den Feed gesehen hat (ISO).
 *
 * Getrennt vom Besuch selbst, weil „Heute" ISR ist: nach einer Pause kommt
 * zuerst der alte Stand aus dem CDN (lib/heute-stand). Rechnete die
 * Ungelesen-Regel ab der Uhrzeit des Besuchs, fiele ein Eintrag, den dieser
 * Stand noch nicht kannte, beim nächsten Mal still aus „neu"; nennte der Satz
 * „Dein letzter Besuch war …" den Stand, stünde dort eine falsche Uhrzeit.
 * Ohne gemerkten Stand (vor 2026-09-24) gilt der letzte Besuch.
 */
export const STAND_KEY = "ratsmonitor-gesehener-stand";

export function leseGesehenenStand(
  speicher: EinfacherSpeicher | null | undefined
): string | null {
  if (!speicher) return null;
  try {
    const wert = (speicher.getItem(STAND_KEY) ?? "").trim();
    return wert || leseLetztenBesuch(speicher);
  } catch {
    return null;
  }
}

export function merkeGesehenenStand(
  speicher: EinfacherSpeicher | null | undefined,
  standIso: string
): void {
  if (!speicher) return;
  try {
    speicher.setItem(STAND_KEY, standIso);
  } catch {
    // s. Kopfkommentar — kein Speicher, keine Lesehilfe, kein Fehler.
  }
}

/**
 * Ist dieser Eintrag seit dem letzten Besuch dazugekommen und noch nicht
 * abgehakt?
 *
 * Zwei Feinheiten, die nicht aus dem Code folgen:
 *
 * 1. **Ohne vorigen Besuch ist NICHTS ungelesen.** Beim allerersten Aufruf
 *    gibt es keinen Bezugspunkt — würde man dann alles als neu markieren,
 *    leuchtete das gesamte Archiv rot und die Markierung wäre wertlos.
 * 2. **Verglichen wird auf den TAG genau**, nicht auf die Minute: Die Pipeline
 *    liefert für Vorlagen und Sitzungsdokumente nur ein Freigabe-DATUM, keine
 *    Uhrzeit. Ein feinerer Vergleich würde eine Genauigkeit vortäuschen, die
 *    die Daten nicht hergeben.
 * 3. **Der Besuchstag selbst zählt mit** (`>=`, nicht `>`). Aus 2 folgt: Wer
 *    morgens um 9 nachsieht und mittags wiederkommt, hätte mit `>` NIE etwas
 *    Neues — die Dokumente von heute wären weder „nach" dem letzten Besuch
 *    noch abgehakt. Mit `>=` bleiben sie sichtbar markiert, bis man sie
 *    wegklickt; das ist die einzige Lesart, die mit tagesgenauen Daten
 *    ehrlich bleibt.
 */
export function istUngelesen(
  eintrag: { id: string; datum: string },
  letzterBesuchIso: string | null,
  gelesen: ReadonlySet<string>,
  ungelesen: ReadonlySet<string> = new Set()
): boolean {
  // Die ausdrückliche Markierung gewinnt über alles andere — auch über den
  // allerersten Besuch und über ein altes Datum. Sie ist eine Willensäusserung,
  // die Datumsregel nur eine Vermutung.
  if (ungelesen.has(eintrag.id)) return true;
  if (!letzterBesuchIso) return false;
  if (gelesen.has(eintrag.id)) return false;
  return eintrag.datum.slice(0, 10) >= letzterBesuchIso.slice(0, 10);
}

/**
 * Die Einträge, die die Heute-Seite zeigt: was noch nie angezeigt wurde
 * (`gesehen`, s. `gesehenNachBesuch`), dazu, was ausdrücklich zurückgeholt ist.
 *
 * Neu heißt „noch nicht gesehen", nicht „auf den Besuchstag oder später
 * datiert" (Entscheidung 2026-09-29). Die Datumsregel ließ ein heute
 * eingetroffenes Protokoll mit altem Sitzungsdatum durchfallen, hielt Dokumente
 * mit Zukunftsdatum für immer fest und zeigte beim zweiten Besuch am selben Tag
 * alles noch einmal.
 *
 * `stand` ist der Stand BEIM AUFRUF, nicht der laufende: Was man während des
 * Besuchs abhakt, bleibt an seinem Platz (ausgegraut) und fällt erst beim
 * nächsten Besuch weg, sonst spränge die Liste unter dem Mauszeiger weg.
 *
 * Ohne gemerkten Gesehen-Stand (erster Besuch in diesem Gebiet, oder Browser
 * von vor der Umstellung) gilt einmalig die alte Datumsregel; gibt es gar
 * keinen Bezugspunkt, bleibt alles stehen, eine leere Startseite sähe aus wie
 * ein kaputter Ratsmonitor.
 */
export function neuSeitBesuch<T extends { id: string; datum: string }>(
  eintraege: readonly T[],
  stand: {
    gesehen: ReadonlySet<string> | null;
    gesehenBis: string | null;
    gelesen: ReadonlySet<string>;
    ungelesen: ReadonlySet<string>;
  }
): T[] {
  const { gesehen, gesehenBis, gelesen, ungelesen } = stand;
  if (gesehen) {
    return eintraege.filter(
      (e) => ungelesen.has(e.id) || (!gesehen.has(e.id) && !gelesen.has(e.id))
    );
  }
  if (!gesehenBis) return [...eintraege];
  return eintraege.filter((e) => istUngelesen(e, gesehenBis, gelesen, ungelesen));
}

/**
 * Trägt eine Karte auf Heute noch den roten Punkt? Dort steht nur, was beim
 * Aufruf ungesehen war; zurücktreten lässt sie deshalb allein das Häkchen,
 * nicht ihr Datum. Die ausdrückliche Rückholung gewinnt wie in `istUngelesen`.
 */
export function nochUngelesen(
  id: string,
  gelesen: ReadonlySet<string>,
  ungelesen: ReadonlySet<string>
): boolean {
  return ungelesen.has(id) || !gelesen.has(id);
}

/**
 * Was nach diesem Besuch als gesehen gilt: das Bisherige plus das, was
 * angezeigt wurde (`gezeigt`), und nichts sonst. Der Überlauf über die Grenze
 * der Liste und Neues außerhalb des eigenen Gebiets bleiben ungesehen und
 * erscheinen, sobald sie an der Reihe sind bzw. das Gebiet sie einschließt.
 *
 * Einzige Ausnahme ist der ALTBESTAND, wenn für das Gebiet noch nichts gemerkt
 * ist: beim allerersten Besuch der ganze Feed, beim Übergang von der alten
 * Datumsregel alles, was nach ihr schon gelesen war. Sonst käme dieser Bestand
 * in den folgenden Besuchen als Flut „neuer" Dokumente.
 */
export function gesehenNachBesuch({
  vorher,
  stand,
  alle,
  gezeigt,
}: {
  vorher: ReadonlySet<string> | null;
  stand: {
    gesehenBis: string | null;
    gelesen: ReadonlySet<string>;
    ungelesen: ReadonlySet<string>;
  };
  alle: readonly { id: string; datum: string }[];
  gezeigt: readonly { id: string }[];
}): Set<string> {
  const danach = new Set(vorher ?? []);
  if (!vorher) {
    for (const e of alle) {
      const bestand =
        !stand.gesehenBis ||
        !istUngelesen(e, stand.gesehenBis, stand.gelesen, stand.ungelesen);
      if (bestand) danach.add(e.id);
    }
  }
  for (const e of gezeigt) danach.add(e.id);
  return danach;
}

// Alles, was Uhrzeiten und Kalendertage betrifft, rechnet in Europe/Berlin —
// die Redaktion sitzt in Deutschland, und ein auf UTC gerechnetes „gestern" wäre
// zwischen 22 und 24 Uhr schlicht falsch.
const ZONE = "Europe/Berlin";

const UHRZEIT = new Intl.DateTimeFormat("de-DE", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: ZONE,
});
const TAG = new Intl.DateTimeFormat("de-DE", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  timeZone: ZONE,
});
// Kalendertag als sortierbarer Schlüssel in der Zeitzone der Redaktion.
const TAG_KEY = new Intl.DateTimeFormat("en-CA", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: ZONE,
});

/** Wie viele Kalendertage liegen zwischen zwei Zeitpunkten (in Europe/Berlin)? */
function tageDazwischen(frueher: Date, spaeter: Date): number {
  const a = Date.parse(`${TAG_KEY.format(frueher)}T00:00:00Z`);
  const b = Date.parse(`${TAG_KEY.format(spaeter)}T00:00:00Z`);
  return Math.round((b - a) / 86_400_000);
}

/**
 * Worauf ein Teil des Besuchssatzes die Heute-Ansicht einschränkt (s.
 * `feedAuswahl`): „neu" zeigt alle neuen Einträge ungekappt, „themen" nur die zu
 * den eigenen Themen, „woche" beim ersten Besuch die der letzten sieben Tage.
 */
export type FeedFokus = "neu" | "themen" | "woche";

export type SatzTeil = { text: string; ziel?: FeedFokus };

function knopf(text: string, ziel: FeedFokus, klickbar: (z: FeedFokus) => boolean): SatzTeil {
  return klickbar(ziel) ? { text, ziel } : { text };
}

/**
 * Der Satz über dem Feed, in Teilen: die Zahlen darin sind anklickbar.
 *
 * Er ist bewusst wörtlich und nicht aus Bausteinen zusammengesetzt: Diese eine
 * Zeile ist der Grund, warum jemand die Heute-Ansicht überhaupt öffnet, und
 * sie muss ohne Nachdenken lesbar sein.
 *
 * PostHog zeigte (2026-09-29), dass Redakteure „Seitdem sind 40 Dokumente
 * eingegangen" anklicken, weil sie genau diese 40 sehen wollen. Die Zahl ist
 * deshalb ein Knopf auf die Auswahl, die sie zählt. Eine Null bleibt Text: ein
 * Knopf auf eine leere Liste wäre eine Sackgasse.
 *
 * Beim allerersten Besuch gibt es keinen Bezugspunkt. Dort stand bis
 * 2026-09-29 „Ab dem nächsten Besuch steht hier, was seitdem dazugekommen
 * ist": ein Versprechen ohne Inhalt, an dem neue Nutzer die Seite verließen.
 * Stattdessen nennt der Satz, was die letzten sieben Tage im Gebiet gebracht
 * haben (`wocheNeu`, s. `neuInLetztenTagen`). Lässt sich die Zahl nicht sicher
 * sagen (`null`), bleibt nur der Gruß.
 *
 * Bei leerem Gebiet (`gebietLeer`, keine Kommune gewählt) fällt der Zahlteil
 * weg: „Seitdem sind 0 Dokumente eingegangen" wäre eine falsche Aussage über
 * den Eingang. Den Grund nennt der Leerzustand darunter.
 */
export function besuchSatzTeile({
  letzterBesuchIso,
  jetzt,
  neu,
  zuThemen,
  wocheNeu,
  gebietLeer = false,
  klickbar = () => true,
}: {
  letzterBesuchIso: string | null;
  jetzt: Date;
  neu: number;
  zuThemen: number;
  wocheNeu: number | null;
  gebietLeer?: boolean;
  /** Ändert die Auswahl hinter `ziel` die Liste überhaupt (`auswahlWirkt`)?
   *  Sonst bleibt der Teil Text: ein Knopf, nach dem dieselbe Liste dasteht,
   *  ist ein toter Klick. */
  klickbar?: (ziel: FeedFokus) => boolean;
}): SatzTeil[] {
  const damals = letzterBesuchIso ? new Date(letzterBesuchIso) : null;
  if (!damals || Number.isNaN(damals.getTime())) {
    const gruss = "Willkommen beim Ratsmonitor.";
    if (wocheNeu === null) return [{ text: gruss }];
    if (wocheNeu === 0) {
      return [
        { text: `${gruss} In den letzten 7 Tagen ist in deinem Gebiet kein Dokument eingegangen.` },
      ];
    }
    return [
      { text: `${gruss} Neu in den letzten 7 Tagen in deinem Gebiet: ` },
      knopf(wocheNeu === 1 ? "1 Dokument" : `${wocheNeu} Dokumente`, "woche", klickbar),
      { text: "." },
    ];
  }
  const tage = tageDazwischen(damals, jetzt);
  const wann =
    tage <= 0 ? "heute" : tage === 1 ? "gestern" : `am ${TAG.format(damals)}`;
  const besuch = `Dein letzter Besuch war ${wann} um ${UHRZEIT.format(damals)} Uhr.`;
  if (gebietLeer) return [{ text: besuch }];
  const menge =
    neu === 1 ? "ist 1 Dokument eingegangen" : `sind ${neu} Dokumente eingegangen`;
  const teile: SatzTeil[] = [
    { text: `${besuch} Seitdem ` },
    neu > 0 ? knopf(menge, "neu", klickbar) : { text: menge },
  ];
  if (zuThemen > 0) {
    teile.push({ text: ", " }, knopf(`${zuThemen} davon zu deinen Themen`, "themen", klickbar));
  }
  teile.push({ text: "." });
  return teile;
}

/**
 * Die Einträge der letzten `tage` Kalendertage bis einschließlich `heuteIso`,
 * Grundlage des Erstbesuch-Satzes „Neu in den letzten 7 Tagen …".
 *
 * Tagesgenau wie `istUngelesen` (die Pipeline liefert nur ein Datum). Ein
 * Zukunftsdatum zählt nicht: das ist ein Sitzungstermin ohne Freigabedatum,
 * über seinen Eingang sagen die Daten nichts.
 *
 * `null` heißt „nicht sicher zu sagen": Der Server kappt den Feed je Gebiet
 * (FEED_ROHMENGE in app/page.tsx). Reicht ein gekappter Feed nicht über die
 * Woche hinaus zurück, fehlt womöglich ein Teil der Woche, und eine Zahl wäre
 * geraten.
 */
export function neuInLetztenTagen<T extends { datum: string }>(
  eintraege: readonly T[],
  { heuteIso, tage, gekappt }: { heuteIso: string; tage: number; gekappt: boolean }
): T[] | null {
  const heute = heuteIso.slice(0, 10);
  const grenze = new Date(Date.parse(`${heute}T00:00:00Z`) - (tage - 1) * 86_400_000)
    .toISOString()
    .slice(0, 10);
  if (gekappt && !eintraege.some((e) => e.datum.slice(0, 10) < grenze)) return null;
  return eintraege.filter((e) => {
    const tag = e.datum.slice(0, 10);
    return tag >= grenze && tag <= heute;
  });
}

/**
 * Was der Feed der Heute-Seite zeigt, je nach gewählter Auswahl (`FeedFokus`,
 * angeklickt im Besuchssatz).
 *
 * Ohne Auswahl die gewohnte Liste, gekappt auf `max`. Eine Auswahl zeigt
 * dagegen GENAU die Einträge, die die angeklickte Zahl zählt, ungekappt: wer
 * „52 Dokumente" anklickt und 40 bekommt, fühlt sich zu Recht getäuscht.
 * „Themen" erkennt die Treffer wie der Satz an der Quell-Id
 * (`trefferDokumentId`). Fehlt die Wochenliste (Zahl unsicher, s.
 * `neuInLetztenTagen`), gilt die gewohnte Liste, nie eine leere.
 */
export function feedAuswahl<T extends { id: string; quellId: string }>(
  basis: readonly T[],
  {
    fokus,
    themenIds,
    woche,
    max,
  }: {
    fokus: FeedFokus | null;
    themenIds: ReadonlySet<string>;
    woche: readonly { id: string }[] | null;
    max: number;
  }
): { sichtbar: T[]; gesamt: number } {
  let liste: T[];
  if (fokus === "neu") {
    liste = [...basis];
  } else if (fokus === "themen") {
    liste = basis.filter((e) => themenIds.has(e.quellId));
  } else if (fokus === "woche" && woche) {
    const ids = new Set(woche.map((e) => e.id));
    liste = basis.filter((e) => ids.has(e.id));
  } else {
    return { sichtbar: basis.slice(0, max), gesamt: basis.length };
  }
  return { sichtbar: liste, gesamt: liste.length };
}

/**
 * Ändert die Auswahl `fokus` die Liste gegenüber der gewohnten Ansicht?
 *
 * Der Besuchssatz macht seine Zahlen zu Knöpfen. Zeigt die gewohnte Liste
 * schon genau diese Einträge (etwa 3 neue bei einer Obergrenze von 40), bewirkt
 * der Klick nichts, und ein Knopf ohne Wirkung ist ein toter Klick (
 * 2026-09-29). Verglichen wird, was danach sichtbar ist, nicht die Zahl: auch
 * eine gleich lange, anders gefilterte Liste ist eine Wirkung.
 */
export function auswahlWirkt<T extends { id: string; quellId: string }>(
  basis: readonly T[],
  optionen: Omit<Parameters<typeof feedAuswahl>[1], "fokus">,
  fokus: FeedFokus
): boolean {
  const vorher = feedAuswahl(basis, { ...optionen, fokus: null }).sichtbar;
  const nachher = feedAuswahl(basis, { ...optionen, fokus }).sichtbar;
  return vorher.length !== nachher.length || vorher.some((e, i) => e.id !== nachher[i].id);
}

/**
 * Obergrenze der gemerkten Häkchen. Ohne Deckel sammelte der Browser über
 * Jahre jede je abgehakte Dokument-Id an; 2000 deckt ein gutes halbes Jahr
 * Bestand ab, und älteres ist ohnehin längst aus dem Feed gefallen.
 */
export const MAX_GELESEN = 2000;

/** Die abgehakten Einträge (leer, wenn nichts oder Unlesbares gespeichert ist). */
export function leseGelesen(
  speicher: EinfacherSpeicher | null | undefined
): Set<string> {
  if (!speicher) return new Set();
  try {
    const roh = speicher.getItem(GELESEN_KEY);
    if (!roh) return new Set();
    const daten: unknown = JSON.parse(roh);
    if (!Array.isArray(daten)) return new Set();
    return new Set(daten.filter((x): x is string => typeof x === "string"));
  } catch {
    // Kaputter oder fremder Inhalt im Speicher ist kein Fehlerfall, sondern
    // heißt schlicht: nichts abgehakt.
    return new Set();
  }
}

/** Hält die abgehakten Einträge fest (jüngste zuerst, gedeckelt). */
export function merkeGelesen(
  speicher: EinfacherSpeicher | null | undefined,
  ids: ReadonlySet<string>
): void {
  if (!speicher) return;
  try {
    speicher.setItem(GELESEN_KEY, JSON.stringify([...ids].slice(-MAX_GELESEN)));
  } catch {
    // s. Kopfkommentar.
  }
}

/**
 * Welche Feed-Einträge schon einmal auf der Heute-Seite standen, je Gebiet
 * (`{ "<gebiet>": ["<id>", …] }`). Grundlage von „neu = noch nicht gesehen"
 * (s. `neuSeitBesuch`, `gesehenNachBesuch`).
 */
export const GESEHEN_KEY = "ratsmonitor-gesehen";

/**
 * Obergrenze je Gebiet. Der Feed reicht höchstens `FEED_ROHMENGE` (400)
 * Einträge zurück; was älter ist, kann ohnehin nicht mehr als neu erscheinen.
 */
export const MAX_GESEHEN = 2000;

function leseGesehenKarte(speicher: EinfacherSpeicher): Record<string, unknown> {
  const roh = speicher.getItem(GESEHEN_KEY);
  if (!roh) return {};
  const daten: unknown = JSON.parse(roh);
  return daten && typeof daten === "object" && !Array.isArray(daten)
    ? (daten as Record<string, unknown>)
    : {};
}

/** Der Gesehen-Stand eines Gebiets, `null` = dort noch nie gemerkt. */
export function leseGesehen(
  speicher: EinfacherSpeicher | null | undefined,
  gebiet: string
): Set<string> | null {
  if (!speicher) return null;
  try {
    const liste = leseGesehenKarte(speicher)[gebiet];
    if (!Array.isArray(liste)) return null;
    return new Set(liste.filter((x): x is string => typeof x === "string"));
  } catch {
    // Kaputter Inhalt heißt: nie gemerkt. Dann greift der Übergang über die
    // Datumsregel, kein Fehlerfall.
    return null;
  }
}

/** Hält den Gesehen-Stand eines Gebiets fest (jüngste zuletzt, gedeckelt). */
export function merkeGesehen(
  speicher: EinfacherSpeicher | null | undefined,
  gebiet: string,
  ids: ReadonlySet<string>
): void {
  if (!speicher) return;
  try {
    let karte: Record<string, unknown>;
    try {
      karte = leseGesehenKarte(speicher);
    } catch {
      karte = {};
    }
    karte[gebiet] = [...ids].slice(-MAX_GESEHEN);
    speicher.setItem(GESEHEN_KEY, JSON.stringify(karte));
  } catch {
    // s. Kopfkommentar — kein Speicher, keine Lesehilfe, kein Fehler.
  }
}

/**
 * Der Stand, an dem ein Besuch misst, was neu ist: letzter Besuch, Gesehen-
 * und Gelesen-Stand, so wie sie zu BEGINN des Besuchs waren.
 *
 * Ein Besuch dauert `BESUCH_DAUER_MS` ab seinem ersten Aufruf. Jeder weitere
 * Aufruf in dieser Zeit (Titel öffnen, mit „Zurück" wiederkommen, Neuladen,
 * zweiter Tab) bekommt denselben Stand. Ohne diese Klammer galt jede Rückkehr
 * als neuer Besuch: das eben Angezeigte war dann schon „gesehen", und der Feed
 * stand leer da, während man ihn gerade abarbeitete (Gegenlesen 2026-09-29).
 * Was in der Zwischenzeit eintrifft, ist im eingefrorenen Stand ungesehen und
 * erscheint trotzdem sofort.
 */
export const AUFRUF_KEY = "ratsmonitor-besuch-stand";
export const BESUCH_DAUER_MS = 2 * 60 * 60 * 1000;

export type AufrufStand = {
  letzterBesuch: string | null;
  gesehenBis: string | null;
  /** Je Gebiet der Gesehen-Stand, `null` = dort noch nie gemerkt. */
  gesehen: Record<string, Set<string> | null>;
  gelesen: Set<string>;
  ungelesen: Set<string>;
};

type GespeicherterAufruf = {
  beginn: string;
  letzterBesuch: string | null;
  gesehenBis: string | null;
  gesehen: Record<string, string[] | null>;
  gelesen: string[];
  ungelesen: string[];
};

function laufenderAufruf(
  speicher: EinfacherSpeicher,
  jetzt: Date
): GespeicherterAufruf | null {
  try {
    const roh = speicher.getItem(AUFRUF_KEY);
    if (!roh) return null;
    const a = JSON.parse(roh) as GespeicherterAufruf;
    const alter = jetzt.getTime() - new Date(a.beginn).getTime();
    if (!(alter >= 0 && alter < BESUCH_DAUER_MS)) return null;
    if (!a.gesehen || !Array.isArray(a.gelesen) || !Array.isArray(a.ungelesen)) return null;
    return a;
  } catch {
    // Kaputter Inhalt: dann beginnt eben ein neuer Besuch.
    return null;
  }
}

/** Der Stand dieses Aufrufs: der des laufenden Besuchs, sonst ein neuer. */
export function standFuerAufruf(
  speicher: EinfacherSpeicher | null | undefined,
  jetzt: Date,
  gebiete: readonly string[]
): AufrufStand {
  const laufend = speicher ? laufenderAufruf(speicher, jetzt) : null;
  if (laufend) {
    return {
      letzterBesuch: laufend.letzterBesuch,
      gesehenBis: laufend.gesehenBis,
      gesehen: Object.fromEntries(
        gebiete.map((g) => {
          // Ein Gebiet, das beim Beginn des Besuchs noch nicht erfasst war,
          // liest seinen Stand frisch.
          const ids = g in laufend.gesehen ? laufend.gesehen[g] : undefined;
          return [g, ids === undefined ? leseGesehen(speicher, g) : ids && new Set(ids)];
        })
      ),
      gelesen: new Set(laufend.gelesen),
      ungelesen: new Set(laufend.ungelesen),
    };
  }
  const neu: AufrufStand = {
    letzterBesuch: leseLetztenBesuch(speicher),
    gesehenBis: leseGesehenenStand(speicher),
    gesehen: Object.fromEntries(gebiete.map((g) => [g, leseGesehen(speicher, g)])),
    gelesen: leseGelesen(speicher),
    ungelesen: leseUngelesen(speicher),
  };
  if (speicher) {
    try {
      const gespeichert: GespeicherterAufruf = {
        beginn: jetzt.toISOString(),
        letzterBesuch: neu.letzterBesuch,
        gesehenBis: neu.gesehenBis,
        gesehen: Object.fromEntries(
          Object.entries(neu.gesehen).map(([g, ids]) => [g, ids && [...ids]])
        ),
        gelesen: [...neu.gelesen],
        ungelesen: [...neu.ungelesen],
      };
      speicher.setItem(AUFRUF_KEY, JSON.stringify(gespeichert));
    } catch {
      // s. Kopfkommentar — kein Speicher, keine Lesehilfe, kein Fehler.
    }
  }
  return neu;
}

/**
 * Der Hinweis „Noch kein Gebiet gewählt" auf der Heute-Ansicht wurde weggeklickt.
 *
 * Liegt bewusst im Browser, nicht im Profil: es ist ein Hinweis, keine
 * Einstellung. Er kommt nicht wieder, solange der Schlüssel steht und das Gebiet
 * weiter „nie gewählt" ist — wer später ein Gebiet wählt, sieht ihn ohnehin nie
 * mehr, weil dann nichts mehr zu melden ist.
 */
export const GEBIET_HINWEIS_KEY = "rm_gebiet_hinweis_weg";

export function gebietsHinweisWeg(
  speicher: EinfacherSpeicher | null | undefined
): boolean {
  if (!speicher) return false;
  try {
    return speicher.getItem(GEBIET_HINWEIS_KEY) === "1";
  } catch {
    return false;
  }
}

export function merkeGebietsHinweisWeg(
  speicher: EinfacherSpeicher | null | undefined
): void {
  if (!speicher) return;
  try {
    speicher.setItem(GEBIET_HINWEIS_KEY, "1");
  } catch {
    // s. Kopfkommentar.
  }
}

/**
 * Die einmalige Frage nach dem GEBIET (Osnabrück / Schleswig-Holstein) —
 * eigener Schlüssel neben `GEBIET_HINWEIS_KEY`.
 *
 * Zwei verschiedene Fragen: „In welchem Gebiet arbeitest du?" und „Du hast noch
 * keine Kommunen gewählt". Auf einem gemeinsamen Schlüssel würde das Wegklicken
 * der einen die andere mit verschlucken.
 */
export const GEBIET_FRAGE_KEY = "rm_gebiet_frage_weg";

export function gebietsFrageWeg(
  speicher: EinfacherSpeicher | null | undefined
): boolean {
  if (!speicher) return false;
  try {
    return speicher.getItem(GEBIET_FRAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function merkeGebietsFrageWeg(
  speicher: EinfacherSpeicher | null | undefined
): void {
  if (!speicher) return;
  try {
    speicher.setItem(GEBIET_FRAGE_KEY, "1");
  } catch {
    // s. Kopfkommentar.
  }
}

/** Die ausdrücklich auf ungelesen gesetzten Einträge. */
export function leseUngelesen(
  speicher: EinfacherSpeicher | null | undefined
): Set<string> {
  if (!speicher) return new Set();
  try {
    const roh = speicher.getItem(UNGELESEN_KEY);
    if (!roh) return new Set();
    const daten: unknown = JSON.parse(roh);
    if (!Array.isArray(daten)) return new Set();
    return new Set(daten.filter((x): x is string => typeof x === "string"));
  } catch {
    return new Set();
  }
}

/** Hält die ausdrücklich ungelesenen Einträge fest (jüngste zuerst, gedeckelt). */
export function merkeUngelesen(
  speicher: EinfacherSpeicher | null | undefined,
  ids: ReadonlySet<string>
): void {
  if (!speicher) return;
  try {
    speicher.setItem(UNGELESEN_KEY, JSON.stringify([...ids].slice(-MAX_GELESEN)));
  } catch {
    // s. Kopfkommentar.
  }
}

// --- Ruhig-Gruppe der Karte „Beobachtete Personen" -------------------------
//
// Die Karte trennt Personen mit frischer Meldung von den ruhigen. Ob die
// ruhigen ausgeschrieben dastehen oder hinter einer Zeile liegen, hängt an der
// MENGE, nicht am Geschmack: bis fünf passt die Liste in die Spalte, darüber
// drückt sie „Anstehende Sitzungen" aus dem Bild. Wer selbst umschaltet, soll
// das aber nicht bei jedem Seitenwechsel wiederholen müssen — deshalb liegt die
// eigene Wahl im selben Browser-Speicher wie der Gelesen-Zustand.

export const RUHIG_OFFEN_KEY = "ratsmonitor-ruhig-offen";

/** Ab wann die ruhigen Personen von selbst eingeklappt starten. */
export const RUHIG_OFFEN_BIS = 5;

export function ruhigStandardOffen(anzahl: number): boolean {
  return anzahl <= RUHIG_OFFEN_BIS;
}

/** Die eigene Wahl, oder `null` — dann entscheidet `ruhigStandardOffen`. */
export function leseRuhigOffen(
  speicher: EinfacherSpeicher | null | undefined
): boolean | null {
  if (!speicher) return null;
  try {
    const wert = speicher.getItem(RUHIG_OFFEN_KEY);
    if (wert === "1") return true;
    if (wert === "0") return false;
    return null;
  } catch {
    return null;
  }
}

export function merkeRuhigOffen(
  speicher: EinfacherSpeicher | null | undefined,
  offen: boolean
): void {
  if (!speicher) return;
  try {
    speicher.setItem(RUHIG_OFFEN_KEY, offen ? "1" : "0");
  } catch {
    // s. Kopfkommentar — kein Speicher, keine gemerkte Wahl, kein Fehler.
  }
}

// --- Gelesene Meldungen beobachteter Personen ------------------------------
//
// Dieselbe Idee wie der Gelesen-Zustand des Feeds, nur für die Meldungen an
// einem Personen-Abo: Wer die Liste im Dossier angesehen hat, soll sie nicht
// beim nächsten Aufruf erneut als „neu" vorfinden. Eine EIGENE Menge, weil ein
// Dokument im Feed etwas anderes ist als dieselbe Vorlage als Nennung einer
// beobachteten Person — der Schlüssel trägt deshalb die Abo-Id
// (`lib/meldungen.meldungsSchluessel`).

export const MELDUNGEN_GELESEN_KEY = "ratsmonitor-meldungen-gelesen";

/** Deckel wie beim Feed-Gelesen-Zustand: der Speicher ist keine Datenbank. */
export const MAX_MELDUNGEN_GELESEN = 2000;

export function leseMeldungenGelesen(
  speicher: EinfacherSpeicher | null | undefined
): ReadonlySet<string> {
  if (!speicher) return new Set();
  try {
    const roh = JSON.parse(speicher.getItem(MELDUNGEN_GELESEN_KEY) ?? "[]");
    return new Set(Array.isArray(roh) ? roh.filter((x) => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

/** Legt Schlüssel zum Bestand DAZU — nie ersetzend. */
export function merkeMeldungenGelesen(
  speicher: EinfacherSpeicher | null | undefined,
  schluessel: readonly string[]
): ReadonlySet<string> {
  const bestand = new Set(leseMeldungenGelesen(speicher));
  for (const s of schluessel) if (s) bestand.add(s);
  const liste = [...bestand].slice(-MAX_MELDUNGEN_GELESEN);
  if (speicher) {
    try {
      speicher.setItem(MELDUNGEN_GELESEN_KEY, JSON.stringify(liste));
    } catch {
      // s. Kopfkommentar — kein Speicher, keine Lesemarke, kein Fehler.
    }
  }
  return new Set(liste);
}
