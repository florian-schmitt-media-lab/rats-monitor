// Reine, mit Vitest getestete Helfer der Volltextsuche (FTS5). Die Suche selbst
// laeuft server-seitig (Cloud-Run-Such-Service); hier bleiben nur die reinen
// Client-Helfer: splitSnippet (Snippet-Rendering), vorlageKey/bestHitsByVorlage
// (Dokument-Treffer -> Eltern-Vorlage) und der Hit-Typ. buildMatchQuery/
// buildSearchSql sind der server-seitige Query-Bau (search_query.py) gespiegelt.
// Schwester-Muster zu url-state.ts / filter-sort.ts.

// ---------------------------------------------------------------------------
// buildMatchQuery: Roh-Eingabe des Nutzers -> sichere FTS5-MATCH-Expression.
//
// SICHERHEITSKRITISCH. Der Nutzer-Text darf keine FTS5-Syntax einschleusen
// (AND/OR/NOT/NEAR-Operatoren, Spaltenfilter `col:`, Klammern, Phrasen-Quotes,
// Prefix-*). Deshalb: in Terme zerlegen, jeden Term als Literal QUOTEN (eigebettete
// " durch "" escapen) und ein Prefix-* anhaengen. Ein gequoteter Term ist in FTS5
// immer eine Literal-Phrase — Operatoren darin wirken nicht.
//
// Schreibweisen-Toleranz: je Term wird eine OR-Gruppe gleichwertiger
// Schreibvarianten gebaut (z.B. "lok-viertel" -> Phrase "lok viertel" ODER
// Kompositum "lokviertel"), die Gruppen sind mit explizitem AND verbunden
// (implizites AND neben Klammern ist in FTS5 ein Syntaxfehler). AND/OR/Klammern
// stammen ausschliesslich von uns — Nutzer-Text bleibt immer gequotetes Literal.
export function buildMatchQuery(userInput: string): string {
  if (!userInput) return "";
  // In Terme an Whitespace zerlegen. Jeden Term von FTS5-Sonderzeichen befreien,
  // sodass nur "Wort-Material" uebrig bleibt; danach quoten + Prefix.
  const terms = userInput
    .split(/\s+/)
    .map((raw) => sanitizeTerm(raw))
    // Ein Term muss nach Entfernen der Quotes noch Inhalt haben — sonst waere er
    // eine leere Phrase ("") und damit nutzlos bzw. FTS5-Syntaxfehler.
    .filter((t) => t.replace(/"/g, "").length > 0);
  if (terms.length === 0) return "";
  return alternatives(terms).map(renderAlternative).join(" OR ");
}

// Alternative Term-Sequenzen: die Basis (alle Terme) plus je eine Variante, in
// der ein benachbartes Term-Paar zum Kompositum verschmilzt — so findet
// "lok viertel" auch Dokumente mit "Lokviertel". Nur bindestrich-freie Paare
// (Bindestrich-Terme decken ihr Kompositum schon per termVariants ab).
function alternatives(terms: string[]): string[][][] {
  const base = terms.map(termVariants);
  const alts = [base];
  for (let i = 0; i < terms.length - 1; i++) {
    if (!terms[i].includes("-") && !terms[i + 1].includes("-")) {
      alts.push([...base.slice(0, i), [terms[i] + terms[i + 1]], ...base.slice(i + 2)]);
    }
  }
  return alts;
}

function renderAlternative(seq: string[][]): string {
  const groups = seq.map(renderGroup);
  const expr = groups.join(" AND ");
  // AND-Ketten klammern, sobald sie in einer OR-Liste stehen koennten —
  // eine einzelne Gruppe braucht keine Klammern.
  return groups.length > 1 ? `(${expr})` : expr;
}

function renderGroup(variants: string[]): string {
  const quoted = variants.map(quoteVariant);
  return quoted.length === 1 ? quoted[0] : `(${quoted.join(" OR ")})`;
}

// Quotet einen Varianten-Text als FTS5-Literal-Phrase mit Prefix-*.
function quoteVariant(text: string): string {
  return `"${text.replace(/"/g, '""')}"*`;
}

// Split-Expansion nur fuer kompositum-verdaechtige Terme: unter 5 Zeichen gibt es
// keine sinnvollen deutschen Komposita, oberhalb 32 ist es kein Suchwort mehr
// (Pastes/Referenzen) und die Variantenzahl soll nicht unbegrenzt wachsen.
const SPLIT_MIN_LEN = 5;
const SPLIT_MAX_LEN = 32;

// Gleichwertige Schreibvarianten eines Terms (Reihenfolge stabil, dedupliziert).
// Bindestrich-Term: Phrase der Teile (matcht "Lok-Viertel" UND "Lok Viertel",
// unicode61 trennt am Bindestrich) plus zusammengezogenes Kompositum.
// Plain-Term: der Term selbst plus jede Zweiteilung als Phrase — so findet
// "Lokviertel" auch "Lok-Viertel"/"Lok Viertel". Der letzte Teil braucht
// >= 2 Zeichen, sonst laege das Prefix-* auf einem Ein-Zeichen-Token
// (matcht fast alles und ist teuer).
function termVariants(term: string): string[] {
  const parts = term.split("-").filter(Boolean);
  if (parts.length > 1) return dedup([parts.join(" "), parts.join("")]);
  const variants = [term];
  if (term.length >= SPLIT_MIN_LEN && term.length <= SPLIT_MAX_LEN) {
    for (let i = 1; i < term.length - 1; i++) {
      variants.push(`${term.slice(0, i)} ${term.slice(i)}`);
    }
  }
  return dedup(variants);
}

function dedup(items: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const it of items) {
    const key = it.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      out.push(it);
    }
  }
  return out;
}

