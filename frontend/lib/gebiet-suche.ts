// Suche in der Gebiets-Auswahl: welche Kommunen, Mitgliedsgemeinden und nicht
// erfassten Nachbarn zu einem Suchbegriff passen. Reine Logik; Liste und Karte
// heben die Treffer hervor, die Karte fährt hin.
//
// Gesucht wird in den Kommunen des Bestands, nicht in der Kartendatei: eine
// Kommune ohne Fläche (neu erfasst, Karte noch nicht neu gebaut) muss man
// trotzdem finden. Treffer in anderen Gebieten kommen aus derselben Liste aller
// Kommunen (`GebietsDaten.kommunen`), zugeordnet über `gebietFuerFacette`.

import type { KommuneMitMitgliedern } from "./gebiet";
import { gemeindeSchluessel } from "./preferences";
import { gebietFuerFacette, type GebietKey } from "./regionen";

/** Klein, ohne Akzente und Umlautpunkte, ß als ss: „Bersenbrueck" findet „Bersenbrück". */
export function normiere(s: string): string {
  return s
    .toLowerCase()
    .replace(/ä/g, "a")
    .replace(/ö/g, "o")
    .replace(/ü/g, "u")
    .replace(/ß/g, "ss")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/ae/g, "a")
    .replace(/oe/g, "o")
    .replace(/ue/g, "u");
}

export type SuchVorschlag = { schluessel: string; name: string; unter: string };

export type SuchErgebnis<V extends SuchVorschlag = SuchVorschlag> = {
  /** Erst ab zwei Zeichen wird gesucht. */
  aktiv: boolean;
  /** Auswahl-Schlüssel der Treffer: Top-Facette, `gemeinde:<name>` oder `vs:<ags>`. */
  treffer: Set<string>;
  /** Kommunen, in denen etwas trifft (selbst oder ein Mitglied). */
  einheitenMitTreffer: Set<string>;
  /** Treffer unter den erfassten Kommunen des Gebiets. */
  eigeneZahl: number;
  /** Nicht erfasste Kommunen in der Nähe, die passen. */
  vorschlag: V[];
  /** Trifft genau eine Mitgliedsgemeinde: deren Kommune, in die die Karte hineinzoomt. */
  fokus: string | null;
};

export function sucheImGebiet<V extends SuchVorschlag>(
  q: string,
  kommunen: readonly KommuneMitMitgliedern[],
  vorschlag: readonly V[]
): SuchErgebnis<V> {
  const n = normiere(q.trim());
  const leer: SuchErgebnis<V> = {
    aktiv: false,
    treffer: new Set(),
    einheitenMitTreffer: new Set(),
    eigeneZahl: 0,
    vorschlag: [],
    fokus: null,
  };
  if (n.length < 2) return leer;

  const treffer = new Set<string>();
  const einheiten = new Set<string>();
  const mitgliedTreffer: [string, string][] = [];
  for (const { top, mitglieder } of kommunen) {
    if (normiere(top).includes(n)) {
      treffer.add(top);
      einheiten.add(top);
    }
    for (const m of mitglieder) {
      // Die Verwaltungsebene heißt wie die Kommune selbst; sie träfe immer mit.
      if (m === top || !normiere(m).includes(n)) continue;
      treffer.add(gemeindeSchluessel(m));
      einheiten.add(top);
      mitgliedTreffer.push([top, m]);
    }
  }
  const eigeneZahl = treffer.size;
  const passend = vorschlag.filter((v) => normiere(v.name).includes(n));
  for (const v of passend) treffer.add(v.schluessel);

  return {
    aktiv: true,
    treffer,
    einheitenMitTreffer: einheiten,
    eigeneZahl,
    vorschlag: passend,
    fokus: eigeneZahl === 1 && mitgliedTreffer.length === 1 ? mitgliedTreffer[0][0] : null,
  };
}

export type FremdTreffer = { name: string; art: string; gebiet: GebietKey };

const MAX_FREMD = 5;

function artVon(top: string): string {
  if (top.startsWith("Stadt ")) return "Stadt";
  if (top.startsWith("Samtgemeinde ")) return "Samtgemeinde";
  if (top.startsWith("Amt ")) return "Amt";
  if (top.startsWith("Landkreis ") || top.startsWith("Kreis ")) return "Kreisebene";
  return "Kommune";
}

/** Passende Kommunen in ANDEREN Gebieten (höchstens fünf), für „Gebiet wechseln". */
export function sucheFremd(
  q: string,
  alle: readonly KommuneMitMitgliedern[],
  gebiet: GebietKey
): FremdTreffer[] {
  const n = normiere(q.trim());
  if (n.length < 2) return [];
  const aus: FremdTreffer[] = [];
  for (const { top, mitglieder } of alle) {
    const g = gebietFuerFacette(top);
    if (g === gebiet) continue;
    if (normiere(top).includes(n)) aus.push({ name: top, art: artVon(top), gebiet: g });
    for (const m of mitglieder) {
      if (m !== top && normiere(m).includes(n)) {
        aus.push({ name: m, art: `${m.startsWith("Stadt ") ? "Stadt" : "Gemeinde"} in ${top}`, gebiet: g });
      }
    }
    if (aus.length >= MAX_FREMD) break;
  }
  return aus.slice(0, MAX_FREMD);
}
