"""Tests der reinen Such-Query-Logik (Port von frontend/lib/fulltext-search.ts).

Spiegelt die dortigen Vitest-Fälle, damit Frontend- und Service-Query bit-genau
dieselbe (injection-sichere) FTS5-MATCH-Expression bauen — plus Integrationstests
von run_search gegen eine echte FTS5-DB.
"""
import sqlite3

import pytest

import search_query as sq


# ---------------------------------------------------------------------------
# build_match_query — Roh-Eingabe -> sichere FTS5-MATCH-Expression.
# ---------------------------------------------------------------------------
# Fuer die Syntax-/Sicherheits-Tests bewusst KURZE Terme (< _SPLIT_MIN_LEN):
# sie bekommen keine Split-Varianten, die Expression bleibt minimal lesbar.
# Die Schreibweisen-Expansion selbst ist weiter unten separat getestet.
def test_build_match_query_single_term():
    assert sq.build_match_query("rat") == '"rat"*'


def test_build_match_query_kompositum_split_varianten():
    # Ab 5 Zeichen: jede Zweiteilung als Phrase (letzter Teil >= 2 Zeichen),
    # damit "ebike" auch "E-Bike"/"E Bike" findet.
    assert (sq.build_match_query("ebike")
            == '("ebike"* OR "e bike"* OR "eb ike"* OR "ebi ke"*)')


def test_build_match_query_bindestrich_variants():
    assert sq.build_match_query("hafen-viertel") == '("hafen viertel"* OR "hafenviertel"*)'


def test_build_match_query_multiple_terms_explicit_and():
    # Explizites AND (semantisch identisch zum frueheren impliziten AND) — noetig,
    # weil FTS5 implizites AND neben geklammerten OR-Gruppen als Syntaxfehler ablehnt.
    # Zweite OR-Alternative: benachbarte Terme als Kompositum ("Rathaus").
    assert (sq.build_match_query("rat haus")
            == '("rat"* AND "haus"*) OR "rathaus"*')


def test_build_match_query_empty_and_whitespace():
    assert sq.build_match_query("") == ""
    assert sq.build_match_query("   ") == ""
    assert sq.build_match_query("\t\n") == ""


def test_build_match_query_collapses_whitespace():
    assert (sq.build_match_query("  rat   haus  ")
            == '("rat"* AND "haus"*) OR "rathaus"*')


def test_build_match_query_escapes_embedded_quotes():
    assert sq.build_match_query('ra"t') == '"ra""t"*'


def test_build_match_query_neutralizes_operators_as_literals():
    # Das eingegebene "AND" bleibt gequotetes Literal; die generierten
    # AND/OR-Operatoren und Kompositum-Alternativen stammen allein von uns.
    assert (sq.build_match_query("rat AND bau")
            == '("rat"* AND "AND"* AND "bau"*)'
               ' OR ("ratAND"* AND "bau"*)'
               ' OR ("rat"* AND "ANDbau"*)')


def test_build_match_query_strips_pure_syntax_terms():
    assert sq.build_match_query("(rat)") == '"rat"*'
    assert sq.build_match_query("* : ^") == ""
    assert sq.build_match_query("- rat") == '"rat"*'


def test_build_match_query_full_quote_string_is_safe():
    assert sq.build_match_query('"') == ""
    assert sq.build_match_query('""') == ""


def test_build_match_query_keeps_umlauts_and_digits():
    assert (sq.build_match_query("Grün 2026")
            == '("Grün"* AND "2026"*) OR "Grün2026"*')


# ---------------------------------------------------------------------------
# build_search_sql — die parametrisierte MATCH-Query.
# ---------------------------------------------------------------------------
def test_build_search_sql_core_clauses():
    sql = sq.build_search_sql()
    assert "docs_fts MATCH ?" in sql
    assert "bm25(docs_fts, 5.0, 1.0)" in sql
    assert "snippet(docs_fts, 1, char(1), char(2)" in sql
    assert "ORDER BY bm25(docs_fts, 5.0, 1.0)" in sql
    assert "LIMIT 50" in sql


