// Wohin nach einem Klick gescrollt wird, damit ein Ziel direkt unter dem
// klebenden Kopf steht (Kopfleiste, `--kopf-hoehe`).
//
// Anlass: Auf Heute scrollte der Klick auf eine Zahl im Besuchssatz per
// `scrollIntoView({ block: "nearest" })` zum Feed. Der Feed ist höher als das
// Fenster, „nearest" scrollte deshalb trotzdem, und das Auswahl-Band mit dem
// Rückweg lag danach unter dem Kopf, unsichtbar (Abnahme 2026-09-29).

/**
 * Die Scroll-Strecke (für `window.scrollBy`), oder `null`, wenn der Anfang
 * des Ziels schon im Bild ist.
 *
 * Alle Werte in Viewport-Pixeln, wie `getBoundingClientRect` sie liefert:
 * `anfang` ist die Oberkante des Ziels, `kopfUnten` die Unterkante des
 * klebenden Kopfs. Als „im Bild" zählt der Anfang nur, wenn unter ihm noch
 * etwas Platz ist (`abstand` × 4), sonst klebte er am unteren Rand.
 */
export function scrollVersatz({
  anfang,
  kopfUnten,
  fensterHoehe,
  abstand,
}: {
  anfang: number;
  kopfUnten: number;
  fensterHoehe: number;
  abstand: number;
}): number | null {
  const sichtbar = anfang >= kopfUnten && anfang <= fensterHoehe - abstand * 4;
  return sichtbar ? null : anfang - kopfUnten - abstand;
}
