// Glyphenbreiten fuer die Markierungs-Rechtecke (nur im Browser).
//
// pdf.js liefert je Text-Item nur die Gesamtbreite. Der TextLayer verteilt sie
// per Canvas-`measureText` in der Ersatzschrift des Items (`styles[fontName]
// .fontFamily`, meist "sans-serif") auf die Zeichen — dieselbe Messung hier,
// damit die Markierung genau unter dem markierbaren Text liegt.

const GROESSE_PX = 100;

let ctx: CanvasRenderingContext2D | null | undefined;

/** Breite von `s` in `fontFamily` bei fester Groesse; 0, wenn kein Canvas da ist. */
export function messeText(s: string, fontFamily: string): number {
  if (ctx === undefined) {
    ctx = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
  }
  if (!ctx || !s) return 0;
  ctx.font = `${GROESSE_PX}px ${fontFamily}`;
  return ctx.measureText(s).width;
}
