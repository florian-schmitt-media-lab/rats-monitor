// Relativer Import (nicht "@/lib/…"): der Alias ist nur fuer den Typecheck
// verdrahtet, Vitest loest ihn nicht auf (Konvention wie text-sidecar.ts).
import { findHighlights } from "./pdf-highlight";

// Was der PDF-Viewer anzeigt, wenn eine Suche im Dokument nichts findet.
// Zwei Faelle, die der Nutzer klar unterscheiden koennen muss: Das Dokument
// hat gar keinen Text (Scan -> Markieren ist prinzipiell unmoeglich, dafuer
// gibt es die OCR-Textfassung) oder es hat Text, nur eben nicht den gesuchten.

/**
 * Schwelle fuer die Scan-Erkennung: Zeichen im TextLayer UEBER ALLE SEITEN.
 * Bewusst dokumentweit und nicht seitenweise — eine einzelne leere Seite (Deckblatt,
 * Trennblatt) gibt es auch in Text-PDFs, das waere geraten. Umgekehrt tragen auch
 * reine Scans oft ein paar Zeichen (Stempel-Text, eingebettete Kopfzeile, ein
 * OCR-Schnipsel der Scan-Software), weshalb die Grenze nicht bei 0 liegt.
 */
export const SCAN_TEXT_SCHWELLE = 200;

export type PdfEmptyState = "scan" | "kein-treffer" | null;

export function emptyStateFor(
  totalChars: number,
  matchCount: number,
  term: string
): PdfEmptyState {
  if (!term.trim()) return null;
  if (matchCount > 0) return null;
  return totalChars < SCAN_TEXT_SCHWELLE ? "scan" : "kein-treffer";
}

// --- Textfassung (OCR-Sidecar) ----------------------------------------------
// Die Fundstellen im reinen Text markieren. Gematcht wird ueber genau denselben
// Matcher wie im PDF (findHighlights), nur mit dem ganzen Text als EINEM
// TextItem — so erbt die Textfassung die Diakritika-/Whitespace-Toleranz des
// Viewers, statt sie ein zweites Mal (und dann anders) zu implementieren.

/** Ein Fundstellen-Bereich im Text: [start, end). */
export type TextRange = { start: number; end: number };

/** Ein Textstueck der aufbereiteten Anzeige; `hit` = markieren. */
export type TextSegment = { text: string; hit: boolean };

export function plainTextMatches(text: string, terms: string[]): TextRange[] {
  const hits = findHighlights([{ str: text }], terms);
  // Ueberlappende/anschliessende Treffer (mehrere Begriffe, Teilwoerter)
  // zusammenlegen, sonst zerfiele die Anzeige in doppelte Markierungen.
  const sortiert = [...hits].sort((a, b) => a.start - b.start);
  const out: TextRange[] = [];
  for (const h of sortiert) {
    const letzter = out[out.length - 1];
    if (letzter && h.start <= letzter.end) {
      letzter.end = Math.max(letzter.end, h.end);
      continue;
    }
    out.push({ start: h.start, end: h.end });
  }
  return out;
}

export function highlightPlainText(
  text: string,
  terms: string[]
): TextSegment[] {
  return segmentsFor(text, plainTextMatches(text, terms));
}

/** Platzhalter fuer weggelassene Textteile. */
export const KUERZUNGS_MARKER = "…";

/** Standard-Umfeld je Fundstelle in Zeichen (grob ein Absatz). */
export const EXCERPT_KONTEXT = 300;

export type TextExcerpt = {
  /** Fertig markierte Stuecke inkl. Kuerzungs-Marker, direkt renderbar. */
  segments: TextSegment[];
  /** true, wenn etwas weggelassen wurde ("gesamten Text zeigen" anbieten). */
  gekuerzt: boolean;
};

/**
 * Ein 200-Seiten-OCR-Text ist als Ganzes unbrauchbar. Deshalb je Fundstelle ein
 * Fenster von `kontext` Zeichen davor und danach; ueberlappende Fenster fallen
 * zusammen, Weggelassenes wird durch einen Marker sichtbar gemacht.
 * OHNE Treffer bleibt nur der Anfang des Textes (ein Fenster) — es gibt keine
 * Stelle, auf die man zoomen koennte.
 */
export function textExcerpt(
  text: string,
  matches: TextRange[],
  kontext: number = EXCERPT_KONTEXT
): TextExcerpt {
  const fenster: TextRange[] = [];
  if (matches.length === 0) {
    fenster.push({ start: 0, end: Math.min(text.length, kontext * 2) });
  }
  for (const m of matches) {
    const start = Math.max(0, m.start - kontext);
    const end = Math.min(text.length, m.end + kontext);
    const letztes = fenster[fenster.length - 1];
    if (letztes && start <= letztes.end) {
      letztes.end = Math.max(letztes.end, end);
      continue;
    }
    fenster.push({ start, end });
  }

  const segments: TextSegment[] = [];
  let gekuerzt = false;
  fenster.forEach((f, i) => {
    const vorher = i === 0 ? 0 : fenster[i - 1].end;
    if (f.start > vorher) {
      gekuerzt = true;
      segments.push({ text: KUERZUNGS_MARKER, hit: false });
    }
    // Treffer innerhalb dieses Fensters auf Fenster-Koordinaten umrechnen.
    const lokal = matches
      .filter((m) => m.start >= f.start && m.end <= f.end)
      .map((m) => ({ start: m.start - f.start, end: m.end - f.start }));
    segments.push(...segmentsFor(text.slice(f.start, f.end), lokal));
  });
  const ende = fenster.length ? fenster[fenster.length - 1].end : 0;
  if (ende < text.length) {
    gekuerzt = true;
    segments.push({ text: KUERZUNGS_MARKER, hit: false });
  }
  return { segments, gekuerzt };
}

function segmentsFor(text: string, ranges: TextRange[]): TextSegment[] {
  const out: TextSegment[] = [];
  let pos = 0;
  for (const r of ranges) {
    if (r.start > pos) out.push({ text: text.slice(pos, r.start), hit: false });
    out.push({ text: text.slice(r.start, r.end), hit: true });
    pos = r.end;
  }
  if (pos < text.length) out.push({ text: text.slice(pos), hit: false });
  return out;
}