def test_build_search_sql_default_limit_is_50():
    assert "LIMIT 50" in sq.build_search_sql()


def test_build_search_sql_custom_limit():
    sql = sq.build_search_sql(limit=25)
    assert "LIMIT 25" in sql
    assert "LIMIT 50" not in sql


def test_build_search_sql_limit_is_integer_injected_not_string():
    # limit darf NIE als roher String in die SQL — build_search_sql klemmt selbst
    # ueber clamp_limit, ein Injection-Versuch faellt daher auf den Default zurueck.
    sql = sq.build_search_sql(limit="7; DROP TABLE docs")
    assert "DROP TABLE" not in sql
    assert "LIMIT 50" in sql  # ungueltiger String -> clamp_limit-Default


# ---------------------------------------------------------------------------
# clamp_limit — Roh-?limit=-Parameter -> sicherer int im erlaubten Bereich.
# ---------------------------------------------------------------------------
def test_clamp_limit_default_on_missing_or_invalid():
    assert sq.clamp_limit(None) == 50
    assert sq.clamp_limit("") == 50
    assert sq.clamp_limit("abc") == 50
    assert sq.clamp_limit("1.5") == 50


def test_clamp_limit_valid_passes_through():
    assert sq.clamp_limit("10") == 10
    assert sq.clamp_limit(10) == 10
    assert sq.clamp_limit("51") == 51


def test_clamp_limit_floors_below_one_to_one():
    assert sq.clamp_limit("0") == 1
    assert sq.clamp_limit("-5") == 1


def test_clamp_limit_caps_at_max():
    assert sq.clamp_limit("99999") == sq.MAX_LIMIT
    assert sq.clamp_limit(10**9) == sq.MAX_LIMIT


def test_build_search_sql_full_schema_selects_optional_cols():
    sql = sq.build_search_sql(has_doc_id=True, has_rolle=True, has_label=True)
    assert "d.doc_id AS doc_id" in sql
    assert "d.rolle AS rolle" in sql
    assert "d.label AS label" in sql


def test_build_search_sql_proto_schema_null_aliases():
    sql = sq.build_search_sql(has_doc_id=False, has_rolle=False, has_label=False)
    assert "d.doc_id" not in sql
    assert "d.rolle" not in sql
    assert "d.label" not in sql
    assert "NULL AS doc_id" in sql
    assert "NULL AS rolle" in sql
    assert "NULL AS label" in sql


def test_build_search_sql_session_schema_selects_session_cols():
    sql = sq.build_search_sql(has_session=True)
    assert "d.gremium AS gremium" in sql
    assert "d.sitzungsdatum AS sitzungsdatum" in sql
    assert "d.sitzung_id AS sitzung_id" in sql


def test_build_search_sql_ohne_session_null_aliased():
    # Alt-/Proto-DB ohne Sitzungs-Spalten -> NULL-Alias, stabiles Row-Shape.
    sql = sq.build_search_sql(has_session=False)
    assert "d.gremium" not in sql
    assert "d.sitzung_id" not in sql
    assert "NULL AS gremium" in sql
    assert "NULL AS sitzungsdatum" in sql
    assert "NULL AS sitzung_id" in sql


# ---------------------------------------------------------------------------
# run_search — gegen eine echte FTS5-DB (Integrationstest durch die public API).
# ---------------------------------------------------------------------------
def _make_db(rows):
    """Baut eine In-Memory-FTS5-DB mit demselben Schema wie build_fulltext_db._build_db."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE docs(
          id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT, stadt TEXT,
          vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT,
          body TEXT, detail_url TEXT, pdf_view_url TEXT
        )
    """)
    cur.execute("""
        CREATE VIRTUAL TABLE docs_fts USING fts5(
          betreff, body, content='docs', content_rowid='id',
          tokenize = "unicode61 remove_diacritics 2"
        )
    """)
    cur.executemany("""
        INSERT INTO docs(id, doc_id, slug, stadt, vorlagennummer, betreff,
                         rolle, label, body, detail_url, pdf_view_url)
        VALUES(:id, :doc_id, :slug, :stadt, :vorlagennummer, :betreff,
               :rolle, :label, :body, :detail_url, :pdf_view_url)
    """, rows)
    cur.execute("INSERT INTO docs_fts(rowid, betreff, body) "
                "SELECT id, betreff, body FROM docs")
    con.commit()
    return con


