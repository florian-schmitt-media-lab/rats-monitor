// Reine, framework-agnostische Highlight-Logik fuer den PDF-Viewer.
// Bekommt die Text-Layer-Items einer PDF-Seite (pdf.js `getTextContent().items`,
// hier nur das `str`-Feld noetig) plus eine Liste zu markierender Begriffe und
// liefert pro Item die Zeichen-Bereiche, die ein Treffer ueberdeckt. Der Viewer
// macht daraus die farbigen Overlay-Rechtecke.

export type TextItem = { str: string };

// Ein Treffer-Bereich innerhalb genau eines Items: [start, end) in item.str.
export type ItemHighlight = { itemIndex: number; start: number; end: number };

// Ein Highlight-Rechteck in Canvas-Pixeln (CSS-Koordinaten der Seite).
export type Rect = { left: number; top: number; width: number; height: number };

// Misst die Breite eines Strings in beliebigen, aber festen Einheiten (z.B.
// Canvas `measureText` bei fester Schriftgroesse). Nur Verhaeltnisse zaehlen.
export type TextMeasure = (s: string) => number;

// Wie weit das Kaestchen unter die Grundlinie reicht, als Anteil der
// Schrifthoehe: etwa eine Unterlaenge (g/p/q). Endete es auf der Grundlinie,
// klebte es unten am Text und wirkte nach oben verrutscht.
export const UNTERLAENGE = 0.2;

// Rechnet einen Treffer-Bereich in ein Pixel-Rechteck um. Reine Arithmetik,
// entkoppelt vom DOM/pdf.js: `transform` = pdfjs.Util.transform(viewport, item),
// `itemWidthPx` = item.width * scale. Mit `measure` sitzen die Kanten nach den
// gemessenen Glyphenbreiten (Anteil des Praefixes an der Gesamtbreite, skaliert
// auf die echte Item-Breite — wie der pdf.js-TextLayer). Ohne Messung, oder wenn
// sie nichts liefert, gleichverteilt: bei Proportionalschrift verrutscht das
// merklich, "in der Markthalle" markierte erst ab dem halben "M".
export function highlightRect(
  transform: number[],
  itemWidthPx: number,
  str: string,
  hit: { start: number; end: number },
  measure?: TextMeasure
): Rect {
  const fontHeight = Math.hypot(transform[2], transform[3]);
  const gesamt = measure ? measure(str) : 0;
  const anteil =
    gesamt > 0
      ? (i: number) => measure!(str.slice(0, i)) / gesamt
      : (i: number) => (str.length ? i / str.length : 0);
  const x0 = anteil(hit.start) * itemWidthPx;
  const x1 = anteil(hit.end) * itemWidthPx;
  return {
    left: transform[4] + x0,
    top: transform[5] - fontHeight,
    width: x1 - x0,
    height: fontHeight * (1 + UNTERLAENGE),
  };
}

