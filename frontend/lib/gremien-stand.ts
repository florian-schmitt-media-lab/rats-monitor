// Welche Besetzung eines Gremiums zeigt eine Ansicht, und was sagt sie dazu?
//
// **Warum ein eigenes Modul.** Die Besetzung steht an sechs Stellen: im
// Gremien-Popover (Explorer und Vorlagen-Detailseite), in der Seitenspalte der
// Sitzungsseite, im Gremien-Steckbrief des Explorer-Filters, auf der neuen
// Gremienseite und — als Linkziel — in der Gremien-Tabelle des Personendossiers.
// Die Hausregel dazu ist teuer erkauft (s. `docs/personen-gremien.md`,
// „Fraktionsloses ist dreimal etwas anderes"): **eine Regel, mehrere
// Speisewege.** Wer eine Ansicht dazubaut, muss die anderen enumerieren, sonst
// erbt sie nur der zuerst gebaute Weg. Deshalb entscheidet hier EINE Funktion,
// welche Liste gezeigt wird und welcher Satz danebensteht.
//
// **Warum nicht in `lib/gremien.ts`:** das Modul muss import-frei bleiben
// (`scripts/gremien-abdeckung.mjs` lädt es per `node --experimental-strip-types`).
// Gleiche Begründung wie bei `lib/gremien-besetzung.ts`, dessen Warnsatz hier
// weiterverwendet wird.

import { besetzungHinweis } from "./gremien-besetzung";
import { formatDatum } from "./format-date";
import { istAufgeloest, type Gremium, type Mitglied } from "./gremien";

/**
 * Eine Zeile aus `data/gremien-historie/<slug>.json`: ein Mitglied MIT seinem
 * Zeitraum.
 *
 * Gefaltet wird in Python (`s3gremien`), genau wie beim Amtsstand: eine Zeile je
 * PERSON, nicht je Rolle — `von` ist ihr frühester Eintritt, `bis` ihr spätester
 * Austritt (null, solange eine Rolle läuft), `rolle` die zusammengefassten
 * Rollen. Das Frontend filtert nur noch nach dem Stichtag; welche Rollen zu
 * einer Zeile verschmelzen, entscheidet nie die Ansicht.
 */
export type HistorieZeile = Mitglied & {
  von: string | null; // ISO-Tag; eine Zeile ohne `von` macht die Historie unbrauchbar
  bis: string | null; // null = läuft noch
};

/**
 * Die Historie EINES Gremiums.
 *
 * `ab` ist der früheste Tag, für den die Zeilen eine VOLLSTÄNDIGE Liste
 * hergeben — und damit die Stelle, an der „schweigen statt raten" in den Daten
 * steht. Zwei Fälle, beide in `gremien_besetzung.py` entschieden:
 *
 * - Tragen ALLE Zeilen ein Datum aus der Quelle UND ist mindestens eine Zeile
 *   an der Quelle beendet (`quelle_datiert`), reicht die Liste so weit zurück
 *   wie die Quelle: `ab = min(von)`.
 * - Sonst beginnt die Kenntnis mit der eigenen Beobachtung, also mit dem ersten
 *   Lauf, der dieses Gremium gesehen hat.
 *
 * Der zweite Fall trifft auch GEMISCHT datierte Gremien (Landkreis Osnabrück:
 * 856 von 1.393 Mitgliedschaften datiert). Ohne `ab` zeigte ein Stichtag von
 * 2021 dort die datierte Teilmenge — eine zu kurze Liste, die richtig aussieht.
 *
 * Er trifft ebenso Quellen, die den EINTRITT datieren und zum Austritt
 * schweigen (etwa lkos): ihre Liste für 2022 wären die
 * heutigen Mitglieder, die damals schon drin waren, ohne jeden, der seither
 * gegangen ist. Entschieden wird das in `gremien_besetzung.py`, nicht hier —
 * diese Datei liest nur `ab`.
 */
export type GremiumHistorie = {
  ab: string;
  quelle_datiert?: boolean;
  zeilen: HistorieZeile[];
};

