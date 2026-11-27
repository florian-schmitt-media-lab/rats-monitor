import { describe, it, expect } from "vitest";
import { annotierePdf, markierungsRechtecke } from "./pdf-annotate";

/** Ein winziges zweiseitiges PDF als Prüfstück. */
async function testPdf(): Promise<Uint8Array> {
  const { PDFDocument } = await import("pdf-lib");
  const doc = await PDFDocument.create();
  doc.addPage([595, 842]);
  doc.addPage([595, 842]);
  return doc.save();
}

/** Die Zeichenbefehle einer Seite im Klartext (pdf-lib komprimiert beim Speichern). */
async function seitenInhalt(bytes: Uint8Array, seite: number): Promise<string> {
  const { PDFDocument, PDFArray, PDFRawStream, decodePDFRawStream } = await import(
    "pdf-lib"
  );
  const doc = await PDFDocument.load(bytes);
  const contents = doc.getPage(seite - 1).node.Contents();
  const streams =
    contents instanceof PDFArray
      ? contents.asArray().map((ref) => doc.context.lookup(ref))
      : [contents];
  let out = "";
  for (const s of streams) {
    if (s instanceof PDFRawStream) {
      out += new TextDecoder("latin1").decode(decodePDFRawStream(s).decode());
    }
  }
  return out;
}

// Ein Text-Item mit einer bequemen Geometrie: Schrifthöhe 10, Ursprung (100|200),
// 8 Zeichen auf 80 Einheiten Breite -> 10 Einheiten je Zeichen.
const ITEM = { str: "Ostvirtl", transform: [10, 0, 0, 10, 100, 200], width: 80 };

describe("markierungsRechtecke", () => {
  it("rechnet einen Treffer in ein Rechteck im PDF-Koordinatensystem um", () => {
    const seiten = markierungsRechtecke(
      [[ITEM]],
      [{ pageIndex: 0, itemIndex: 0, start: 2, end: 5 }]
    );
    // y zählt im PDF von UNTEN und die Schrift steht ÜBER der Grundlinie: die
    // Grundlinie liegt auf 200, das Kästchen reicht von 198 (eine Unterlänge
    // darunter) bis 210. (Auf dem Bildschirm zeigt y nach unten, dort ist es
    // genau andersherum.)
    expect(seiten).toEqual([
      { seite: 1, rechtecke: [{ x: 120, y: 198, width: 30, height: 12 }] },
    ]);
  });

  it("misst Glyphenbreiten mit der Schriftfamilie des Items", () => {
    const familien: string[] = [];
    const seiten = markierungsRechtecke(
      [[{ str: "iiMM", transform: [10, 0, 0, 10, 100, 200], width: 40, fontFamily: "serif" }]],
      [{ pageIndex: 0, itemIndex: 0, start: 2, end: 4 }],
      (s, familie) => {
        familien.push(familie);
        return [...s].reduce((sum, ch) => sum + (ch === "i" ? 2 : 8), 0);
      }
    );
    expect(familien.every((f) => f === "serif")).toBe(true);
    expect(seiten).toEqual([
      { seite: 1, rechtecke: [{ x: 108, y: 198, width: 32, height: 12 }] },
    ]);
  });

  it("gruppiert je Seite und gibt die Seiten aufsteigend zurück", () => {
    const seiten = markierungsRechtecke(
      [[ITEM], [ITEM], [ITEM]],
      [
        { pageIndex: 2, itemIndex: 0, start: 0, end: 1 },
        { pageIndex: 0, itemIndex: 0, start: 0, end: 1 },
        { pageIndex: 2, itemIndex: 0, start: 3, end: 4 },
      ]
    );
    expect(seiten.map((s) => s.seite)).toEqual([1, 3]);
    expect(seiten[1].rechtecke).toHaveLength(2);
  });

  it("überspringt Treffer ohne Item und solche ohne Fläche", () => {
    // Ein leeres Item hat keine Zeichenbreite -> das Rechteck wäre 0 breit und
    // im PDF nur eine unsichtbare Zeichenanweisung. Gleiches gilt für einen
    // Treffer, dessen Item es auf der Seite gar nicht (mehr) gibt.
    const seiten = markierungsRechtecke(
      [[{ str: "", transform: [10, 0, 0, 10, 0, 10], width: 0 }]],
      [
        { pageIndex: 0, itemIndex: 0, start: 0, end: 0 },
        { pageIndex: 0, itemIndex: 7, start: 0, end: 3 },
        { pageIndex: 9, itemIndex: 0, start: 0, end: 3 },
      ]
    );
    expect(seiten).toEqual([]);
  });
});

describe("annotierePdf", () => {
  it("stempelt die Rechtecke an die berechnete Stelle in die PDF-Bytes", async () => {
    const out = await annotierePdf(await testPdf(), [
      { seite: 1, rechtecke: [{ x: 120, y: 190, width: 30, height: 10 }] },
    ]);
    const { PDFDocument } = await import("pdf-lib");
    const doc = await PDFDocument.load(out);
    // Das Dokument bleibt, was es war: gleiche Seitenzahl, gleiches Format.
    expect(doc.getPageCount()).toBe(2);
    expect(doc.getPage(0).getSize()).toEqual({ width: 595, height: 842 });
    // Und der Zeichenbefehl steht mit genau den übergebenen Koordinaten drin.
    const inhalt = await seitenInhalt(out, 1);
    expect(inhalt).toContain("1 0 0 1 120 190 cm");
    expect(inhalt).toContain("30 10 l");
    // Seite 2 hatte keine Treffer und bleibt unangetastet.
    expect(await seitenInhalt(out, 2)).not.toContain("cm");
  });

  it("überspringt Seitenzahlen, die es im Dokument nicht gibt", async () => {
    const out = await annotierePdf(await testPdf(), [
      { seite: 99, rechtecke: [{ x: 10, y: 10, width: 5, height: 5 }] },
    ]);
    const { PDFDocument } = await import("pdf-lib");
    expect((await PDFDocument.load(out)).getPageCount()).toBe(2);
  });

  it("wirft, wenn die Bytes kein lesbares PDF sind", async () => {
    // Der Aufrufer soll das merken und auf das Original zurückfallen, statt eine
    // stumm kaputte Datei im Download-Ordner zu hinterlassen.
    await expect(
      annotierePdf(new TextEncoder().encode("kein PDF"), [])
    ).rejects.toThrow();
  });
});
