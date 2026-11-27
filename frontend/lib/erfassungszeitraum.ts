// Seit wann ist ein Gebiet erfasst?
//
// Die Frage klingt nach einer Konstante („seit Juli 2025"), ist aber keine: sie
// wandert mit jedem Kommunen-Ausbau und mit jedem Archiv-Backfill. Deshalb wird
// sie aus den DATEN abgeleitet und nicht als Tabelle gepflegt, die beim nächsten
// Anschluss still veraltet — dieselbe Haltung wie bei `regionen.gebietsReiter`,
// das „erfasst" und „geplant" ebenfalls aus dem Facettenstand liest.

import { stadtFacet, type FacetInput } from "./filter-sort";

/** Schlüssel: Top-Facette (`"Melle"`), Wert: Startmonat `"JJJJ-MM"`. */
export type ErfassungsStand = Record<string, string>;

type VorlageLike = FacetInput & { freigabedatum?: string | null };
type SitzungLike = FacetInput & { sitzungsdatum?: string | null };

/**
 * Der Startmonat je Kommune.
 *
 * Gezählt werden nur Monate mit mindestens `MIN_TREFFER` Einträgen. Ein
 * einzelner Ausreißer soll den Beginn nicht bestimmen: im Sitzungs-Index stehen
 * vereinzelt Alt-Sitzungen (Melle führt eine aus 12/2023), die über die
 * Beratungsfolge oder eine Nachpflege hereingekommen sind. Sie sind erfasst,
 * aber sie sind kein Erfassungs-BEGINN.
 */
const MIN_TREFFER = 3;

export function erfassungProKommune(
  vorlagen: readonly VorlageLike[],
  sitzungen: readonly SitzungLike[],
  heute: string
): ErfassungsStand {
  const heuteMonat = heute.slice(0, 7);
  const proKommune = new Map<string, Map<string, number>>();

  const zaehle = (eintrag: FacetInput, datum: string | null | undefined) => {
    const monat = (datum ?? "").slice(0, 7);
    // Künftige Sitzungstermine sagen nichts über den Beginn des Bestands.
    if (!monat || monat > heuteMonat) return;
    const top = stadtFacet(eintrag);
    if (!top) return;
    let monate = proKommune.get(top);
    if (!monate) proKommune.set(top, (monate = new Map()));
    monate.set(monat, (monate.get(monat) ?? 0) + 1);
  };

  for (const v of vorlagen) zaehle(v, v.freigabedatum);
  for (const s of sitzungen) zaehle(s, s.sitzungsdatum);

  const stand: ErfassungsStand = {};
  for (const [top, monate] of proKommune) {
    const belegt = [...monate.entries()]
      .filter(([, n]) => n >= MIN_TREFFER)
      .map(([m]) => m)
      .sort();
    if (belegt.length > 0) stand[top] = belegt[0];
  }
  return stand;
}

/**
 * Wie weit eine Kommune vor dem typischen Beginn ihres Gebiets liegen muss,
 * damit sie als ARCHIV gilt (in Monaten).
 *
 * Zwölf Monate, weil die normale Streuung viel enger ist: Die Kommunen eines
 * Gebiets werden gemeinsam angeschlossen und dabei zwölf Monate rückwirkend
 * erfasst, ihre Startmonate liegen deshalb ein bis vier Monate auseinander
 * (gemessen am Live-Index). Ein Archiv ist etwas ganz anderes: es reicht
 * mehrere Jahre zurück. Zwischen beidem liegt genug Luft, dass die Schwelle nicht
 * wackelt.
 */
const ARCHIV_ABSTAND_MONATE = 12;

export type GebietsZeitraum = {
  /** Der typische Startmonat des Gebiets, `"JJJJ-MM"`. */
  seit: string;
  /** Kommunen, die deutlich weiter zurückreichen (Archiv), früheste zuerst. */
  archiv: { kommune: string; seit: string }[];
};

/** Monate zwischen zwei `"JJJJ-MM"`-Werten (b − a). */
function monateZwischen(a: string, b: string): number {
  const [ja, ma] = a.split("-").map(Number);
  const [jb, mb] = b.split("-").map(Number);
  return (jb - ja) * 12 + (mb - ma);
}