/** Der Inhalt einer Historien-Datei: Gremium.id -> Historie. */
export type GremienHistorie = Record<string, GremiumHistorie>;

/**
 * Die Mitglieder, deren Mitgliedschaft den Stichtag umschließt.
 *
 * Beide Ränder zählen mit: wer am 15.06. eintrat, war am 15.06. dabei, und wer
 * am 15.06. ausschied, ebenso. Ein fehlendes `bis` heißt „läuft noch" — dieselbe
 * Regel wie `aktuell` in der Mandatsträgerliste und wie
 * `s3personen._date_in_membership`, das dieselbe Prüfung für die eingebrachten
 * Vorlagen macht.
 *
 * Heraus kommt ein `Mitglied` wie aus `gremien.json`: die Ansichten rendern für
 * heute und für damals denselben Typ.
 */
export function mitgliederAmStichtag(
  zeilen: readonly HistorieZeile[],
  stichtag: string,
): Mitglied[] {
  const out: Mitglied[] = [];
  for (const z of zeilen) {
    if (!z.von || z.von > stichtag) continue;
    if (z.bis && z.bis < stichtag) continue;
    const { von: _von, bis: _bis, ...mitglied } = z;
    out.push(mitglied);
  }
  return out;
}

/**
 * Trägt JEDE Zeile einen Eintrittstag? Nur dann ist die Historie brauchbar.
 *
 * Zwei Bedingungen, beide alles-oder-nichts: der Stichtag liegt nicht vor `ab`
 * (s. `GremiumHistorie`), und jede Zeile trägt einen Eintrittstag. Dieselbe
 * Vollständigkeitsforderung wie bei `s3gremien._besetzung_seit` und aus
 * demselben Grund: eine undatierte Zeile fiele beim Filtern still heraus, und
 * die Liste wäre dann nicht „historisch", sondern einfach zu kurz — und sähe
 * trotzdem richtig aus. Lieber der heutige Stand mit dem Warnsatz daneben.
 */
export function historieBelastbar(
  h: GremiumHistorie | null | undefined,
  stichtag: string,
): h is GremiumHistorie {
  if (!h || !h.ab || stichtag < h.ab) return false;
  return h.zeilen.length > 0 && h.zeilen.every((z) => !!z.von);
}

/**
 * Die Fraktionsverteilung einer Mitgliederliste — für die Balken im Kopf.
 *
 * Zwilling von `s3gremien.build_for_slug`, das `fraktionen{}` für den heutigen
 * Stand genauso zählt: distinkte Personen je gefüllter Fraktionsangabe. Wer die
 * eine Seite ändert, ändert die andere, sonst zählt derselbe Rat je nach Stand
 * anders.
 */
export function zaehleFraktionen(mitglieder: readonly Mitglied[]): Record<string, number> {
  const gesehen = new Set<string>();
  const out: Record<string, number> = {};
  for (const m of mitglieder) {
    if (!m.fraktion) continue;
    const key = JSON.stringify([m.name, m.fraktion]);
    if (gesehen.has(key)) continue;
    gesehen.add(key);
    out[m.fraktion] = (out[m.fraktion] ?? 0) + 1;
  }
  return out;
}

/** Was eine Ansicht zeigt und was sie dazu sagt. */
export type BesetzungStand = {
  /** „historisch" nur, wenn wirklich die Besetzung zum Stichtag dasteht. */
  stand: "heute" | "historisch";
  /** Der geprüfte Stichtag, oder null (kein Datum bzw. heute/später). */
  stichtag: string | null;
  /** Das Gremium mit der Besetzung ZUM STAND — sonst unverändert. */
  gremium: Gremium;
  /** Überschrift der Liste. */
  titel: string;
  /**
   * Was man über DIESE Liste wissen muss, oder null.
   *
   * Beim heutigen Stand neben einem alten Datum ist es der Warnsatz aus
   * `besetzungHinweis`; beim historischen Stand der Vorbehalt zur Fraktion
   * (s. `FRAKTION_VORBEHALT`). Ein Feld, eine Bedeutung: der Vorbehalt zu dem,
   * was gerade dasteht.
   */
  hinweis: string | null;
  /** Lohnt der Absprung auf einen früheren Stand (Link/Umschalter)? */
  historieMoeglich: boolean;
};