def _row(**over):
    base = dict(id=1, doc_id="d1", slug="melle", stadt="Melle", vorlagennummer="VL-1",
                betreff="Betreff", rolle="vorlage", label="Vorlage",
                body="body text", detail_url="http://x", pdf_view_url="http://x.pdf")
    base.update(over)
    return base


def test_run_search_finds_matching_doc_with_snippet_fields():
    con = _make_db([
        _row(id=1, vorlagennummer="VL-1", betreff="Klimaschutzkonzept",
             body="Die Stadt beschliesst ein Klimaschutzkonzept."),
        _row(id=2, vorlagennummer="VL-2", betreff="Strassenbau",
             body="Neuer Radweg an der Hauptstrasse."),
    ])
    hits = sq.run_search(con, "klima")
    assert len(hits) == 1
    h = hits[0]
    assert h["slug"] == "melle"
    assert h["vorlagennummer"] == "VL-1"
    assert h["doc_id"] == "d1"
    # Snippet umschliesst den Treffer mit den char(1)/char(2)-Sentinels.
    assert "\x01" in h["snip"] and "\x02" in h["snip"]


def test_run_search_prefix_match():
    con = _make_db([_row(id=1, betreff="Klimaschutz", body="text")])
    assert len(sq.run_search(con, "klim")) == 1  # Prefix-* greift


def test_run_search_empty_term_returns_no_hits():
    con = _make_db([_row(id=1, betreff="Klimaschutz", body="text")])
    assert sq.run_search(con, "") == []
    assert sq.run_search(con, "   ") == []


def test_run_search_ranks_betreff_over_body():
    # bm25 gewichtet betreff 5:1 -> Treffer im Betreff rankt vor Treffer nur im body.
    con = _make_db([
        _row(id=1, vorlagennummer="NUR-BODY", betreff="Anderes",
             body="hier steht klima im fliesstext"),
        _row(id=2, vorlagennummer="IM-BETREFF", betreff="Klima Titel",
             body="anderer text"),
    ])
    hits = sq.run_search(con, "klima")
    assert [h["vorlagennummer"] for h in hits][0] == "IM-BETREFF"


def _make_db_session(rows):
    """Wie _make_db, aber mit den Sitzungs-Spalten (Voll-Schema nach dem Feature)."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE docs(
          id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT, stadt TEXT,
          vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT,
          body TEXT, detail_url TEXT, pdf_view_url TEXT,
          gremium TEXT, sitzungsdatum TEXT, sitzung_id TEXT
        )
    """)
    cur.execute("""
        CREATE VIRTUAL TABLE docs_fts USING fts5(
          betreff, body, content='docs', content_rowid='id',
          tokenize = "unicode61 remove_diacritics 2")
    """)
    cur.executemany("""
        INSERT INTO docs(id, doc_id, slug, stadt, vorlagennummer, betreff, rolle,
                         label, body, detail_url, pdf_view_url, gremium,
                         sitzungsdatum, sitzung_id)
        VALUES(:id, :doc_id, :slug, :stadt, :vorlagennummer, :betreff, :rolle,
               :label, :body, :detail_url, :pdf_view_url, :gremium,
               :sitzungsdatum, :sitzung_id)
    """, rows)
    cur.execute("INSERT INTO docs_fts(rowid, betreff, body) "
                "SELECT id, betreff, body FROM docs")
    con.commit()
    return con