/**
 * Seit wann ein GEBIET erfasst ist.
 *
 * `seit` ist der MITTLERE Startmonat seiner Kommunen, nicht der früheste und
 * nicht der späteste — beide Ränder lassen sich von einem Einzelfall bewegen:
 * der früheste von einer Kommune mit Archiv, der
 * späteste von einer Kommune, deren RIS im ersten Fenster einfach nichts
 * veröffentlicht hat. Der mittlere Wert beschreibt, was für das Gebiet gilt.
 *
 * Was deutlich weiter zurückreicht, verschwindet nicht in diesem Mittel,
 * sondern wird als `archiv` eigens ausgewiesen: eine Kommune mit zwölf Jahren
 * Bestand ist die interessantere Aussage, nicht der Ausreißer, den man glättet.
 */
export function zeitraumFuerGebiet(
  stand: ErfassungsStand,
  facetten: readonly string[]
): GebietsZeitraum | null {
  const eigene = facetten
    .map((f) => ({ kommune: f, seit: stand[f] }))
    .filter((e): e is { kommune: string; seit: string } => Boolean(e.seit));
  if (eigene.length === 0) return null;

  const sortiert = [...eigene].sort((a, b) => a.seit.localeCompare(b.seit));
  // Bei gerader Anzahl der FRÜHERE der beiden mittleren Werte: „erfasst seit"
  // soll im Zweifel die weiter zurückreichende, also die vorsichtigere Aussage
  // sein.
  const seit = sortiert[Math.floor((sortiert.length - 1) / 2)].seit;
  const archiv = sortiert.filter(
    (e) => monateZwischen(e.seit, seit) >= ARCHIV_ABSTAND_MONATE
  );
  return { seit, archiv };
}

const MONATE = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

/** `"2025-08"` → `"August 2025"`. Unbrauchbares bleibt, wie es ist. */
export function monatText(monat: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(monat);
  if (!m) return monat;
  const name = MONATE[Number(m[2]) - 1];
  return name ? `${name} ${m[1]}` : monat;
}

/**
 * Die Archiv-Ausnahmen als fertiger Satz.
 *
 * Der Satz entsteht hier und nicht in der Ansicht, weil dieselbe Aussage an
 * mehreren Stellen erscheinen kann und weil die Mehrzahl-Form sonst dreimal
 * nachgebaut würde. Wiederholt wird nur der Name: „reicht zurück bis" steht
 * einmal, danach genügt „bis".
 */
export function archivSatz(archiv: GebietsZeitraum["archiv"]): string {
  if (archiv.length === 0) return "";
  const teile = archiv.map((a, i) =>
    i === 0
      ? `${a.kommune} reicht zurück bis ${monatText(a.seit)}`
      : `${a.kommune} bis ${monatText(a.seit)}`
  );
  return `${teile.join(", ")}.`;
}

/**
 * Die Archiv-Ausnahmen als Nachschlagekarte Kommune → Startmonat.
 *
 * `archivSatz` beschreibt das GEBIET in einem Satz über den Kacheln; diese
 * Karte beschriftet die einzelne KACHEL. Beides aus derselben Quelle, weil
 * sonst genau der Fehler entsteht, den `s3gremien._partei_zusatz` und
 * `aemter.py` schon einmal gekostet haben: eine Regel, mehrere Ausgabewege,
 * und nur der zuerst gebaute erbt sie.
 */
export function archivKarte(
  zeitraum: GebietsZeitraum | null
): Record<string, string> {
  const karte: Record<string, string> = {};
  for (const a of zeitraum?.archiv ?? []) karte[a.kommune] = a.seit;
  return karte;
}

/**
 * Die Beschriftung der Kachel einer Archiv-Kommune.
 *
 * Sie muss neben der Kachelzahl bestehen, und die zählt die letzten zwölf
 * Monate (`gebiet-wirkung.wirkungProKommune`). Ohne diesen Zusatz liest sich
 * die Kachel einer Archiv-Kommune wie jede andere, obwohl dahinter mehrere
 * Jahre liegen — und die Zahl selbst darf es nicht sagen, sie wäre sonst mit der
 * Legende darüber im Widerspruch.
 */
export function archivKachelText(seit: string | undefined): string | null {
  if (!seit) return null;
  return `Archiv zurück bis ${monatText(seit)}`;
}