/**
 * Die eine Regel für alle Ausgabewege: welche Besetzung, welche Überschrift,
 * welcher Satz daneben.
 *
 * `heute` kommt vom Aufrufer (`isoDatumInBerlin`), damit die Funktion testbar
 * bleibt und keine Uhr enthält — dieselbe Trennung wie in `lib/heute.ts`.
 *
 * `historie` ist die Historie DIESES Gremiums oder `null`, wenn der Aufrufer sie
 * nicht geladen hat (das Popover tut das bewusst nicht, s. Kopf dieser Datei).
 * Ohne Historie gibt es nie eine historische Liste — nur die Auskunft, ob eine
 * zu holen wäre.
 */
/**
 * Der Vorbehalt, unter dem eine historische Liste Fraktionen nennt.
 *
 * `personen.fraktion` ist der HEUTIGE Stand einer Person, kein Zeitverlauf —
 * kein Adapter liefert einen. Für wen heute keine Fraktion mehr geführt wird,
 * steht gar keine da: im Rat einer großen Stadt ist das zu einem Stichtag vor
 * der letzten Kommunalwahl gut ein Drittel der Mitglieder, und bei einigen der
 * übrigen steht eine inzwischen umbenannte Fraktion.
 *
 * Deshalb zwei Dinge: der Satz steht offen daneben, und die Fraktions-BALKEN
 * entfallen. Eine Liste mit Vorbehalt kann man lesen; ein Balkendiagramm, das
 * ein Drittel der Sitze verschweigt, ist eine Zahlenbehauptung, die schlicht falsch
 * ist (CLAUDE.md: nichts still danebenliegen).
 */
export const FRAKTION_VORBEHALT =
  "Die Fraktionsangabe ist der zuletzt bekannte Stand einer Person, nicht ihre " +
  "Fraktion an diesem Tag. Die Ratsinformationssysteme führen dazu keinen " +
  "Verlauf. Wer inzwischen ausgeschieden ist, steht deshalb oft ohne Fraktion.";

export function besetzungZumStand(
  g: Gremium,
  datum: string | null | undefined,
  historie: GremiumHistorie | null | undefined,
  heute: string,
): BesetzungStand {
  // Mit Historie entscheidet die Historie; ohne sie bleibt nur der Indikator
  // aus dem Index. `besetzung_seit` steht genau an den durchgehend datierten
  // Gremien (s3gremien._besetzung_seit) und ist damit derselbe Filter, den das
  // Historien-Artefakt anwendet.
  const historieMoeglich =
    !istAufgeloest(g) &&
    (historie ? historie.zeilen.length > 0 && historie.ab < heute : !!g.besetzung_seit);
  const heutigerStand = (hinweis: string | null, stichtag: string | null): BesetzungStand => ({
    stand: "heute",
    stichtag,
    gremium: g,
    titel: "Mitglieder (heutiger Stand)",
    hinweis,
    historieMoeglich,
  });

  // Kein Datum, kaputtes Datum, oder ein Datum von heute bzw. später: dann ist
  // der heutige Stand die Antwort, und es gibt nichts zu warnen.
  const istVergangen = !!datum && /^\d{4}-\d{2}-\d{2}/.test(datum) && datum < heute;
  if (!istVergangen) return heutigerStand(null, null);

  const stichtag = (datum as string).slice(0, 10);
  if (historieBelastbar(historie, stichtag)) {
    const mitglieder = mitgliederAmStichtag(historie.zeilen, stichtag);
    // Eine LEERE historische Liste wird nicht gezeigt: sie läse sich wie
    // „aufgelöst". Dann lieber der heutige Stand mit dem Warnsatz.
    if (mitglieder.length > 0) {
      return {
        stand: "historisch",
        stichtag,
        gremium: {
          ...g,
          mitglieder,
          // Bewusst LEER statt gezählt: s. FRAKTION_VORBEHALT. Die Gruppierung
          // in der Liste bleibt (mit dem Satz daneben), die Balken gehen weg.
          fraktionen: {},
          // Der heutige Vorsitz ist keine Aussage über damals, und wer damals
          // den Vorsitz führte, steht nicht in den Daten (eine gefaltete Zeile
          // trägt kein Datum je Rolle mehr, s. HistorieZeile).
          vorsitz: null,
        },
        titel: `Mitglieder am ${formatDatum(stichtag)}`,
        hinweis: mitglieder.some((m) => m.fraktion) ? FRAKTION_VORBEHALT : null,
        historieMoeglich,
      };
    }
  }
  return heutigerStand(besetzungHinweis(g, stichtag), stichtag);
}

