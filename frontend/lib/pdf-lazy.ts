// Reine Logik des Lazy-Renderings im PDF-Viewer, aus der DOM-nahen
// Render-Orchestrierung herausgezogen und damit ohne Browser testbar.
//
// Hintergrund: Ein 150-Seiten-Protokoll komplett zu rendern dauert zu lange.
// Der Viewer baut deshalb in zwei Phasen auf — erst Platzhalter in der richtigen
// Groesse (Phase 1, damit Scrollhoehe und Spruenge von Anfang an stimmen), dann
// Canvas + TextLayer nur rund um die sichtbare Seite (Phase 2).

/** Seitenmasse in PDF-Punkten, wie sie `page.getViewport({scale:1})` liefert. */
export type Viewport = { width: number; height: number };

/** Platzhaltermasse in CSS-Pixeln. */
export type Platzhalter = { width: number; height: number };

/**
 * Phase 1: die Platzhaltermasse je Seite. Jede Seite wird auf die verfuegbare
 * Breite skaliert; die Hoehe folgt dem Seitenverhaeltnis, damit Hoch- und
 * Querformat im selben Dokument beide passen.
 */
export function placeholderHeights(
  viewports: Viewport[],
  cssWidth: number
): Platzhalter[] {
  return viewports.map((v) => ({
    width: cssWidth,
    // Ohne brauchbare Seitenbreite (defektes PDF, Messung vor dem Layout) waere
    // die Hoehe NaN/Infinity und die Scrollhoehe des Dokuments kaputt — dann
    // lieber ein quadratischer Platzhalter, der spaetestens beim Rendern
    // korrigiert wird.
    height: v.width > 0 ? (cssWidth * v.height) / v.width : cssWidth,
  }));
}

/**
 * Phase 2: welche Seitenindizes (0-basiert) rund um die sichtbare Seite
 * gerendert werden sollen. `margin` = Vorlauf in Seiten je Richtung, damit beim
 * Weiterscrollen schon etwas Gerendertes bereitsteht.
 */
export function pagesToRender(
  visibleIndex: number,
  total: number,
  margin: number
): number[] {
  const von = visibleIndex - margin;
  const bis = visibleIndex + margin;
  const out: number[] = [];
  for (let i = Math.max(0, von); i <= Math.min(total - 1, bis); i++) {
    out.push(i);
  }
  return out;
}