def test_run_search_liefert_sitzungs_felder():
    con = _make_db_session([{
        "id": 1, "doc_id": "sitzung__4711__protokoll_D", "slug": "melle",
        "stadt": "Melle", "vorlagennummer": None, "betreff": "Rat der Stadt Melle",
        "rolle": "protokoll", "label": "Niederschrift",
        "body": "kontroverse debatte um den radweg", "detail_url": "http://d",
        "pdf_view_url": "http://p.pdf", "gremium": "Rat der Stadt Melle",
        "sitzungsdatum": "2026-03-12", "sitzung_id": "melle:4711"}])
    hits = sq.run_search(con, "radweg")
    assert len(hits) == 1
    h = hits[0]
    assert h["gremium"] == "Rat der Stadt Melle"
    assert h["sitzungsdatum"] == "2026-03-12"
    assert h["sitzung_id"] == "melle:4711"
    assert h["rolle"] == "protokoll"


def test_run_search_alt_schema_ohne_session_cols_bleibt_lauffaehig():
    # Proto-/Alt-DB ohne Sitzungs-Spalten -> NULL-Alias, kein Crash, stabile Keys.
    con = _make_db([_row(id=1, betreff="Klimaschutz", body="text")])
    hits = sq.run_search(con, "klima")
    assert len(hits) == 1
    assert hits[0]["gremium"] is None and hits[0]["sitzung_id"] is None


def test_run_search_default_limit_is_50():
    # 60 matchende Docs -> ohne limit-Arg greift der Default (50).
    con = _make_db([_row(id=i, vorlagennummer=f"VL-{i}", betreff="Klimaschutz",
                         body="klima") for i in range(1, 61)])
    assert len(sq.run_search(con, "klima")) == 50


def test_run_search_respects_custom_limit():
    con = _make_db([_row(id=i, vorlagennummer=f"VL-{i}", betreff="Klimaschutz",
                         body="klima") for i in range(1, 61)])
    assert len(sq.run_search(con, "klima", limit=5)) == 5


def test_run_search_lookahead_limit_returns_one_extra():
    # Frontend fragt limit+1 als Lookahead -> bei genug Treffern kommt genau
    # limit+1 zurueck, woran das Frontend "es gibt mehr" erkennt.
    con = _make_db([_row(id=i, vorlagennummer=f"VL-{i}", betreff="Klimaschutz",
                         body="klima") for i in range(1, 61)])
    assert len(sq.run_search(con, "klima", limit=51)) == 51


# ---------------------------------------------------------------------------
# Schreibweisen-Toleranz: Kompositum / Bindestrich / Leerzeichen finden einander.
# ---------------------------------------------------------------------------
def _schreibweisen_db():
    return _make_db([
        _row(id=1, vorlagennummer="VL-JOIN", betreff="Strassenbenennungen im Hafenviertel",
             body="text eins"),
        _row(id=2, vorlagennummer="VL-HYPH", betreff="Erschliessung Hafen-Viertel",
             body="text zwei"),
        _row(id=3, vorlagennummer="VL-SPACE", betreff="Das Hafen Viertel als Quartier",
             body="text drei"),
    ])


def test_run_search_bindestrich_findet_alle_schreibweisen():
    hits = sq.run_search(_schreibweisen_db(), "hafen-viertel")
    assert {h["vorlagennummer"] for h in hits} == {"VL-JOIN", "VL-HYPH", "VL-SPACE"}


def test_run_search_leerzeichen_findet_alle_schreibweisen():
    hits = sq.run_search(_schreibweisen_db(), "hafen viertel")
    assert {h["vorlagennummer"] for h in hits} == {"VL-JOIN", "VL-HYPH", "VL-SPACE"}


def test_run_search_kompositum_findet_alle_schreibweisen():
    hits = sq.run_search(_schreibweisen_db(), "Hafenviertel")
    assert {h["vorlagennummer"] for h in hits} == {"VL-JOIN", "VL-HYPH", "VL-SPACE"}


