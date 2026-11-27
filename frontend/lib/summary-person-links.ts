// Serverseitige Anreicherung der Kurzzusammenfassungen: verlinkt Namen von
// Mandatstraegern auf ihr Personenprofil (/person/<id>) und haengt beim ersten
// Vorkommen einen deterministischen Klammerzusatz an — das Amt
// (" (Bürgermeisterin)") wenn die Person eins hat, sonst die Fraktion
// (" (CDU)") —, falls die Angabe nicht ohnehin schon im Text steht. Kein LLM, keine Aenderung an
// data/summaries.json — rueckwirkend fuer alle Summaries beim Rendern.
//
// Reines Modul (keine Server-/SDK-Importe) -> isoliert testbar (Vitest).

import { parseBold } from "./parse-bold";
import { personKey } from "./person-match";
import {
  amtFuerStadt,
  RANG_RATSVORSITZ,
  tolerantIncludes,
  type PersonIndexEntry,
} from "./personen";

// Ein Segment der gerenderten Zusammenfassung. `bold` wie bei parseBold; mit
// `personId` wird der Textteil zum Profil-Link, `fraktionZusatz` haengt " (X)"
// dahinter (nur am ersten Vorkommen einer Person).
export type SummarySegment = {
  text: string;
  bold: boolean;
  personId?: string;
  fraktionZusatz?: string;
};

// Ein verlinkbarer Kandidat. Gesucht wird der Name literal (case-sensitive)
// mit Unicode-Wortgrenzen, s. `findeNamen`.
//
// Bis 2026-09-24 trug jeder Kandidat eine eigene Regex
// `(?<![\p{L}\p{N}-])Name(?![\p{L}\p{N}-])/gu`. Eine `\p{…}`-Klasse baut V8
// schon beim Kompilieren, und das je Person: 0,9 s lokal für ~7.000 Personen,
// auf Vercel ~4 s VOR dem ersten Byte jeder Vorlagenseite auf frischer
// Instanz. Jetzt prüft EINE geteilte Regex nur die beiden Nachbarzeichen.
type PersonMatcher = { entry: PersonIndexEntry };

// Ein Zeichen, das einen Namen fortsetzen würde. Bindestrich zählt dazu: "Anna
// Weber" darf nicht in "Anna Weber-Schmidt" hineinmatchen (Doppelname =
// andere Person).
const WORTZEICHEN = /^[\p{L}\p{N}-]$/u;

/** Das Zeichen (Code Point) direkt vor bzw. ab `i`, "" am Rand. */
function zeichenVor(text: string, i: number): string {
  if (i <= 0) return "";
  const cp = text.codePointAt(i - 1)!;
  // Endet dort ein Surrogat-Paar, beginnt der Code Point ein Zeichen früher.
  if (cp >= 0xdc00 && cp <= 0xdfff && i >= 2) return String.fromCodePoint(text.codePointAt(i - 2)!);
  return String.fromCodePoint(cp);
}
function zeichenAb(text: string, i: number): string {
  if (i >= text.length) return "";
  return String.fromCodePoint(text.codePointAt(i)!);
}

/**
 * Alle Fundstellen von `name` in `text`, die an beiden Seiten an einer
 * Wortgrenze stehen — dieselben Treffer wie die frühere globale Regex: nach
 * einem Treffer geht die Suche hinter ihm weiter, nach einem verworfenen ein
 * Zeichen weiter.
 */
function findeNamen(text: string, name: string): number[] {
  const out: number[] = [];
  let ab = 0;
  while (ab <= text.length - name.length) {
    const i = text.indexOf(name, ab);
    if (i < 0) break;
    const ende = i + name.length;
    if (!WORTZEICHEN.test(zeichenVor(text, i)) && !WORTZEICHEN.test(zeichenAb(text, ende))) {
      out.push(i);
      ab = ende;
    } else {
      ab = i + 1;
    }
  }
  return out;
}

// Pro Stadt: personKey -> eindeutiger Kandidat. Homonyme (zwei Eintraege mit
// gleichem personKey in derselben Stadt) sind hier bereits verworfen ->
// annotateSummary sieht nur eindeutige Personen (Praezision vor Recall).
export type PersonLookup = Map<string, Map<string, PersonMatcher>>;

