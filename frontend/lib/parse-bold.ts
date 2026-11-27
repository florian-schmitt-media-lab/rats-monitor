// Zerlegt einen Text mit **fett**-Markierungen (die einzige Markdown-Syntax, die
// unsere Kurzzusammenfassungen nutzen) in Segmente. Rendern uebernimmt der
// Aufrufer als echte React-Elemente (<strong> vs. Text) — analog zu splitSnippet
// in fulltext-search.ts. So bleibt der Text HTML-escaped (kein
// dangerouslySetInnerHTML), auch wenn der generierte Zusammenfassungstext mal
// unerwartete Zeichen enthaelt.
export type BoldSegment = { text: string; bold: boolean };

export function parseBold(text: string): BoldSegment[] {
  // Split am **...**-Paar mit Capture-Group: gerade Indizes = Klartext,
  // ungerade Indizes = der eingefasste Fett-Inhalt (analog zum highlight()-
  // Muster im Explorer). Leere Segmente (z. B. zwei Fettungen direkt
  // hintereinander) werden verworfen.
  const parts = text.split(/\*\*(.+?)\*\*/);
  const segs: BoldSegment[] = [];
  for (let i = 0; i < parts.length; i++) {
    const chunk = parts[i];
    if (!chunk) continue;
    segs.push({ text: chunk, bold: i % 2 === 1 });
  }
  return segs;
}