def test_run_search_boese_eingaben_werfen_keinen_syntaxfehler():
    # Kaputte/gemeine Eingaben duerfen nie einen FTS5-Syntaxfehler ausloesen —
    # run_search muss immer sauber (ggf. leer) antworten.
    con = _schreibweisen_db()
    for term in ['hafen--viertel', 'hafen-"viertel', '-hafen-viertel-', '"-"',
                 'a-b c-d e-f', 'x' * 100, 'hafen viertel ' * 20, '--', '- -']:
        sq.run_search(con, term)  # darf nicht raisen


def test_run_search_injection_attempt_is_literal_not_operator():
    # Ein FTS5-Operator in der Eingabe darf nicht als Operator wirken.
    con = _make_db([_row(id=1, betreff="Klimaschutz", body="text")])
    # "klima NOT schutz" wuerde als Operator die Zeile ausschliessen; als Literale
    # gequotet findet es nichts (kein Doc enthaelt das Wort "NOT" bzw "schutz").
    hits = sq.run_search(con, "klima OR schutz")
    # "klima"* matcht, "OR"* und "schutz"* nicht -> implizites AND -> 0 Treffer,
    # aber KEIN Syntaxfehler (der Operator wurde neutralisiert).
    assert hits == []


# ---------------------------------------------------------------------------
# highlight_terms — Schreibvarianten fuer das PDF-Highlighting (NICHT die
# FTS-Recall-Varianten aus build_match_query).
# ---------------------------------------------------------------------------
def test_highlight_terms_bindestrich_liefert_space_und_kompositum():
    assert sq.highlight_terms("Hafen-viertel") == [
        "Hafen-viertel", "Hafen viertel", "Hafenviertel"]


def test_highlight_terms_mehrwort_liefert_ganze_phrase_und_einzelwoerter():
    # Die Hauptsuche verknuepft die Terme mit AND; der Viewer markiert jedes
    # Wort einzeln — die Phrase steht aber zuerst.
    assert sq.highlight_terms("Hafen viertel") == [
        "Hafen viertel", "Hafen", "viertel"]


def test_highlight_terms_plain_term_ohne_kompositum_zweiteilungen():
    # build_match_query erzeugt hier "h afenviertel", "ha fenviertel", ... als
    # FTS-Recall-Trick. Als PDF-Highlight waere das Unsinn -> nur der Term selbst.
    assert sq.highlight_terms("Hafenviertel") == ["Hafenviertel"]
    assert "Hafen viertel" not in sq.highlight_terms("Hafenviertel")


def test_highlight_terms_leer_und_whitespace_liefert_leere_liste():
    assert sq.highlight_terms("") == []
    assert sq.highlight_terms("   ") == []
    assert sq.highlight_terms(None) == []


def test_highlight_terms_entfernt_fts_steuerzeichen():
    # FTS5-Syntax gehoert nicht ins Highlight-Pattern; die Wortschreibweise
    # selbst bleibt aber unveraendert (kein Quoten, kein Prefix-*).
    assert sq.highlight_terms("(hafen*)-viertel:") == [
        "hafen-viertel", "hafen viertel", "hafenviertel"]
    assert sq.highlight_terms("*") == []
    assert sq.highlight_terms("-hafen-") == ["hafen"]


def test_highlight_terms_dedupliziert_case_insensitiv_und_stabil():
    # "HAFEN" ist eine Wiederholung von "hafen" -> faellt raus; Reihenfolge bleibt
    # die des ersten Auftretens (Phrase zuerst, dann Terme in Eingabefolge).
    assert sq.highlight_terms("hafen HAFEN Hafen-viertel") == [
        "hafen HAFEN Hafen-viertel", "hafen", "Hafen-viertel", "Hafen viertel", "Hafenviertel"]


def test_highlight_terms_ist_idempotent():
    once = sq.highlight_terms("Hafen-Viertel Bahnhof")
    assert sq.highlight_terms("Hafen-Viertel Bahnhof") == once
