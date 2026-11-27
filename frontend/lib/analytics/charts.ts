// Reine Balkendiagramm-Geometrie. Kein DOM, keine Library. Zwei Formen:
//  - vertikal (Tagesreihe): FESTE Balkenbreite (kein Stretch auf
//    Containerbreite -> Text/Balken bleiben bei 1 wie bei 90 Tagen lesbar), plus
//    die berechnete Inhaltsbreite, damit das SVG in Pixeln (1:1) gerendert und
//    bei Bedarf horizontal gescrollt werden kann.
//  - horizontal (Kategorien): nur der Balkenanteil value/max als reine Zahl; die
//    Zeilen selbst baut BarChart als HTML (keine kollidierenden SVG-Achsenlabels).
//
// **Der Stapel ist seit v2 weg.** Bis dahin trug jeder Balken zwei Segmente,
// „anonym" und „eingeloggt". Seit die App komplett anmeldepflichtig ist, gibt es
// keine anonymen Besuche mehr; das untere Segment war dauerhaft null und die
// Legende behauptete eine Unterscheidung, die es nicht mehr gibt. Ein Balken,
// ein Wert.

export type Bar = { x: number; width: number; y: number; height: number };

export type VBarDims = {
  height: number;
  barWidth: number; // feste Balkenbreite (die "Kappe") — nie gestreckt
  gap: number;
};

export function computeBars(
  werte: number[],
  dims: VBarDims,
): { bars: Bar[]; maxValue: number; contentWidth: number } {
  const maxValue = werte.reduce((m, v) => Math.max(m, v), 0);
  const step = dims.barWidth + dims.gap;
  const scale = (v: number) => (maxValue > 0 ? (v / maxValue) * dims.height : 0);
  const contentWidth =
    werte.length > 0 ? werte.length * dims.barWidth + (werte.length - 1) * dims.gap : 0;

  const bars = werte.map((v, i) => {
    const hoehe = scale(v);
    return {
      x: i * step,
      width: dims.barWidth,
      // Die Grundlinie liegt unten; ein Balken wächst nach oben.
      y: dims.height - hoehe,
      height: hoehe,
    };
  });
  return { bars, maxValue, contentWidth };
}

// Anteil eines Wertes am Maximum (0..1). Bei Maximum 0 -> 0 (keine Division).
export function barFraction(value: number, max: number): number {
  if (max <= 0) return 0;
  const f = value / max;
  return f < 0 ? 0 : f > 1 ? 1 : f;
}