// Beste Fraktion fuer die Anzeige: pro Kommune (fraktion_je_kommune), sonst die
// einzige Fraktion; bei 0 oder >1 Fraktionen ohne Kommunen-Zuordnung: kein Zusatz.
function fraktionForStadt(entry: PersonIndexEntry, stadt: string): string | null {
  const perKommune = entry.fraktion_je_kommune?.[stadt];
  if (perKommune) return perKommune;
  return entry.fraktionen.length === 1 ? entry.fraktionen[0] : null;
}

// Der Klammerzusatz hinter dem verlinkten Namen: das AMT, wenn die Person eins
// hat, sonst wie bisher die Fraktion.
//
// Ein Spitzenamt sagt im Fliesstext mehr als die Fraktion — bei einer
// parteilosen Bürgermeisterin stünde sonst "(ohne Fraktion)" hinter dem Namen.
// Unterhalb des Ratsvorsitzes bleibt es bewusst bei der Fraktion:
// "(Ausschussvorsitzender)" sagt ohne den Ausschussnamen nichts, und der passt
// nicht in eine Klammer mitten im Satz.
function zusatzForStadt(entry: PersonIndexEntry, stadt: string): string | null {
  return amtFuerStadt(entry, stadt, RANG_RATSVORSITZ) ?? fraktionForStadt(entry, stadt);
}

// --- Lookup-Aufbau (einmal pro Request, ueber personIndex-Ref memoisiert) ----
const lookupCache = new WeakMap<PersonIndexEntry[], PersonLookup>();

export function buildPersonLookup(personIndex: PersonIndexEntry[]): PersonLookup {
  const cached = lookupCache.get(personIndex);
  if (cached) return cached;

  // stadt -> personKey -> Eintraege (sammeln), danach Homonyme verwerfen.
  const collect = new Map<string, Map<string, PersonIndexEntry[]>>();
  for (const entry of personIndex) {
    const key = personKey(entry.name || "");
    if (!key) continue;
    for (const stadt of entry.kommunen || []) {
      let byKey = collect.get(stadt);
      if (!byKey) {
        byKey = new Map();
        collect.set(stadt, byKey);
      }
      const arr = byKey.get(key);
      if (arr) arr.push(entry);
      else byKey.set(key, [entry]);
    }
  }

  // Ein Matcher je Eintrag, auch wenn die Person in mehreren Kommunen steht.
  const matchers = new Map<PersonIndexEntry, PersonMatcher>();
  const matcherFor = (entry: PersonIndexEntry): PersonMatcher => {
    let m = matchers.get(entry);
    if (!m) {
      m = { entry };
      matchers.set(entry, m);
    }
    return m;
  };

  const lookup: PersonLookup = new Map();
  for (const [stadt, byKey] of collect) {
    const clean = new Map<string, PersonMatcher>();
    for (const [key, arr] of byKey) {
      // >1 = Homonym -> verwerfen; Eintraege ohne Namen kommen hier nicht an.
      if (arr.length === 1 && arr[0].name) clean.set(key, matcherFor(arr[0]));
    }
    lookup.set(stadt, clean);
  }
  lookupCache.set(personIndex, lookup);
  return lookup;
}