//: So viele Mitgliedschaften müssen am selben Tag enden, damit der Tag als
//: Umbruch gilt. Gemessen am Rat einer großen Stadt: an den Wahlperiodengrenzen
//: (31.10.) enden zwei bis drei Dutzend Mitgliedschaften gleichzeitig,
//: einzelne Nachrück-Wechsel bewegen sich bei ein bis vier.
const UMBRUCH_MIN = 3;

//: So lange nach dem Umbruch darf die konstituierende Sitzung auf sich warten
//: lassen. In Niedersachsen endet die Wahlperiode am 31.10., die neuen Gremien
//: treten im November zusammen.
const UMBRUCH_NACHFOLGE_TAGE = 60;

function tagePlus(iso: string, tage: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + tage);
  return d.toISOString().slice(0, 10);
}

/** Ein Tag, an dem sich das Gremium sichtbar neu zusammensetzte. */
export type UmbruchStand = { stand: string; ausgeschieden: number };

/**
 * Stände, die die Daten selbst anbieten: Tage, an denen ein ganzer Schwung
 * Mitgliedschaften endete UND kurz darauf ein neuer Schwung begann.
 *
 * **Warum nicht „Wahlperiode 2016–2021" drüberschreiben.** Die Spalte
 * `mitgliedschaften.wahlperiode` füllt kein einziger Adapter (0 Zeilen über
 * alle Quellen, gemessen 2026-09-16); die Periode stünde also erfunden da. Der
 * Tag selbst steht dagegen in den Daten, und die Zahl daneben macht nachprüfbar,
 * warum er angeboten wird.
 *
 * **Warum die Nachfolge-Bedingung.** Ein Erhebungsabbruch sieht genauso aus wie
 * ein Umbruch: alle Mitgliedschaften enden am selben Tag. Der Unterschied ist,
 * dass danach niemand nachrückt. In der lokalen Datenbank steht genau so ein
 * Fall (alle Mitgliedschaften eines Stadtrats, an einem Tag geschlossen
 * durch `store.close_stale_mitgliedschaften`, null Nachfolger); die echten
 * Grenzen tragen rund zwei Dutzend. Ohne die Bedingung böte die Seite einen Stand an,
 * an dem der Rat scheinbar leer war.
 */
export function umbruchStaende(
  zeilen: readonly HistorieZeile[],
  heute: string,
  grenze: number = UMBRUCH_MIN,
): UmbruchStand[] {
  const enden = new Map<string, number>();
  for (const z of zeilen) {
    if (!z.bis || z.bis >= heute) continue;
    enden.set(z.bis, (enden.get(z.bis) ?? 0) + 1);
  }
  const out: UmbruchStand[] = [];
  for (const [stand, ausgeschieden] of enden) {
    if (ausgeschieden < grenze) continue;
    const bis = tagePlus(stand, UMBRUCH_NACHFOLGE_TAGE);
    const nachfolge = zeilen.some((z) => !!z.von && z.von > stand && z.von <= bis);
    if (!nachfolge) continue;
    out.push({ stand, ausgeschieden });
  }
  return out.sort((a, b) => b.stand.localeCompare(a.stand));
}
