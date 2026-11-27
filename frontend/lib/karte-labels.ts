// Welche Beschriftungen der Gebietskarte stehen dürfen, ohne sich zu
// überdecken. Gierig nach Rang (in der Regel die Flächengröße): eine große
// Gemeinde behält ihren Namen, eine kleine daneben verliert ihn und bleibt per
// Überfahren, Tooltip und Liste lesbar. Erzwungene Labels (überfahren,
// Suchtreffer) stehen immer, die anderen weichen ihnen aus.

/** Ein Label in Pixeln des Fensters, `x`/`y` ist die Mitte. */
export type LabelKandidat = {
  schluessel: string;
  x: number;
  y: number;
  breite: number;
  hoehe: number;
  rang: number;
  immer?: boolean;
};

type Rechteck = [number, number, number, number];

const RAND = 2;

export function platziereLabels(
  kandidaten: readonly LabelKandidat[],
  fenster: { breite: number; hoehe: number },
  belegt: readonly Rechteck[] = []
): Set<string> {
  const frei: Rechteck[] = [...belegt];
  const kollidiert = (r: Rechteck) =>
    frei.some((b) => r[0] < b[2] && r[2] > b[0] && r[1] < b[3] && r[3] > b[1]);
  const rechteck = (k: LabelKandidat): Rechteck => [
    k.x - k.breite / 2 - RAND,
    k.y - k.hoehe / 2 - RAND,
    k.x + k.breite / 2 + RAND,
    k.y + k.hoehe / 2 + RAND,
  ];
  const imFenster = (k: LabelKandidat) =>
    k.x + k.breite / 2 > 0 && k.x - k.breite / 2 < fenster.breite && k.y > 0 && k.y < fenster.hoehe;

  const sichtbar = new Set<string>();
  const reihe = [...kandidaten].sort(
    (a, b) => Number(b.immer === true) - Number(a.immer === true) || b.rang - a.rang
  );
  for (const k of reihe) {
    if (!imFenster(k)) continue;
    const r = rechteck(k);
    if (!k.immer && kollidiert(r)) continue;
    frei.push(r);
    sichtbar.add(k.schluessel);
  }
  return sichtbar;
}