// --- Annotation eines einzelnen Summary-Textes -------------------------------
export function annotateSummary(
  text: string,
  stadt: string,
  lookup: PersonLookup
): SummarySegment[] {
  const segs = parseBold(text);
  const plain = segs.map((s) => s.text).join("");
  const byKey = lookup.get(stadt);
  if (!byKey || byKey.size === 0 || !plain) return segs;

  // Segment-Grenzen im Klartext (fuer Bold-Grenz-Pruefung + Aufteilung).
  const bounds: number[] = [];
  let acc = 0;
  for (const s of segs) {
    bounds.push(acc);
    acc += s.text.length;
  }
  const segAt = (pos: number): number => {
    for (let i = segs.length - 1; i >= 0; i--) if (pos >= bounds[i]) return i;
    return 0;
  };

  // 1. Alle literalen Namens-Treffer sammeln (case-sensitive, Unicode-Wortgrenzen).
  type Raw = { start: number; end: number; entry: PersonIndexEntry };
  const raw: Raw[] = [];
  for (const { entry } of byKey.values()) {
    for (const start of findeNamen(plain, entry.name)) {
      raw.push({ start, end: start + entry.name.length, entry });
    }
  }
  if (raw.length === 0) return segs;

  // 2. Laengster Treffer gewinnt; Ueberlappungen + Bold-Grenz-Ueberschreiter raus.
  raw.sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start);
  const accepted: Raw[] = [];
  for (const r of raw) {
    if (segAt(r.start) !== segAt(r.end - 1)) continue; // kreuzt eine Bold-Grenze
    if (accepted.some((a) => r.start < a.end && a.start < r.end)) continue; // Ueberlappung
    accepted.push(r);
  }
  if (accepted.length === 0) return segs;
  accepted.sort((a, b) => a.start - b.start);

  // 3. Fraktions-Zusatz nur beim ersten Vorkommen einer Person und nur, wenn die
  //    Fraktion nicht ohnehin (umlaut-tolerant) schon im Text steht.
  const seen = new Set<string>();
  type Anno = { start: number; end: number; personId: string; fraktionZusatz?: string };
  const annos: Anno[] = accepted.map((r) => {
    const id = r.entry.canonical_id;
    const anno: Anno = { start: r.start, end: r.end, personId: id };
    if (!seen.has(id)) {
      const zusatz = zusatzForStadt(r.entry, stadt);
      if (zusatz && !tolerantIncludes(plain, zusatz)) anno.fraktionZusatz = zusatz;
    }
    seen.add(id);
    return anno;
  });

  // 4. Segmente an den Treffer-Grenzen aufschneiden (Treffer liegen je in EINEM
  //    Segment, s. Bold-Grenz-Pruefung -> die Fett-Markierung bleibt erhalten).
  const annoBySeg = new Map<number, Anno[]>();
  for (const a of annos) {
    const si = segAt(a.start);
    const list = annoBySeg.get(si);
    if (list) list.push(a);
    else annoBySeg.set(si, [a]);
  }
  const out: SummarySegment[] = [];
  for (let i = 0; i < segs.length; i++) {
    const seg = segs[i];
    const base = bounds[i];
    const end = base + seg.text.length;
    const list = annoBySeg.get(i);
    if (!list) {
      if (seg.text) out.push({ text: seg.text, bold: seg.bold });
      continue;
    }
    list.sort((a, b) => a.start - b.start);
    let cursor = base;
    for (const a of list) {
      if (a.start > cursor) out.push({ text: plain.slice(cursor, a.start), bold: seg.bold });
      out.push({
        text: plain.slice(a.start, a.end),
        bold: seg.bold,
        personId: a.personId,
        ...(a.fraktionZusatz ? { fraktionZusatz: a.fraktionZusatz } : {}),
      });
      cursor = a.end;
    }
    if (cursor < end) out.push({ text: plain.slice(cursor, end), bold: seg.bold });
  }
  return out;
}

// --- Map je Vorlage (fuer page.tsx), memoisiert ueber die Lookup-Referenz -----
// Die Annotation ist pro Request identisch (stabile personIndex- und damit
// Lookup-Referenz durch den TTL-Cache); der pro-Vorlage-Cache validiert ueber
// text+stadt, sodass ein geaenderter Summary-Text neu gerechnet wird.
//
// In die Map kommen NUR Summaries mit mindestens einem Personen-Link: fuer alle
// anderen rendert der Client per parseBold-Fallback ohnehin identisch, und der
// Summary-Text wuerde sonst doppelt in der RSC-Payload landen.
type VorlageLike = {
  id: string;
  stadt: string | null;
  kurzzusammenfassung?: string | null;
};
type SegCacheEntry = { text: string; stadt: string; segments: SummarySegment[] | null };
const segCache = new WeakMap<PersonLookup, Map<string, SegCacheEntry>>();

export function buildSummarySegmentsMap(
  vorlagen: VorlageLike[],
  lookup: PersonLookup
): Record<string, SummarySegment[]> {
  let perVorlage = segCache.get(lookup);
  if (!perVorlage) {
    perVorlage = new Map();
    segCache.set(lookup, perVorlage);
  }
  const out: Record<string, SummarySegment[]> = {};
  for (const v of vorlagen) {
    const text = v.kurzzusammenfassung;
    if (!text || !text.trim()) continue;
    const stadt = v.stadt || "";
    const cached = perVorlage.get(v.id);
    let segments: SummarySegment[] | null;
    if (cached && cached.text === text && cached.stadt === stadt) {
      segments = cached.segments;
    } else {
      const annotated = annotateSummary(text, stadt, lookup);
      segments = annotated.some((s) => s.personId) ? annotated : null;
      perVorlage.set(v.id, { text, stadt, segments });
    }
    if (segments) out[v.id] = segments;
  }
  return out;
}