// Aus einem einzelnen Roh-Term alle FTS5-Steuerzeichen entfernen. Uebrig bleibt
// der reine Suchtext (inkl. Buchstaben/Ziffern/Umlaute); ein Term, der nur aus
// Syntaxzeichen bestand, wird zu "" und faellt anschliessend raus.
function sanitizeTerm(raw: string): string {
  // FTS5-bedeutsame Zeichen ( ) * : ^ strippen und den Bindestrich am Rand
  // (Prefix-Minus = NOT). Das eingebettete " NICHT hier entfernen — es wird beim
  // Quoten in buildMatchQuery verdoppelt (FTS5-Escaping) und bleibt so Literal.
  return raw.replace(/[()*:^]/g, "").replace(/^-+|-+$/g, "").trim();
}

// ---------------------------------------------------------------------------
// splitSnippet: den FTS5-snippet()-String in Segmente zerlegen. Treffer sind mit
// den Steuerzeichen U+0001 (char(1)) und U+0002 (char(2)) umschlossen — an diesen
// Sentinels wird gesplittet, ungerade Indizes sind die Treffer. Bewusst KEIN HTML:
// der Snippet-Quelltext ist gescrapter PDF-Volltext (nicht escaped) und wird als
// React-Text-Children gerendert -> kein Stored-XSS (statt dangerouslySetInnerHTML).
export type SnippetSegment = { text: string; mark: boolean };
export function splitSnippet(snip: string): SnippetSegment[] {
  return snip
    .split(/[\u0001\u0002]/)
    .map((text, i) => ({ text, mark: i % 2 === 1 }));
}

// ---------------------------------------------------------------------------
// buildSearchSql: die parametrisierte MATCH-Query. betreff wird gegenueber body
// hoeher gewichtet (bm25 5:1), Ergebnis mit sicherem Sentinel-Snippet + rank,
// nach Relevanz sortiert, LIMIT 50. `?` = die MATCH-Expression aus buildMatchQuery.
//
// Tolerant gegenueber dem schmaleren Proto-Schema (docs ohne doc_id/rolle/label):
// fehlt eine Spalte, wird sie als NULL-Alias selektiert, damit der Consumer ein
// stabiles Row-Shape (doc_id/rolle/label immer vorhanden) bekommt.
export type SchemaCols = {
  hasDocId?: boolean;
  hasRolle?: boolean;
  hasLabel?: boolean;
  hasSession?: boolean;
};

// Ein Treffer der Volltextsuche (stabiles Row-Shape, unabhaengig vom DB-Schema —
// fehlende Spalten kommen als null aus dem NULL-Alias). Hier definiert (statt im
// Browser-Worker), damit die reine Map-Logik unten testbar bleibt.
export type Hit = {
  id: number;
  doc_id: string | null;
  slug: string | null;
  stadt: string | null;
  vorlagennummer: string | null;
  rolle: string | null;
  label: string | null;
  detail_url: string | null;
  pdf_view_url: string | null;
  // Nur bei Sitzungs-/Protokoll-Treffern gefuellt (sonst null). sitzung_id != null
  // ist die Weiche: Sitzungs-Karte statt Vorlagen-Karte.
  gremium: string | null;
  sitzungsdatum: string | null;
  sitzung_id: string | null;
  snip: string;
  rank: number;
};

const RANK = "bm25(docs_fts, 5.0, 1.0)";

// DEFAULT_LIMIT: die Standard-Trefferzahl (Server-Port: search_query.DEFAULT_LIMIT).
export const DEFAULT_LIMIT = 50;

