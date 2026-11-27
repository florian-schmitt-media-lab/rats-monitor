// Reine Helfer der Explorer-Filterleiste (Knöpfe mit Aufklapper über der
// Trefferliste). Was ein Knopf als Wert zeigt und wie die Suchlisten von
// Gremium und Dienststelle filtern, steht hier statt in der Ansicht.

import type { FilterOption } from "./filter-sort";
import { RANGE_PRESETS, activePreset } from "./date-presets";
import { formatRangeLabel } from "./calendar";

/** „Antrag +2“: der erste Wert, der Rest als Zahl. Leer bei leerer Liste. */
export function mitMehr(werte: readonly string[]): string {
  if (!werte.length) return "";
  return werte[0] + (werte.length > 1 ? ` +${werte.length - 1}` : "");
}

/**
 * Optionen einer Suchliste (Gremium, Dienststelle) auf den Suchbegriff
 * eingrenzen: jedes Wort muss im Namen oder in der Kommune vorkommen.
 */
export function sucheOptionen(optionen: readonly FilterOption[], suche: string): FilterOption[] {
  const woerter = grundform(suche).split(/\s+/).filter(Boolean);
  if (!woerter.length) return [...optionen];
  return optionen.filter((o) => {
    const text = grundform(`${o.name} ${o.stadt}`);
    return woerter.every((w) => text.includes(w));
  });
}

/**
 * Ein Kommunen-Chip, den die Suche stehen lässt. `ueber` nennt die
 * Mitgliedsgemeinden, über die er gefunden wurde — leer, wenn der Name selbst
 * passt. Sonst stünde bei „Stadt Eichendorf“ kommentarlos „Samtgemeinde Lindental“ da.
 */
export type KommunenTreffer = { kommune: string; ueber: string[] };

/**
 * Chips des Kommunen-Aufklappers auf den Suchbegriff eingrenzen: jedes Wort
 * muss im Namen vorkommen, oder im Namen samt einer Mitgliedsgemeinde
 * (Samtgemeinde, Amt). Reihenfolge wie übergeben.
 */
export function sucheKommunen(
  chips: readonly string[],
  suche: string,
  membersOf: (kommune: string) => string[],
): KommunenTreffer[] {
  // „SG“ ist in der Redaktion die übliche Kurzform für „Samtgemeinde“.
  const woerter = grundform(suche)
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => (w === "sg" ? "samtgemeinde" : w));
  const passt = (text: string) => {
    const g = grundform(text);
    return woerter.every((w) => g.includes(w));
  };
  // Ein, zwei Buchstaben stehen in fast jedem Gemeindenamen: Dann hinge an
  // jeder Samtgemeinde die halbe Mitgliederliste.
  const mitMitgliedern = woerter.join("").length >= 3;
  const treffer: KommunenTreffer[] = [];
  for (const kommune of chips) {
    if (passt(kommune)) {
      treffer.push({ kommune, ueber: [] });
      continue;
    }
    if (!mitMitgliedern) continue;
    const ueber = membersOf(kommune).filter((m) => m !== kommune && passt(`${kommune} ${m}`));
    if (ueber.length) treffer.push({ kommune, ueber });
  }
  return treffer;
}

/** Kleinbuchstaben ohne Akzente: „Städtebau“ findet sich auch als „stadtebau“. */
function grundform(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("de");
}

/** Wert des Zeitraum-Knopfs: Name der Pille („3 Monate“), sonst die Grenzen. Leer ohne Zeitraum. */
export function zeitraumKurz(mfrom: string, mto: string, heute: Date): string {
  if (!mfrom && !mto) return "";
  const key = activePreset(mfrom, mto, heute);
  const pille = RANGE_PRESETS.find((p) => p.key === key);
  return pille ? pille.label : formatRangeLabel(mfrom, mto);
}

/**
 * Waagerechte Lage eines Aufklapp-Fensters relativ zur linken Kante seines
 * Knopfs, in CSS-Pixeln. Das Fenster hängt am Knopf (links- oder
 * rechtsbündig) und wird nur so weit verschoben, dass es in der Leiste
 * bleibt; ist es breiter als die Leiste, beginnt es an deren linker Kante.
 * Alle Rechteck-Maße sind Bildschirm-Pixel, `zoom` ist der Seiten-Zoom.
 */
export function fensterVersatz({
  knopf,
  leiste,
  breite,
  rechtsbuendig,
  zoom,
}: {
  knopf: { left: number; right: number };
  leiste: { left: number; right: number };
  breite: number;
  rechtsbuendig: boolean;
  zoom: number;
}): number {
  const wunsch = rechtsbuendig ? knopf.right - breite : knopf.left;
  const links = Math.max(leiste.left, Math.min(wunsch, leiste.right - breite));
  return (links - knopf.left) / zoom;
}
