// Die klebende Knopfleiste der Vorlagen-Karte (VorlageCard, `.card-leiste`).
//
// Ist das PDF aufgeklappt, klebt nur noch diese schmale Leiste unter der
// Kopfleiste; Titel und Kurzzusammenfassung scrollen normal weg. Sobald die
// Leiste tatsächlich klebt, zeigt sie statt der Knöpfe eine Kompaktzeile mit
// Titel — vorher stünde der Titel doppelt da.
//
// „Klebt" wird über eine Marke direkt VOR der Leiste gemessen: Im Fluss liegt
// die Leiste unmittelbar unter der Marke; klebt sie, ist die Marke über sie
// hinweg nach oben gescrollt. Beide Werte kommen aus getBoundingClientRect und
// stehen damit im selben Koordinatenraum — der Seiten-`zoom` (Textgröße)
// kürzt sich heraus, eine feste Pixelschwelle wie die Kopfleistenhöhe käme
// dagegen bei jeder Stufe anders heraus.

/** Klebt die Leiste gerade? Rundungsreste unter einem Pixel zählen nicht. */
export function leisteKlebt(pos: { markeUnten: number; leisteOben: number }): boolean {
  return pos.markeUnten < pos.leisteOben - 1;
}

/**
 * Klassen der Karte aus dem Leisten-Zustand. Drei Stufen, weil sie Verschiedenes
 * tragen: `is-expanded` macht die Leiste sticky (PDF ODER Anlagen/Beratungsfolge
 * offen), `leiste-angeheftet` färbt sie, sobald sie tatsächlich klebt, und
 * `leiste-klebt` tauscht die Knöpfe gegen die Kompaktzeile, was nur bei offenem
 * PDF Sinn hat. Ein stehengebliebener Messwert zählt nach dem Zuklappen nicht.
 */
export function leisteKlassen(z: { pdfOpen: boolean; extraOffen: boolean; klebt: boolean }): string {
  const offen = z.pdfOpen || z.extraOffen;
  if (!offen) return "";
  if (!z.klebt) return " is-expanded";
  return ` is-expanded leiste-angeheftet${z.pdfOpen ? " leiste-klebt" : ""}`;
}

/** Beschriftung des PDF-Knopfs: „Vorlage (PDF)" bzw. der Doktyp eines Sitzungsdokuments. */
export function pdfKnopfLabel(e: { art: "vorlage" | "sitzungsdokument"; doktyp: string }): string {
  return e.art === "vorlage" ? "Vorlage (PDF)" : `${e.doktyp} (PDF)`;
}

/**
 * Beschriftung des Knopfs für Anlagen und Beratungsfolge, oder null, wenn es
 * beides nicht gibt (dann gibt es auch keinen Knopf).
 */
export function extraLabel(anlagen: number, hatBeratungen: boolean): string | null {
  const teile = [
    anlagen > 0 ? `${anlagen} ${anlagen === 1 ? "Anlage" : "Anlagen"}` : "",
    hatBeratungen ? "Beratungsfolge" : "",
  ].filter(Boolean);
  return teile.length > 0 ? teile.join(" · ") : null;
}