// Faltet Diakritika GENAU wie der Volltext-Index (SQLite FTS5
// `unicode61 remove_diacritics 2`): ä->a, ö->o, ü->u, ß->ss, é->e … Ein
// Original-Zeichen kann in mehrere gefaltete Zeichen zerfallen (ß->ss) oder in
// keins (reine Combining-Marks). Immer klein geschrieben (case-insensitiv).
function foldChar(ch: string): string {
  const lower = ch.toLowerCase();
  // ß zerlegt NFD nicht selbst; der Index faltet es aber auf "ss".
  if (lower === "ß") return "ss";
  // Weiches Trennzeichen (U+00AD): im PDF unsichtbar, im Textlayer aber da.
  // Faellt komplett weg (Laenge 0) — `buildPageIndex`/`map` tragen das, weil
  // sie ohnehin je Original-Zeichen 0..n gefaltete Zeichen anhaengen.
  if (lower === "\u00ad") return "";
  // NFD trennt z.B. "ä" in "a" + Combining-Diaeresis; die Marks entfernen.
  return lower.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

function foldStr(s: string): string {
  let out = "";
  for (const ch of s) out += foldChar(ch);
  return out;
}

// Vorbereiteter Such-Heuhaufen einer Seite: Items zum Gesamtstring verkettet
// (offsets = Startindex je Item, damit Treffer auch dann gefunden werden, wenn
// pdf.js sie ueber zwei benachbarte Items aufgeteilt hat) + diakritik-gefaltete
// Kopie (hay) mit Rueckabbildung map[gefalteter Index] -> Original-Index in
// `full`. So matchen wir diakritik-unabhaengig (wie der FTS-Index), koennen die
// Fundstelle aber exakt auf Original-Zeichen-Indizes zuruecksetzen — auch wenn
// das Falten die Laenge veraendert (ß->ss) —, damit die Rechtecke sitzen.
type PageIndex = { offsets: number[]; full: string; hay: string; map: number[] };

// Virtueller Trenner an Item-Grenzen ohne Whitespace: pdf.js fuegt an
// Zeilenumbruechen (hasEOL) KEIN Space ein, d.h. "Neubau einer" +
// "Feuerwache…" verkettet zu "…einerFeuerwache…". Der Marker macht die
// Grenze fuer das Matching sichtbar, OHNE sie hart zu einem Space zu machen —
// "Kreis"+"haus" (Wort-interner Item-Split) muss weiterhin "Kreishaus" matchen.
const SOFT = "\u0000";

function buildPageIndex(items: TextItem[]): PageIndex {
  const offsets: number[] = [];
  let full = "";
  // Original-Indizes, VOR denen eine weiche Item-Grenze liegt (nur wenn weder
  // das vorige Item auf Whitespace endet noch das naechste damit beginnt —
  // sonst trennt ja schon echtes Whitespace).
  const softAt = new Set<number>();
  for (const it of items) {
    if (it.str.length && full.length && !/\s$/.test(full) && !/^\s/.test(it.str)) {
      softAt.add(full.length);
    }
    offsets.push(full.length);
    full += it.str;
  }
  let hay = "";
  const map: number[] = [];
  const push = (c: string, orig: number) => {
    hay += c;
    map.push(orig);
  };
  for (let i = 0; i < full.length; i++) {
    if (softAt.has(i)) push(SOFT, i);
    // Whitespace-Laeufe (auch \n/\t, auch ueber Item-Grenzen) kollabieren fuers
    // Matching auf EIN Space; map zeigt auf das erste Original-Whitespace.
    if (/\s/.test(full[i])) {
      if (hay[hay.length - 1] !== " ") push(" ", i);
      continue;
    }
    const folded = foldChar(full[i]);
    for (const c of folded) push(c, i);
  }
  return { offsets, full, hay, map };
}

// Regex-Metazeichen im Suchbegriff neutralisieren (Begriffe sind Literale).
export function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// Trenner-Familie fuers tolerante Matching: Bindestrich (auch die
// Unicode-Striche U+2010..U+2015), echtes Space und die weiche Item-Grenze.
// Damit matchen "Lokviertel", "Lok-Viertel", "Lok Viertel" und die
// Silbentrennung "Lok-" + Zeilenumbruch + "viertel" gegenseitig.
const SEP_CHARS = `-\\u2010-\\u2015 ${SOFT}`;
const SEP_OPT = `[${SEP_CHARS}]*`; // Trenner DARF hier stehen
const SEP_REQ = `[${SEP_CHARS}]+`; // Trenner MUSS hier stehen

function isSepChar(ch: string): boolean {
  return ch === " " || ch === "-" || (ch >= "\u2010" && ch <= "\u2015");
}

// Ab so vielen ECHTEN Zeichen (Trenner nicht mitgezaehlt) wird trennzeichen-
// tolerant gematcht. Darunter bleibt das alte, strenge Pattern, weil die
// Toleranz zwischen allen Zeichen bei kurzen Begriffen Rauschen erzeugt
// ("Bau" faende sonst "B-a-u", "b a u", "b" + Item-Grenze + "au" …).
// Gemessen werden bewusst die Nicht-Trenner-Zeichen des GEFALTETEN Begriffs:
// - gefaltet, weil das Pattern gegen den gefalteten Heuhaufen laeuft ("Maß"
//   wird zu "mass" und ist damit lang genug fuer die Toleranz);
// - ohne Trenner, weil sonst gerade die Sperrsatz-Eingabe "B-a-u" (5 Zeichen
//   roh, 3 echte) die Schwelle ueberspringen und den Schutz aushebeln wuerde.
const MIN_LEN_FUER_TOLERANZ = 4;

// Toleranter Pattern-Bau: zwischen zwei Begriffszeichen darf ein Trenner
// liegen (SEP_OPT), ein Trenner-Lauf IM Begriff wird selbst zur Trennerklasse.
// Enthaelt der Lauf ein echtes Space, muss im Text auch getrennt werden
// (SEP_REQ) — "einer Feuerwache" soll nicht "einerFeuerwache" als ein Wort
// erzwingen, aber auch nicht mitten in Woertern zufaellig zusammenlaufen.
function tolerantPattern(term: string): string {
  let out = "";
  let prevWasLiteral = false;
  let i = 0;
  while (i < term.length) {
    if (isSepChar(term[i])) {
      let run = "";
      while (i < term.length && isSepChar(term[i])) run += term[i++];
      out += run.includes(" ") ? SEP_REQ : SEP_OPT;
      prevWasLiteral = false;
      continue;
    }
    if (prevWasLiteral) out += SEP_OPT;
    out += escapeRegExp(term[i]);
    prevWasLiteral = true;
    i++;
  }
  return out;
}

// Alle Fundstellen eines Begriffs als [mStart, mEnd) in Original-Koordinaten
// des Gesamtstrings (leerer/whitespace-Begriff -> keine Treffer).
// Whitespace-flexibel: ein Space im Begriff matcht echtes Space ODER die
// weiche Item-Grenze (SOFT); zwischen allen Begriffszeichen darf zusaetzlich
// eine weiche Grenze liegen (Wort-interner Item-Split wie "Leden"+"hof").
function matchTerm(page: PageIndex, raw: string): Array<[number, number]> {
  // Begriff genauso normalisieren wie den Heuhaufen: falten + Whitespace-Laeufe
  // (Doppel-Space, \n aus mentions/&q=) auf EIN Space kollabieren.
  const term = foldStr(raw.trim()).replace(/\s+/g, " ");
  if (!term) return [];
  const { hay, map, full } = page;
  const literals = [...term].filter((ch) => !isSepChar(ch)).length;
  const pattern =
    literals >= MIN_LEN_FUER_TOLERANZ
      ? tolerantPattern(term)
      : // Strenges Alt-Pattern: nur die weiche Item-Grenze darf dazwischen
        // liegen ("Leden" + "hof"), ein Space matcht Space ODER Item-Grenze.
        [...term]
          .map((ch) => (ch === " " ? `[ ${SOFT}]` : escapeRegExp(ch)))
          .join(`${SOFT}*`);
  if (!pattern) return [];
  const re = new RegExp(pattern, "g");
  const out: Array<[number, number]> = [];
  for (let m = re.exec(hay); m !== null; m = re.exec(hay)) {
    const from = m.index;
    const to = from + m[0].length;
    // Exklusives Ende = Original-Index des ersten Zeichens NACH dem Treffer;
    // reicht der Treffer bis ans gefaltete Ende, ist es das Original-Ende.
    out.push([map[from], to < map.length ? map[to] : full.length]);
  }
  return out;
}

export function findHighlights(
  items: TextItem[],
  terms: string[]
): ItemHighlight[] {
  const page = buildPageIndex(items);
  const hits: ItemHighlight[] = [];
  for (const raw of terms) {
    for (const [mStart, mEnd] of matchTerm(page, raw)) {
      splitMatch(items, page.offsets, mStart, mEnd, hits);
    }
  }
  // Deterministische Reihenfolge: nach Item, dann nach Startposition.
  hits.sort((a, b) => a.itemIndex - b.itemIndex || a.start - b.start);
  return hits;
}

// --- Entity-Highlights (Themen-Feature) --------------------------------------
// Wie findHighlights, aber jeder Treffer traegt die Id der ausloesenden
// Entitaet, damit der Viewer Klicks aufs Highlight dem richtigen Popover
// (/themen/<id>) zuordnen kann. `terms` einer Entitaet = ihre beobachteten
// Mentions in DIESEM Dokument + der kanonische Name (s. entities-bydoc.json).

export type EntityTerms = { entityId: string; terms: string[] };

export type EntityItemHighlight = ItemHighlight & { entityId: string };

export function findEntityHighlights(
  items: TextItem[],
  entities: EntityTerms[]
): EntityItemHighlight[] {
  const page = buildPageIndex(items);

  // 1) Alle Kandidaten in Gesamtstring-Koordinaten einsammeln.
  const cands: Array<{ start: number; end: number; entityId: string }> = [];
  for (const e of entities) {
    for (const raw of e.terms) {
      for (const [start, end] of matchTerm(page, raw)) {
        cands.push({ start, end, entityId: e.entityId });
      }
    }
  }

  // 2) Ueberlappungen aufloesen: die laengste Mention gewinnt — sonst laegen
  //    z.B. "Feuerwache Kirchfeld" und das enthaltene "Feuerwache" (andere
  //    Entitaet) oder Mention+Name derselben Entitaet doppelt uebereinander
  //    und der Klick waere mehrdeutig.
  const kept = resolveOverlaps(cands);

  // 3) Auf Items herunterbrechen, Entity-Id mitfuehren.
  const hits: EntityItemHighlight[] = [];
  for (const c of kept) {
    const split: ItemHighlight[] = [];
    splitMatch(items, page.offsets, c.start, c.end, split);
    for (const h of split) hits.push({ ...h, entityId: c.entityId });
  }
  hits.sort((a, b) => a.itemIndex - b.itemIndex || a.start - b.start);
  return hits;
}

// Ueberlappende Bereiche greedy aufloesen: der laengste gewinnt, alles was ihn
// ueberlappt faellt weg. Bei Gleichstand gewinnt der fruehere Bereich
// (deterministisch). Die Bereiche muessen im SELBEN Koordinatensystem liegen
// (ein Gesamtstring bzw. ein Item) — sonst „ueberlappen" fremde Bereiche
// zufaellig. Genutzt fuer Entity-Mentions (Mention vs. kanonischer Name) und
// fuer die Findbar (Phrase vs. ihre Einzelwoerter).
export function resolveOverlaps<T extends { start: number; end: number }>(
  ranges: T[]
): T[] {
  const sorted = [...ranges].sort(
    (a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start
  );
  const kept: T[] = [];
  for (const c of sorted) {
    if (kept.some((k) => c.start < k.end && k.start < c.end)) continue;
    kept.push(c);
  }
  return kept;
}

// Einen Treffer [mStart, mEnd) in Gesamtstring-Koordinaten auf die betroffenen
// Items herunterbrechen (ein ItemHighlight je ueberlapptem Item).
function splitMatch(
  items: TextItem[],
  offsets: number[],
  mStart: number,
  mEnd: number,
  out: ItemHighlight[]
): void {
  for (let i = 0; i < items.length; i++) {
    const itemStart = offsets[i];
    const itemEnd = itemStart + items[i].str.length;
    if (itemEnd <= mStart || itemStart >= mEnd) continue; // kein Overlap
    out.push({
      itemIndex: i,
      start: Math.max(0, mStart - itemStart),
      end: Math.min(items[i].str.length, mEnd - itemStart),
    });
  }
}
