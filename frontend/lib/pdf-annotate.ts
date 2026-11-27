// Die Suchtreffer des Viewers in die PDF-Datei schreiben.
//
// Auf dem Bildschirm sind die Markierungen ein DOM-Overlay über der gerenderten
// Seite; im Download wären sie damit nicht dabei. Dieses Modul rechnet dieselben
// Treffer ins PDF-Koordinatensystem um und stempelt sie als Rechtecke in die
// Bytes, sodass die gespeicherte Datei aussieht wie die Ansicht.

import { highlightRect, UNTERLAENGE } from "./pdf-highlight";
import type { Match } from "./pdf-find";

/** Ein Text-Item einer Seite mit voller Geometrie (pdf.js `getTextContent`). */
export type MarkierItem = {
  str: string;
  transform: number[];
  width: number;
  /** Schriftfamilie aus `textContent.styles` (z.B. "sans-serif") — für die Glyphenmessung. */
  fontFamily?: string;
};

/** Ein Rechteck im PDF-Koordinatensystem: Ursprung unten links, y zeigt nach oben. */
export type PdfRechteck = { x: number; y: number; width: number; height: number };

/** Die Markierungen genau einer Seite (`seite` 1-basiert wie im PDF). */
export type SeitenMarkierung = { seite: number; rechtecke: PdfRechteck[] };

/**
 * Rechnet die Treffer der Findbar in Rechtecke im PDF-Koordinatensystem um.
 *
 * Dieselbe Arithmetik wie auf dem Bildschirm, nur ohne die Viewport-Matrix: der
 * Viewer übergibt `Util.transform(viewport.transform, item.transform)` und
 * bekommt CSS-Pixel mit y nach UNTEN, hier geht die rohe Item-Matrix hinein und
 * es kommen PDF-Punkte mit y nach OBEN heraus.
 *
 * Waagerecht ist das dasselbe Ergebnis, senkrecht kippt es: die Schrift steht
 * über der Grundlinie, auf dem Bildschirm liegt die Kästchen-Oberkante deshalb
 * bei `Grundlinie - Schrifthöhe`, im PDF liegt die UNTERkante eine Unterlänge
 * unter der Grundlinie. `highlightRect` blind zu übernehmen setzte die Markierungen eine
 * Zeile zu tief — in der Abnahme am gerenderten PDF gesehen.
 *
 * Bewusst dieselbe Näherung wie in der Ansicht (Glyphenbreiten per `messe`
 * mit der Schriftfamilie des Items, Drehung unberücksichtigt): die Datei soll
 * zeigen, was der Nutzer gesehen hat, nicht etwas Genaueres daneben.
 */
export function markierungsRechtecke(
  seitenItems: MarkierItem[][],
  matches: Match[],
  messe?: (s: string, fontFamily: string) => number
): SeitenMarkierung[] {
  const proSeite = new Map<number, PdfRechteck[]>();
  for (const m of matches) {
    const item = seitenItems[m.pageIndex]?.[m.itemIndex];
    if (!item) continue;
    const r = highlightRect(
      item.transform,
      item.width,
      item.str,
      m,
      messe && ((s) => messe(s, item.fontFamily ?? "sans-serif"))
    );
    // Flächenlose Kästchen (leeres Item, Treffer der Länge 0) wären im PDF nur
    // eine unsichtbare Zeichenanweisung — die sparen wir uns.
    if (r.width <= 0 || r.height <= 0) continue;
    const liste = proSeite.get(m.pageIndex);
    // `transform[5]` ist die Grundlinie des Items; die Unterkante liegt eine
    // Unterlänge darunter (wie auf dem Bildschirm).
    const schrifthoehe = Math.hypot(item.transform[2], item.transform[3]);
    const rechteck = {
      x: r.left,
      y: item.transform[5] - schrifthoehe * UNTERLAENGE,
      width: r.width,
      height: r.height,
    };
    if (liste) liste.push(rechteck);
    else proSeite.set(m.pageIndex, [rechteck]);
  }
  return [...proSeite.keys()]
    .sort((a, b) => a - b)
    .map((pageIndex) => ({
      seite: pageIndex + 1,
      rechtecke: proSeite.get(pageIndex) ?? [],
    }));
}

// Farbe der Markierung im PDF. Dieselben Werte wie `.pdfhl` in globals.css
// (rgba(200,150,20,.42) + mix-blend-mode:multiply) — die gespeicherte Datei
// soll aussehen wie die Ansicht, aus der sie kommt. Multiply statt einfacher
// Deckkraft, damit der markierte Text darunter lesbar bleibt.
const MARKIERUNG = { r: 200 / 255, g: 150 / 255, b: 20 / 255 };
const MARKIERUNG_DECKKRAFT = 0.42;

/**
 * Schreibt die Markierungen in die PDF-Bytes und gibt die neue Datei zurück.
 *
 * pdf-lib wird bewusst erst hier dynamisch geladen: das Paket wiegt einiges und
 * wird nur gebraucht, wenn jemand wirklich auf „Mit Markierungen speichern"
 * klickt — der Viewer selbst kommt ohne aus.
 *
 * Wirft, statt stumm etwas Kaputtes zu liefern: verschlüsselte PDFs (RIS-Häuser
 * setzen gern ein Druck-/Bearbeitungspasswort) lehnt pdf-lib ab, weil es die
 * Inhaltsströme nicht entschlüsseln kann. Der Aufrufer fällt dann auf das
 * Original zurück und sagt das auch.
 */
export async function annotierePdf(
  bytes: ArrayBuffer | Uint8Array,
  seiten: SeitenMarkierung[]
): Promise<Uint8Array> {
  const { PDFDocument, rgb, BlendMode } = await import("pdf-lib");
  const doc = await PDFDocument.load(bytes);
  const pages = doc.getPages();
  for (const s of seiten) {
    const page = pages[s.seite - 1];
    if (!page) continue;
    for (const r of s.rechtecke) {
      page.drawRectangle({
        x: r.x,
        y: r.y,
        width: r.width,
        height: r.height,
        color: rgb(MARKIERUNG.r, MARKIERUNG.g, MARKIERUNG.b),
        opacity: MARKIERUNG_DECKKRAFT,
        blendMode: BlendMode.Multiply,
      });
    }
  }
  return doc.save();
}
