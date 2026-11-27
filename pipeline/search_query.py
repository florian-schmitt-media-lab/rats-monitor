"""Reine Such-Query-Logik der Volltextsuche — server-seitiger Port von
frontend/lib/fulltext-search.ts.

Bewusst OHNE Netz-/Flask-Bezug (das liegt in search_service.py). Baut aus der
Roh-Eingabe des Nutzers eine SICHERE FTS5-MATCH-Expression und die
parametrisierte SELECT-Query — bit-genau wie das Frontend, damit beide dieselbe
(injection-sichere) Semantik haben.
"""
import re
import sqlite3

RANK = "bm25(docs_fts, 5.0, 1.0)"

# Default-Trefferzahl (wie bisher) und harte Obergrenze fuer den ?limit=-Parameter.
# Der Cap deckelt die serverseitige Arbeit, falls jemand ein absurd hohes limit
# schickt (das Frontend erhoeht sonst in 50er-Schritten via "Mehr laden").
DEFAULT_LIMIT = 50
MAX_LIMIT = 500


def clamp_limit(value, default: int = DEFAULT_LIMIT, max_limit: int = MAX_LIMIT) -> int:
    """Roh-?limit=-Parameter (str/int/None) -> sicherer int in [1, max_limit].
    Ungueltig/fehlend -> default. Kein float-String (z.B. "1.5") -> default."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    if n < 1:
        return 1
    return min(n, max_limit)


# Stabiles Row-Shape der Treffer (unabhaengig vom DB-Schema — fehlende optionale
# Spalten kommen als None aus dem NULL-Alias). Reihenfolge = Hit-Typ im Frontend.
# gremium/sitzungsdatum/sitzung_id sind nur bei Sitzungs-/Protokoll-Treffern
# gefuellt -> das Frontend erkennt daran einen Sitzungs-Treffer (sitzung_id != null).
HIT_COLS = ("id", "doc_id", "slug", "stadt", "vorlagennummer", "rolle", "label",
            "detail_url", "pdf_view_url", "gremium", "sitzungsdatum", "sitzung_id",
            "snip", "rank")


# ---------------------------------------------------------------------------
# build_match_query: Roh-Eingabe -> sichere FTS5-MATCH-Expression.
#
# SICHERHEITSKRITISCH. Nutzer-Text darf keine FTS5-Syntax einschleusen
# (AND/OR/NOT/NEAR, Spaltenfilter `col:`, Klammern, Phrasen-Quotes, Prefix-*).
# Deshalb: in Terme zerlegen, jeden Term als Literal QUOTEN (eingebettete "
# verdoppeln) und ein Prefix-* anhaengen. Ein gequoteter Term ist in FTS5 immer
# eine Literal-Phrase — Operatoren darin wirken nicht.
#
# Schreibweisen-Toleranz: je Term wird eine OR-Gruppe gleichwertiger
# Schreibvarianten gebaut (z.B. "lok-viertel" -> Phrase "lok viertel" ODER
# Kompositum "lokviertel"), die Gruppen sind mit explizitem AND verbunden
# (implizites AND neben Klammern ist in FTS5 ein Syntaxfehler). AND/OR/Klammern
# stammen ausschliesslich von uns — Nutzer-Text bleibt immer gequotetes Literal.
def build_match_query(user_input: str) -> str:
    if not user_input:
        return ""
    terms = [_sanitize_term(raw) for raw in re.split(r"\s+", user_input)]
    # Ein Term muss nach Entfernen der Quotes noch Inhalt haben — sonst waere er
    # eine leere Phrase ("") und damit FTS5-Syntaxfehler.
    terms = [t for t in terms if len(t.replace('"', "")) > 0]
    if not terms:
        return ""
    return " OR ".join(_render_alternative(seq) for seq in _alternatives(terms))


def _alternatives(terms: list) -> list:
    """Alternative Term-Sequenzen: die Basis (alle Terme) plus je eine Variante,
    in der ein benachbartes Term-Paar zum Kompositum verschmilzt — so findet
    "lok viertel" auch Dokumente mit "Lokviertel". Nur bindestrich-freie Paare
    (Bindestrich-Terme decken ihr Kompositum schon per _term_variants ab)."""
    base = [_term_variants(t) for t in terms]
    alts = [base]
    for i in range(len(terms) - 1):
        if "-" not in terms[i] and "-" not in terms[i + 1]:
            alts.append(base[:i] + [[terms[i] + terms[i + 1]]] + base[i + 2:])
    return alts


def _render_alternative(seq: list) -> str:
    groups = [_render_group(vs) for vs in seq]
    expr = " AND ".join(groups)
    # AND-Ketten klammern, sobald sie in einer OR-Liste stehen koennten —
    # eine einzelne Gruppe braucht keine Klammern.
    return f"({expr})" if len(groups) > 1 else expr


def _quote(text: str) -> str:
    """Quotet einen Varianten-Text als FTS5-Literal-Phrase mit Prefix-*."""
    return f'"{text.replace(chr(34), chr(34) * 2)}"*'


def _render_group(variants: list) -> str:
    quoted = [_quote(v) for v in variants]
    if len(quoted) == 1:
        return quoted[0]
    return "(" + " OR ".join(quoted) + ")"


# Split-Expansion nur fuer kompositum-verdaechtige Terme: unter 5 Zeichen gibt es
# keine sinnvollen deutschen Komposita ("Radweg" = 6 ist das kuerzeste realistische
# Muster, "E-Bike"-Eingaben wie "ebike" = 5), oberhalb 32 ist es kein Suchwort mehr
# (Pastes/Referenzen) und die Variantenzahl soll nicht unbegrenzt wachsen.
_SPLIT_MIN_LEN = 5
_SPLIT_MAX_LEN = 32


def _term_variants(term: str) -> list:
    """Gleichwertige Schreibvarianten eines Terms (Reihenfolge stabil, dedupliziert).
    Bindestrich-Term: Phrase der Teile (matcht "Lok-Viertel" UND "Lok Viertel",
    unicode61 trennt am Bindestrich) plus zusammengezogenes Kompositum.
    Plain-Term: der Term selbst plus jede Zweiteilung als Phrase — so findet
    "Lokviertel" auch "Lok-Viertel"/"Lok Viertel". Der letzte Teil braucht
    >= 2 Zeichen, sonst wuerde das Prefix-* auf einem Ein-Zeichen-Token liegen
    (matcht fast alles und ist teuer)."""
    parts = [p for p in term.split("-") if p]
    if len(parts) > 1:
        return _dedup([" ".join(parts), "".join(parts)])
    variants = [term]
    if _SPLIT_MIN_LEN <= len(term) <= _SPLIT_MAX_LEN:
        variants += [f"{term[:i]} {term[i:]}" for i in range(1, len(term) - 1)]
    return _dedup(variants)


def highlight_terms(q: str) -> list:
    """Schreibvarianten eines Suchbegriffs fuer das PDF-Highlighting.

    Bewusst NICHT identisch mit build_match_query: dort erzeugt _term_variants
    zu jedem Plain-Term jede mechanische Zweiteilung ("l okviertel",
    "lo kviertel", ...). Das ist ein reiner FTS-Recall-Trick — im PDF markiert
    wuerde es Unsinn hervorheben. Hier gibt es nur semantisch sinnvolle
    Varianten: den Originalterm sowie bei Bindestrich-Termen die Schreibung mit
    Leerzeichen und das zusammengezogene Kompositum.

    Die gelieferten Terme behalten die ORIGINAL-Schreibweise (keine
    FTS5-Quotes, kein Prefix-*) — der Viewer matcht damit direkt im PDF-Text.
    """
    parts = [_sanitize_term(raw) for raw in re.split(r"\s+", q or "")]
    parts = [p for p in parts if p]
    # Mehrwort-Eingabe: erst die ganze Phrase (der Nutzer hat sie so gesucht),
    # dann die Einzelwoerter — die Hauptsuche verknuepft sie ohnehin per AND.
    out = [" ".join(parts)] if len(parts) > 1 else []
    for term in parts:
        out.append(term)
        if "-" in term:
            pieces = [p for p in term.split("-") if p]
            out.append(" ".join(pieces))
            out.append("".join(pieces))
    return _dedup(out)


def _dedup(items: list) -> list:
    seen, out = set(), []
    for it in items:
        key = it.lower()
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def _sanitize_term(raw: str) -> str:
    """Aus einem Roh-Term alle FTS5-Steuerzeichen entfernen. Uebrig bleibt der
    reine Suchtext (inkl. Buchstaben/Ziffern/Umlaute). Das eingebettete " NICHT
    hier entfernen — es wird beim Quoten in build_match_query verdoppelt."""
    raw = re.sub(r"[()*:^]", "", raw or "")
    raw = re.sub(r"^-+|-+$", "", raw)
    return raw.strip()


# ---------------------------------------------------------------------------
# build_search_sql: die parametrisierte MATCH-Query. betreff wird gegenueber body
# hoeher gewichtet (bm25 5:1), Ergebnis mit sicherem Sentinel-Snippet + rank, nach
# Relevanz sortiert, LIMIT 50. `?` = die MATCH-Expression aus build_match_query.
#
# Tolerant gegenueber dem schmaleren Proto-Schema (docs ohne doc_id/rolle/label):
# fehlt eine Spalte, wird sie als NULL-Alias selektiert -> stabiles Row-Shape.
def build_search_sql(has_doc_id: bool = True, has_rolle: bool = True,
                     has_label: bool = True, has_session: bool = True,
                     limit: int = DEFAULT_LIMIT) -> str:
    # limit ZWINGEND ueber clamp_limit als sicheren int in die SQL interpolieren
    # (nie als roher String) — sonst waere es eine Injection-Stelle. Der
    # ?-Platzhalter bleibt allein dem MATCH-Ausdruck vorbehalten.
    limit = clamp_limit(limit)

    def col(present, name):
        return f"d.{name} AS {name}" if present else f"NULL AS {name}"
    return f"""SELECT d.id AS id,
                {col(has_doc_id, "doc_id")},
                d.slug AS slug,
                d.stadt AS stadt,
                d.vorlagennummer AS vorlagennummer,
                {col(has_rolle, "rolle")},
                {col(has_label, "label")},
                d.detail_url AS detail_url,
                d.pdf_view_url AS pdf_view_url,
                {col(has_session, "gremium")},
                {col(has_session, "sitzungsdatum")},
                {col(has_session, "sitzung_id")},
                snippet(docs_fts, 1, char(1), char(2), '…', 12) AS snip,
                {RANK} AS rank
           FROM docs_fts JOIN docs d ON d.id = docs_fts.rowid
          WHERE docs_fts MATCH ?
          ORDER BY {RANK}
          LIMIT {limit}"""


# ---------------------------------------------------------------------------
# probe_schema: welche optionalen Spalten hat die docs-Tabelle? (Proto-DB hat kein
# doc_id/rolle/label.) Einmal per PRAGMA proben, damit build_search_sql passt.
def probe_schema(con: sqlite3.Connection) -> dict:
    try:
        names = {r[1] for r in con.execute("PRAGMA table_info(docs)")}
    except sqlite3.Error:
        return {"has_doc_id": False, "has_rolle": False, "has_label": False}
    return {"has_doc_id": "doc_id" in names, "has_rolle": "rolle" in names,
            "has_label": "label" in names,
            # gremium/sitzungsdatum/sitzung_id werden gemeinsam ergaenzt -> ein Probe genuegt.
            "has_session": "sitzung_id" in names}


# ---------------------------------------------------------------------------
# run_search: fuehrt eine Volltextsuche gegen die (read-only) DB aus und liefert
# die Treffer als Liste dicts (stabiles Hit-Row-Shape). Leerer / nur aus Syntax
# bestehender Term -> []. Der Aufrufer haelt die Connection (pro Request eine
# read-only immutable Connection auf die lokale DB-Datei).
def run_search(con: sqlite3.Connection, term: str,
               limit: int = DEFAULT_LIMIT) -> list:
    match = build_match_query(term)
    if not match:
        return []
    sql = build_search_sql(limit=limit, **probe_schema(con))
    cur = con.execute(sql, (match,))
    return [dict(zip(HIT_COLS, row)) for row in cur.fetchall()]
