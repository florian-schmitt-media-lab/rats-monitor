// Die Sitzverteilung eines Rats als Halbrund (Parlamentsdiagramm) und der Satz
// darüber. Reine Geometrie und Arithmetik; welche Fraktion wie viele Sitze hat,
// kommt aus data/raete.json (Python: raete.py).

import type { RatFraktion } from "./mandatstraeger";

export type Punkt = { x: number; y: number };

/**
 * Sitzpositionen in einem Halbkreis mit Radius 1 um (0, 0), y nach oben
 * negativ (SVG). Mehrere Reihen, jede mit so vielen Sitzen, wie ihr Umfang
 * hergibt; zurück kommen die Punkte von links nach rechts nach Winkel
 * sortiert, damit eine Fraktion einen zusammenhängenden Keil bildet.
 */
export function halbrund(sitze: number): Punkt[] {
  if (sitze <= 0) return [];
  const reihen = Math.max(1, Math.min(8, Math.round(Math.sqrt(sitze / 3))));
  const innen = 0.4;
  const radien = Array.from({ length: reihen }, (_, i) =>
    reihen === 1 ? 0.7 : innen + ((1 - innen) * i) / (reihen - 1),
  );
  const summe = radien.reduce((a, r) => a + r, 0);
  // Sitze je Reihe proportional zum Radius; Rundungsrest an die äußeren.
  const jeReihe = radien.map((r) => Math.floor((sitze * r) / summe));
  let rest = sitze - jeReihe.reduce((a, n) => a + n, 0);
  for (let i = reihen - 1; rest > 0; i = (i - 1 + reihen) % reihen, rest--) jeReihe[i]++;
  const punkte: (Punkt & { w: number })[] = [];
  radien.forEach((r, i) => {
    const n = jeReihe[i];
    for (let k = 0; k < n; k++) {
      const w = n === 1 ? Math.PI / 2 : Math.PI - (Math.PI * k) / (n - 1);
      punkte.push({ x: r * Math.cos(w), y: -r * Math.sin(w), w });
    }
  });
  return punkte.sort((a, b) => b.w - a.w || a.x - b.x).map(({ x, y }) => ({ x, y }));
}

export function mehrheitsSatz(
  fraktionen: readonly RatFraktion[],
  sitze: number,
): { fett: string; rest: string } | null {
  if (!fraktionen.length || sitze <= 0) return null;
  const groesste = [...fraktionen].sort((a, b) => b.sitze - a.sitze)[0];
  const noetig = Math.floor(sitze / 2) + 1;
  return {
    fett: `Größte Fraktion ist ${groesste.label} mit ${groesste.sitze} von ${sitze} Sitzen.`,
    rest:
      `Für eine absolute Mehrheit braucht es ${noetig} Stimmen, ` +
      (groesste.sitze >= noetig ? `${groesste.label} hat sie allein.` : "keine Fraktion hat sie allein."),
  };
}
