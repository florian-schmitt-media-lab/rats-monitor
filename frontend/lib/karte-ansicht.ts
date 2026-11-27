// Ausschnitt-Rechnung der Gebietskarte: welcher viewBox zeigt eine Box so
// groß wie möglich, ohne sie zu verzerren. Reine Funktionen, die Komponente
// misst nur das Fenster und animiert.

import type { Box } from "./karten";

/** viewBox als [x, y, breite, hoehe] in Karteneinheiten. */
export type ViewBox = [number, number, number, number];

export type Fenster = {
  breite: number;
  hoehe: number;
  /** Freizuhaltender Rand in Pixeln (Legende, Leiste über der Karte). */
  rand?: { oben: number; rechts: number; unten: number; links: number };
};

/**
 * Der viewBox, der `box` (plus `pad` als Anteil ihrer Größe) mittig und
 * unverzerrt in das Fenster einpasst. Das Seitenverhältnis des Ergebnisses ist
 * das des Fensters, damit das SVG mit `preserveAspectRatio="none"` nichts
 * verzerrt und Pixel ↔ Karte überall derselbe Faktor sind.
 */
export function passend(box: Box, fenster: Fenster, pad = 0): ViewBox {
  const W = Math.max(50, fenster.breite || 600);
  const H = Math.max(50, fenster.hoehe || 480);
  const r = fenster.rand ?? { oben: 0, rechts: 0, unten: 0, links: 0 };
  const Wi = Math.max(20, W - r.links - r.rechts);
  const Hi = Math.max(20, H - r.oben - r.unten);
  let [x0, y0, x1, y1] = box;
  const px = (x1 - x0) * pad;
  const py = (y1 - y0) * pad;
  x0 -= px;
  x1 += px;
  y0 -= py;
  y1 += py;
  let vw = Math.max(1e-6, x1 - x0);
  let vh = Math.max(1e-6, y1 - y0);
  const a = Wi / Hi;
  if (vw / vh > a) {
    const nh = vw / a;
    y0 -= (nh - vh) / 2;
    vh = nh;
  } else {
    const nw = vh * a;
    x0 -= (nw - vw) / 2;
    vw = nw;
  }
  const k = vw / Wi;
  return [x0 - r.links * k, y0 - r.oben * k, W * k, H * k].map(runde) as ViewBox;
}

const runde = (v: number) => Math.round(v * 1000) / 1000;

/** Die kleinste Box um alle; `null`, wenn es keine gibt. */
export function vereinigeBoxen(boxen: readonly Box[]): Box | null {
  if (boxen.length === 0) return null;
  let [x0, y0, x1, y1] = boxen[0];
  for (const [a, b, c, d] of boxen) {
    x0 = Math.min(x0, a);
    y0 = Math.min(y0, b);
    x1 = Math.max(x1, c);
    y1 = Math.max(y1, d);
  }
  return [x0, y0, x1, y1];
}

/** Zwischenstand einer Fahrt (`t` von 0 bis 1, weich an beiden Enden). */
export function zwischen(von: ViewBox, nach: ViewBox, t: number): ViewBox {
  const p = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  return von.map((v, i) => v + (nach[i] - v) * p) as ViewBox;
}