export function buildSearchSql(cols: SchemaCols = {}, limit: number = DEFAULT_LIMIT): string {
  const {
    hasDocId = true, hasRolle = true, hasLabel = true, hasSession = true,
  } = cols;
  // limit als Ganzzahl interpolieren (nie roh) — spiegelt search_query.build_search_sql.
  const lim = Math.trunc(limit);
  const col = (present: boolean, name: string) =>
    present ? `d.${name} AS ${name}` : `NULL AS ${name}`;
  return `SELECT d.id AS id,
                ${col(hasDocId, "doc_id")},
                d.slug AS slug,
                d.stadt AS stadt,
                d.vorlagennummer AS vorlagennummer,
                ${col(hasRolle, "rolle")},
                ${col(hasLabel, "label")},
                d.detail_url AS detail_url,
                d.pdf_view_url AS pdf_view_url,
                ${col(hasSession, "gremium")},
                ${col(hasSession, "sitzungsdatum")},
                ${col(hasSession, "sitzung_id")},
                snippet(docs_fts, 1, char(1), char(2), '…', 12) AS snip,
                ${RANK} AS rank
           FROM docs_fts JOIN docs d ON d.id = docs_fts.rowid
          WHERE docs_fts MATCH ?
          ORDER BY ${RANK}
          LIMIT ${lim}`;
}

// ---------------------------------------------------------------------------
// applyLimit: Lookahead-Trunkierung. Das Frontend fragt limit+1 Treffer an; kommen
// mehr als `limit` zurueck, gibt es weitere (truncated) -> "Mehr laden" anbieten.
// Der ueberzaehlige Treffer wird abgeschnitten und nie angezeigt. Reiner Helfer
// (Schwester zu splitSnippet/bestHitsByVorlage) -> testbar ohne fetch.
export function applyLimit(
  rawHits: Hit[],
  limit: number,
): { hits: Hit[]; truncated: boolean } {
  const truncated = rawHits.length > limit;
  return { hits: truncated ? rawHits.slice(0, limit) : rawHits, truncated };
}

// ---------------------------------------------------------------------------
// moreState: welcher Trunkierungs-Hinweis wird angezeigt?
//   "none"     nicht gekappt -> kein Hinweis.
//   "loadmore" gekappt und noch unter der Anzeige-Obergrenze -> "Mehr laden".
//   "refine"   gekappt UND Obergrenze (max) erreicht -> "Suche verfeinern".
// Der "refine"-Zustand verhindert, dass der "Mehr laden"-Button an der Obergrenze
// lautlos verschwindet (er würde nichts mehr nachladen); stattdessen sagen wir
// dem Nutzer ehrlich, dass es weitere Treffer gibt und er die Suche eingrenzen soll.
export type MoreState = "none" | "loadmore" | "refine";
export function moreState(truncated: boolean, limit: number, max: number): MoreState {
  if (!truncated) return "none";
  return limit >= max ? "refine" : "loadmore";
}

// ---------------------------------------------------------------------------
// vorlageKey: stabiler Join-Schluessel Dokument-Treffer <-> Eltern-Vorlage.
// FTS matcht auf Dokument-Ebene (Vorlage + Anlagen); die UI listet Vorlagen. In
// Proto- wie Voll-Schema sind slug + vorlagennummer vorhanden -> normalisiert
// (lowercase/trim) der verlaessliche Schluessel.
export function vorlageKey(
  slug: string | null | undefined,
  vorlagennummer: string | null | undefined
): string {
  return `${(slug || "").trim().toLowerCase()}|${(vorlagennummer || "").trim().toLowerCase()}`;
}

// bestHitsByVorlage: mehrere Dokument-Treffer je Vorlage auf den besten reduzieren.
// bm25 liefert negative Werte, je KLEINER desto relevanter -> wir behalten pro
// Vorlagen-Schluessel den Treffer mit dem kleinsten rank (bester Snippet).
export function bestHitsByVorlage(hits: Hit[]): Map<string, Hit> {
  const m = new Map<string, Hit>();
  for (const h of hits) {
    if (isSitzungHit(h)) continue; // Sitzungs-Treffer laufen ueber bestHitsBySitzung
    const key = vorlageKey(h.slug, h.vorlagennummer);
    const prev = m.get(key);
    if (!prev || h.rank < prev.rank) m.set(key, h);
  }
  return m;
}

// ---------------------------------------------------------------------------
// isSitzungHit / bestHitsBySitzung: Protokoll-/Sitzungs-Treffer haben KEINE
// Eltern-Vorlage (vorlagennummer null) und werden nicht als Vorlagen-Karte,
// sondern als eigene Sitzungs-Karte gerendert. Erkennungsmerkmal: gesetztes
// sitzung_id (aus den FTS-Spalten). Gruppiert wird pro SITZUNG (nicht Vorlage) —
// Niederschrift + Beschlussuebersicht + Tagesordnung derselben Sitzung fallen so
// zum besten Snippet zusammen, analog Vorlage + Anlagen.
export function isSitzungHit(h: Hit): boolean {
  return h.sitzung_id != null && h.sitzung_id !== "";
}

export function bestHitsBySitzung(hits: Hit[]): Map<string, Hit> {
  const m = new Map<string, Hit>();
  for (const h of hits) {
    if (!isSitzungHit(h)) continue;
    const key = h.sitzung_id as string;
    const prev = m.get(key);
    if (!prev || h.rank < prev.rank) m.set(key, h);
  }
  return m;
}
