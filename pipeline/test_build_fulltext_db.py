"""Tests für die inkrementelle Volltext-Index-Pipeline (build_fulltext_db.py).

Verhalten, nicht Implementierung: die reinen Entscheidungs-/Klassifikations-Helfer
werden über ihre öffentliche Schnittstelle geprüft (Modus-Wahl append vs. rebuild,
Kandidaten-Klassifikation gegen Sidecar-Größen, FTS5-Append-Semantik,
Manifest-Fortschreibung, DB-Prune). Kein Netzwerk/GCS für die reinen Teile; die
sqlite-Teile laufen gegen echte, lokale DB-Dateien (kein Mock).
"""
import datetime as dt
import io
import json
import sqlite3

import zstandard

import s3util
import build_fulltext_db as B

BASE = s3util.PUBLIC_BASE


def _rec(slug, stem, *docs):
    """Kleiner Explorer-Record mit Ordner-pro-Vorlage-URLs (wie im echten Index)."""
    dokumente = [
        {"rolle": d[0], "label": d[1], "reihenfolge": i,
         "url": f"{BASE}/{slug}/vorlagen/{stem}/{d[2]}"}
        for i, d in enumerate(docs)
    ]
    return {"slug": slug, "id": f"{slug}:{stem}", "vorlagennummer": stem,
            "stadt": slug.title(), "betreff": f"Betreff {stem}",
            "detail_url": f"{BASE}/{slug}/detail/{stem}", "dokumente": dokumente}


def _key(slug, stem, filename):
    """Der text_key, den build_fulltext_db für eine PDF-URL herleitet."""
    for rec in [_rec(slug, stem, ("x", "x", filename))]:
        for r, doc in B._iter_docs([rec]):
            return f"{slug}/text/{B._docid_from_url(r, doc)}.txt"


def _row(doc_id, slug, betreff, body):
    """Eine docs-Zeile (ohne id — die vergibt _append_db bzw. _build_db).

    Vorlagen-Zeilen tragen die neuen Sitzungs-Spalten als None (nur Protokolle
    füllen sie)."""
    return {"doc_id": doc_id, "slug": slug, "stadt": slug.title(),
            "vorlagennummer": doc_id, "betreff": betreff, "rolle": "vorlage",
            "label": "Vorlage", "body": body,
            "detail_url": f"{BASE}/{slug}/d/{doc_id}",
            "pdf_view_url": f"{BASE}/{slug}/vorlagen/{doc_id}/00_vorlage.pdf",
            "gremium": None, "sitzungsdatum": None, "sitzung_id": None}


def _match(path, term):
    """Volltext-Treffer (doc_id) für einen MATCH-Term — wie das Frontend joint."""
    con = sqlite3.connect(path)
    try:
        return [r[0] for r in con.execute(
            "SELECT d.doc_id FROM docs_fts JOIN docs d ON d.id = docs_fts.rowid "
            "WHERE docs_fts MATCH ? ORDER BY d.id", (term,)).fetchall()]
    finally:
        con.close()


def _build(path, rows):
    """Frische DB mit fortlaufenden ids (nutzt die Produktions-Bauroutine)."""
    B._build_db([{**r, "id": i} for i, r in enumerate(rows, 1)], path)


# --- EXTRACT_TIMEOUT -------------------------------------------------------
# Der Timeout muss zum Seitendeckel von pdftext passen. Ist er zu knapp, killt
# der Subprozess-Kill ein langes Text-PDF mitten in der Extraktion, das Sidecar
# bleibt leer, das Dokument gilt als Bild-Scan und wandert teuer an Document AI.

def test_extract_timeout_deckt_den_seitendeckel_ab():
    import os

    import pdftext

    if os.environ.get("FULLTEXT_EXTRACT_TIMEOUT"):
        import pytest
        pytest.skip("Timeout per Env überschrieben — hier zählt nur der Default")
    # Faustregel: mindestens 4 Sekunden pro erlaubter Seite Reserve.
    assert B.EXTRACT_TIMEOUT >= 4 * pdftext.DEFAULT_MAXPAGES


# --- _decide_mode ----------------------------------------------------------
# Regelbetrieb ist append; alle REBUILD_EVERY Läufe (und beim Bootstrap) ein
# voller Rebuild gegen Fragmentierung.

def test_decide_mode_ohne_manifest_ist_rebuild():
    # Kein Manifest (Erst-Setup / DB fehlt) -> voller Aufbau.
    assert B._decide_mode({}, force_rebuild=False, rebuild_every=24) == "rebuild"


def test_decide_mode_ohne_db_key_ist_rebuild():
    # Manifest ohne verwertbaren db-Key -> nichts zum Anhängen -> rebuild.
    assert B._decide_mode({"appends_since_full": 3}, force_rebuild=False,
                          rebuild_every=24) == "rebuild"


def test_decide_mode_unter_schwelle_ist_append():
    m = {"db": "data/fulltext-abc.db", "appends_since_full": 5}
    assert B._decide_mode(m, force_rebuild=False, rebuild_every=24) == "append"


def test_decide_mode_ab_schwelle_ist_rebuild():
    # Zähler erreicht die Schwelle -> Defrag-Rebuild statt weiter anhängen.
    m = {"db": "data/fulltext-abc.db", "appends_since_full": 24}
    assert B._decide_mode(m, force_rebuild=False, rebuild_every=24) == "rebuild"


def test_decide_mode_force_rebuild_schlaegt_alles():
    m = {"db": "data/fulltext-abc.db", "appends_since_full": 0}
    assert B._decide_mode(m, force_rebuild=True, rebuild_every=24) == "rebuild"


# --- _cap_extractions ------------------------------------------------------
# Der stündliche append deckelt Neu-Extraktionen (Budget/Latenz); der nächtliche
# rebuild extrahiert ALLE noch sidecar-losen Docs, damit die älteste Rückstands-
# Spitze garantiert ein Sidecar bekommt (sonst hungert sie den OCR-Job aus).

def test_cap_extractions_append_deckelt_auf_max():
    ext = list(range(200))  # Platzhalter-Kandidaten
    assert B._cap_extractions(ext, "append", max_extract=80) == list(range(80))


def test_cap_extractions_rebuild_nimmt_alles():
    ext = list(range(200))
    assert B._cap_extractions(ext, "rebuild", max_extract=80) == list(range(200))


def test_cap_extractions_append_unter_deckel_unveraendert():
    ext = list(range(5))
    assert B._cap_extractions(ext, "append", max_extract=80) == list(range(5))


# --- _interleave -----------------------------------------------------------
# Vorlagen- und Sitzungs-Extrakte werden gemischt (Round-Robin), BEVOR der
# append-Deckel greift — sonst würden die (immer hinten angehängten) Sitzungs-
# Kandidaten bei Vorlagen-Rückstand dauerhaft hinter den Deckel gedrängt.

def test_interleave_gibt_beiden_quellen_einen_anteil_unter_deckel():
    vorlagen = [("v", i) for i in range(100)]
    sessions = [("s", i) for i in range(10)]
    mixed = B._interleave(vorlagen, sessions)
    # Unter einem Deckel von 20 sind Sitzungs-Kandidaten vertreten (nicht ausgehungert).
    assert any(x[0] == "s" for x in mixed[:20])
    # Verlustfrei: alle Elemente bleiben erhalten.
    assert len(mixed) == 110
    assert sum(1 for x in mixed if x[0] == "s") == 10


def test_interleave_mit_leerer_liste_ist_die_andere():
    assert B._interleave([1, 2, 3], []) == [1, 2, 3]
    assert B._interleave([], ["a", "b"]) == ["a", "b"]


# --- _classify -------------------------------------------------------------
# Teilt alle (rec,doc) in drei Töpfe: 'append' (Sidecar da & brauchbar, aber noch
# nicht indexiert -> anhängen; fängt frisch extrahierte UND per OCR gefüllte),
# 'extract' (kein Sidecar -> neu, muss extrahiert werden -> legt Sidecar an, damit
# der OCR-Job Scans übernehmen kann), 'pending' (leeres Sidecar -> ocr_pending,
# der OCR-Job ist zuständig, überspringen).

def test_classify_bereits_indexiertes_dokument_wird_uebersprungen():
    rec = _rec("melle", "DS-2026-001", ("vorlage", "Vorlage", "00_vorlage.pdf"))
    key = _key("melle", "DS-2026-001", "00_vorlage.pdf")
    # already in DB -> in keinem Topf.
    res = B._classify([rec], have_keys={key}, sidecar_size={key: 5000})
    assert res["append"] == []
    assert res["extract"] == []
    assert res["pending"] == []


def test_classify_neues_dokument_ohne_sidecar_wird_extrahiert():
    # Kein Sidecar in GCS -> muss extrahiert werden (legt Sidecar an -> OCR-fähig).
    rec = _rec("melle", "DS-2026-002", ("vorlage", "Vorlage", "00_vorlage.pdf"))
    key = _key("melle", "DS-2026-002", "00_vorlage.pdf")
    res = B._classify([rec], have_keys=set(), sidecar_size={})
    assert [t[3] for t in res["extract"]] == [key]
    assert res["append"] == [] and res["pending"] == []


def test_classify_gefuelltes_sidecar_ohne_db_eintrag_wird_angehaengt():
    # Sidecar > 0 Byte (frisch extrahiert ODER per OCR gefüllt), aber noch nicht
    # in der DB -> anhängen. Genau der Pfad, über den OCR-Treffer indexiert werden.
    rec = _rec("musterstadt", "DS-2026-041", ("anlage", "Antrag", "01_antrag.pdf"))
    key = _key("musterstadt", "DS-2026-041", "01_antrag.pdf")
    res = B._classify([rec], have_keys=set(), sidecar_size={key: 1234})
    assert [t[3] for t in res["append"]] == [key]
    assert res["extract"] == [] and res["pending"] == []


def test_classify_leeres_sidecar_ist_pending_und_wird_uebersprungen():
    # 0-Byte-Sidecar = ocr_pending -> NICHT extrahieren/anhängen (OCR-Job macht das).
    rec = _rec("musterstadt", "DS-2026-042", ("anlage", "Plan", "01_plan.pdf"))
    key = _key("musterstadt", "DS-2026-042", "01_plan.pdf")
    res = B._classify([rec], have_keys=set(), sidecar_size={key: 0})
    assert res["pending"] == [key]
    assert res["append"] == [] and res["extract"] == []


# --- _append_db ------------------------------------------------------------
# Hängt neue Zeilen an eine bestehende FTS5-DB an, ohne sie neu zu bauen. Kritisch:
# die docs_fts-rowids müssen lückenlos an die docs.id-Sequenz anschließen, sonst
# liefert der Volltext-Join Müll.

def test_append_db_neue_zeile_ist_durchsuchbar(tmp_path):
    db = str(tmp_path / "ft.db")
    _build(db, [_row("A-1", "melle", "Erstes", "apfel kuchen"),
                _row("A-2", "melle", "Zweites", "birne saft")])
    # Vorher: der neue Begriff kommt nicht vor.
    assert _match(db, "zitrone") == []
    B._append_db(db, [_row("A-3", "melle", "Drittes", "zitrone limonade")])
    # Nachher: die frisch angehängte Zeile ist auffindbar.
    assert _match(db, "zitrone") == ["A-3"]
    # Und die alten Zeilen sind unversehrt.
    assert _match(db, "apfel") == ["A-1"]


def test_append_db_ids_setzen_sich_ueber_mehrere_laeufe_lueckenlos_fort(tmp_path):
    # Mehrfaches Anhängen darf keine rowid-Kollision in docs_fts erzeugen (sonst
    # zeigt der FTS-Join auf die falsche docs-Zeile).
    db = str(tmp_path / "ft.db")
    _build(db, [_row("B-1", "melle", "Eins", "alpha")])
    B._append_db(db, [_row("B-2", "melle", "Zwei", "beta")])
    B._append_db(db, [_row("B-3", "melle", "Drei", "gamma"),
                      _row("B-4", "melle", "Vier", "delta")])
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 4
        # Lückenlose, kollisionsfreie id-Sequenz 1..4.
        ids = [r[0] for r in con.execute("SELECT id FROM docs ORDER BY id")]
        assert ids == [1, 2, 3, 4]
    finally:
        con.close()
    # Jeder Begriff findet genau seine Zeile (rowid-Join intakt).
    assert _match(db, "gamma") == ["B-3"]
    assert _match(db, "delta") == ["B-4"]
    assert _match(db, "alpha") == ["B-1"]


def test_append_db_leere_liste_ist_noop(tmp_path):
    db = str(tmp_path / "ft.db")
    _build(db, [_row("C-1", "melle", "Eins", "alpha")])
    assert B._append_db(db, []) == 0
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 1
    finally:
        con.close()


# --- _next_manifest --------------------------------------------------------
# Der Zähler appends_since_full steuert, wann statt append ein voller Rebuild
# fällig ist (_decide_mode). Rebuild setzt ihn zurück, append zählt hoch.

def test_next_manifest_rebuild_setzt_zaehler_zurueck():
    prev = {"db": "data/fulltext-old.db", "appends_since_full": 17,
            "full_built": "2026-06-01T00:00:00+00:00"}
    m = B._next_manifest(prev, mode="rebuild", db_key="data/fulltext-new.db",
                         now_iso="2026-07-03T10:00:00+00:00",
                         usable=5000, docs=7300, ocr_pending=2000)
    assert m["appends_since_full"] == 0
    assert m["full_built"] == "2026-07-03T10:00:00+00:00"
    assert m["db"] == "data/fulltext-new.db"
    assert (m["usable"], m["docs"], m["ocr_pending"]) == (5000, 7300, 2000)


def test_next_manifest_append_zaehlt_hoch_und_behaelt_full_built():
    prev = {"db": "data/fulltext-old.db", "appends_since_full": 5,
            "full_built": "2026-06-01T00:00:00+00:00",
            "docs": 7300, "ocr_pending": 2000, "usable": 5000}
    m = B._next_manifest(prev, mode="append", db_key="data/fulltext-new.db",
                         now_iso="2026-07-03T11:00:00+00:00", usable=5003)
    assert m["appends_since_full"] == 6
    # Der letzte Rebuild-Zeitpunkt bleibt der Anker der Fragmentierungs-Uhr.
    assert m["full_built"] == "2026-06-01T00:00:00+00:00"
    assert m["db"] == "data/fulltext-new.db"
    assert m["mode"] == "append"
    # usable ist exakt (aus der DB gezählt); Korpus-Totale tragen den Rebuild-Stand.
    assert m["usable"] == 5003
    assert m["docs"] == 7300 and m["ocr_pending"] == 2000


def test_next_manifest_bootstrap_ohne_vorstand():
    m = B._next_manifest({}, mode="rebuild", db_key="data/fulltext-x.db",
                         now_iso="2026-07-03T09:00:00+00:00",
                         usable=1, docs=1, ocr_pending=0)
    assert m["appends_since_full"] == 0 and m["full_built"].startswith("2026-07-03")


# --- _prune_old_dbs --------------------------------------------------------
# Bei stündlichem Append fällt je Lauf ein neues content-gehashtes DB-Objekt an.
# Wir behalten nur die neuesten KEEP; der aktuelle + die Proto-Fallback-DB dürfen
# NIE gelöscht werden.

def _dbblob(name, day):
    return _PruneBlob(name, dt.datetime(2026, 7, day, tzinfo=dt.timezone.utc))


class _PruneBlob:
    def __init__(self, name, time_created):
        self.name = name
        self.time_created = time_created
        self.deleted = False

    def delete(self):
        self.deleted = True


class _PruneBucket:
    def __init__(self, blobs):
        self._blobs = blobs

    def list_blobs(self, prefix):
        return [b for b in self._blobs if b.name.startswith(prefix)]


def test_prune_behaelt_neueste_und_loescht_aeltere():
    blobs = [_dbblob(f"data/fulltext-{d}.db", d) for d in (1, 2, 3, 4, 5)]
    s3 = _PruneBucket(blobs)
    deleted = B._prune_old_dbs(s3, keep_key="data/fulltext-5.db", keep=3)
    # Behalten: die 3 neuesten (5,4,3); gelöscht: 1,2.
    assert set(deleted) == {"data/fulltext-1.db", "data/fulltext-2.db"}
    assert {b.name for b in blobs if b.deleted} == {"data/fulltext-1.db",
                                                    "data/fulltext-2.db"}


# --- Sitzungs-Dokumente (Protokolle) im Volltext ---------------------------
# Sitzungs-PDFs liegen unter <slug>/sitzungen/... und stehen NICHT in explorer.json.
# build_fulltext_db enumeriert sie aus dem Bucket (autoritative Existenz) und
# reichert sie aus sitzungen.json (Gremium/Datum) an; fehlt der Eintrag, greifen
# die GCS-Objekt-Metadaten als Fallback.

class _SessBlob:
    def __init__(self, name, metadata=None):
        self.name = name
        self.metadata = metadata or {}
        self.size = 100


class _SessBucket:
    def __init__(self, by_prefix):
        self._by_prefix = by_prefix

    def list_blobs(self, prefix):
        return self._by_prefix.get(prefix, [])


def _sitz_rec(slug, source_id, gremium, datum, *docs):
    """sitzungen.json-Record: docs = (doktyp, label, pdf_key)."""
    return {"id": f"{slug}:{source_id}", "slug": slug, "stadt": slug.title(),
            "kommune": slug.title(), "source_id": source_id, "gremium": gremium,
            "sitzungsdatum": datum, "detail_url": f"{BASE}/{slug}/si/{source_id}",
            "dokumente": [{"doktyp": d[0], "label": d[1], "url": f"{BASE}/{d[2]}"}
                          for d in docs]}


def test_session_candidates_reichert_aus_sitzungen_json_an():
    key = "melle/sitzungen/4711/protokoll_D1.pdf"
    s3 = _SessBucket({"melle/sitzungen/": [
        _SessBlob(key, {"doktyp": "protokoll", "gremium": "Rat"})]})
    meta = B._sitzungen_meta([
        _sitz_rec("melle", "4711", "Rat der Stadt Melle", "2026-03-12",
                  ("protokoll", "Niederschrift", key))])
    cands = B._session_candidates(s3, meta, ["melle"], {"melle": "Melle"})
    assert len(cands) == 1
    rec, doc, docid, tkey = cands[0]
    assert rec["gremium"] == "Rat der Stadt Melle"       # aus sitzungen.json
    assert rec["sitzungsdatum"] == "2026-03-12"
    assert rec["sitzung_id"] == "melle:4711"
    assert rec["stadt"] == "Melle"
    assert doc["url"] == f"{BASE}/{key}"
    assert doc["rolle"] == "protokoll"                   # doktyp -> rolle
    assert doc["label"] == "Niederschrift"
    assert tkey.startswith("melle/text/sitzung__") and tkey.endswith(".txt")


def test_session_candidates_fallback_auf_objekt_metadaten_fuer_orphan():
    # PDF im Bucket, aber NICHT in sitzungen.json (z.B. ein Nachzügler ohne
    # rescrape) -> Gremium/Doktyp aus den GCS-Objekt-Metadaten, Datum leer.
    key = "musterstadt/sitzungen/999/protokoll_X.pdf"
    s3 = _SessBucket({"musterstadt/sitzungen/": [
        _SessBlob(key, {"doktyp": "protokoll", "gremium": "Rat der Stadt Musterstadt"})]})
    cands = B._session_candidates(s3, {}, ["musterstadt"], {"musterstadt": "Musterstadt"})
    assert len(cands) == 1
    rec, doc, docid, tkey = cands[0]
    assert rec["gremium"] == "Rat der Stadt Musterstadt"    # aus Objekt-Metadaten
    assert rec["sitzungsdatum"] is None
    assert rec["stadt"] == "Musterstadt"          # aus stadt_by_slug
    assert doc["rolle"] == "protokoll"
    # KRITISCH: sitzung_id MUSS gesetzt sein (aus dem Key abgeleitet), sonst
    # erkennt das Frontend (isSitzungHit) den Treffer nicht -> unsichtbar.
    assert rec["sitzung_id"] == "musterstadt:999"


def test_session_candidates_orphan_sitzung_id_gruppiert_pro_sitzung():
    # Zwei Dokumente derselben orphan-Sitzung (kein sitzungen.json) -> gleiche
    # abgeleitete sitzung_id -> das Frontend fasst sie zu EINER Karte zusammen.
    base = "melle/sitzungen/4711"
    s3 = _SessBucket({"melle/sitzungen/": [
        _SessBlob(f"{base}/protokoll_A.pdf", {"doktyp": "protokoll"}),
        _SessBlob(f"{base}/beschlussuebersicht_B.pdf", {"doktyp": "beschlussuebersicht"})]})
    cands = B._session_candidates(s3, {}, ["melle"], {})
    ids = {rec["sitzung_id"] for (rec, _d, _i, _k) in cands}
    assert ids == {"melle:4711"}


def test_session_text_key_traegt_praefix_und_ist_deterministisch():
    # sitzung__-Präfix trennt den Namensraum sauber von den Vorlagen-Sidecars.
    key = "melle/sitzungen/4711/protokoll_D1.pdf"
    s3 = _SessBucket({"melle/sitzungen/": [_SessBlob(key)]})
    cands = B._session_candidates(s3, {}, ["melle"], {})
    _, _, docid, tkey = cands[0]
    assert "sitzung__" in tkey
    # doc_id -> text_key ist deckungsgleich mit dem, was die DB rekonstruiert.
    assert tkey == B._text_key("melle", docid)


def test_session_candidates_respektiert_slug_filter():
    s3 = _SessBucket({
        "melle/sitzungen/": [_SessBlob("melle/sitzungen/1/protokoll_A.pdf")],
        "musterstadt/sitzungen/": [_SessBlob("musterstadt/sitzungen/2/protokoll_B.pdf")],
    })
    cands = B._session_candidates(s3, {}, ["melle", "musterstadt"], {}, slug_filter="melle")
    assert [c[0]["slug"] for c in cands] == ["melle"]


def test_row_traegt_sitzungs_felder():
    rec = {"slug": "melle", "stadt": "Melle", "betreff": "Rat der Stadt Melle",
           "gremium": "Rat der Stadt Melle", "sitzungsdatum": "2026-03-12",
           "sitzung_id": "melle:4711", "detail_url": "http://d"}
    doc = {"rolle": "protokoll", "label": "Niederschrift", "url": "http://p.pdf"}
    row = B._row(rec, doc, "sitzung__4711__protokoll_D1", "der beschluss lautet")
    assert (row["gremium"], row["sitzungsdatum"], row["sitzung_id"]) == \
           ("Rat der Stadt Melle", "2026-03-12", "melle:4711")
    assert row["rolle"] == "protokoll" and row["vorlagennummer"] is None


def test_row_vorlage_hat_leere_sitzungs_felder():
    rec = _rec("melle", "DS-2026-001", ("vorlage", "Vorlage", "00_vorlage.pdf"))
    r, doc = next(B._iter_docs([rec]))
    row = B._row(r, doc, "DS-2026-001__00_vorlage", "text")
    assert row["gremium"] is None and row["sitzungsdatum"] is None
    assert row["sitzung_id"] is None


def test_build_db_session_row_ist_durchsuchbar_mit_neuen_spalten(tmp_path):
    db = str(tmp_path / "ft.db")
    session_row = {
        "doc_id": "sitzung__4711__protokoll_D1", "slug": "melle", "stadt": "Melle",
        "vorlagennummer": None, "betreff": "Rat der Stadt Melle", "rolle": "protokoll",
        "label": "Niederschrift", "body": "die kontroverse debatte um den radweg",
        "detail_url": "http://d", "pdf_view_url": "http://p.pdf",
        "gremium": "Rat der Stadt Melle", "sitzungsdatum": "2026-03-12",
        "sitzung_id": "melle:4711"}
    _build(db, [_row("VL-1", "melle", "Bebauungsplan", "text vorlage"), session_row])
    con = sqlite3.connect(db)
    try:
        r = con.execute("SELECT gremium, sitzungsdatum, sitzung_id FROM docs "
                        "WHERE rolle='protokoll'").fetchone()
        assert r == ("Rat der Stadt Melle", "2026-03-12", "melle:4711")
    finally:
        con.close()
    # Der Protokoll-Volltext ist durchsuchbar.
    assert _match(db, "radweg") == ["sitzung__4711__protokoll_D1"]


def test_append_db_self_heilt_altes_schema_ohne_sitzungsspalten(tmp_path):
    # Eine vor dem Feature gebaute DB hat keine gremium/sitzungsdatum/sitzung_id-
    # Spalten. _append_db muss sie ergänzen, statt am INSERT zu scheitern.
    db = str(tmp_path / "old.db")
    con = sqlite3.connect(db)
    con.execute("PRAGMA page_size=1024")
    con.execute("""CREATE TABLE docs(id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT,
        stadt TEXT, vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT,
        body TEXT, detail_url TEXT, pdf_view_url TEXT)""")
    con.execute("""CREATE VIRTUAL TABLE docs_fts USING fts5(betreff, body,
        content='docs', content_rowid='id', tokenize="unicode61 remove_diacritics 2")""")
    con.commit()
    con.close()
    n = B._append_db(db, [{
        "doc_id": "sitzung__1__protokoll_D", "slug": "melle", "stadt": "Melle",
        "vorlagennummer": None, "betreff": "Rat", "rolle": "protokoll",
        "label": "Niederschrift", "body": "protokolltext solaranlage",
        "detail_url": "http://d", "pdf_view_url": "http://p.pdf",
        "gremium": "Rat", "sitzungsdatum": "2026-03-12", "sitzung_id": "melle:1"}])
    assert n == 1
    assert _match(db, "solaranlage") == ["sitzung__1__protokoll_D"]
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT sitzung_id FROM docs").fetchone()[0] == "melle:1"
    finally:
        con.close()


def test_prune_loescht_nie_die_proto_db_und_nie_den_aktuellen_key():
    blobs = [
        _dbblob("data/fulltext-1.db", 1),
        _dbblob("data/fulltext-2.db", 2),
        _dbblob("data/fulltext-3.db", 3),
        _PruneBlob("data/fulltext-proto.db",
                   dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)),  # uralt
    ]
    s3 = _PruneBucket(blobs)
    # keep=1 würde ohne Schutz alles außer der neuesten löschen.
    deleted = B._prune_old_dbs(s3, keep_key="data/fulltext-3.db", keep=1)
    assert "data/fulltext-proto.db" not in deleted
    assert "data/fulltext-3.db" not in deleted
    proto = next(b for b in blobs if b.name.endswith("proto.db"))
    assert proto.deleted is False


# --- Force-Lauf (--all) darf OCR-Sidecars nicht zerstoeren -------------------
# Hintergrund: `--all` extrahiert ALLE Sidecars neu. Bei einem Bild-Scan findet
# pdfminer nichts -> body = "" -> das per Document AI muehsam gefuellte Sidecar
# waere ueberschrieben, das Dokument faellt aus der Volltextsuche und muss neu
# (kostenpflichtig) ge-OCR-t werden. 807 Dokumente waeren betroffen.

class _SidecarBucket:
    """Minimaler Bucket-Fake fuer _ensure_sidecar (Inhalt + put-Protokoll)."""

    def __init__(self, objects=None):
        self.objects = dict(objects or {})
        self.puts = []

    def get_blob(self, key):
        if key not in self.objects:
            return None
        outer = self

        class _B:
            name = key

            def download_as_bytes(self):
                return outer.objects[key]

        return _B()

    def blob(self, key):
        outer = self

        class _W:
            def __init__(self):
                self.cache_control = None
                self.name = key

            def upload_from_string(self, data, content_type=None):
                payload = data if isinstance(data, bytes) else data.encode()
                outer.objects[key] = payload
                outer.puts.append((key, payload))

        return _W()


def _sidecar_args(s3, monkeypatch, extrahiert: str):
    """_ensure_sidecar mit gefaelschtem Download + Extraktionsergebnis."""
    monkeypatch.setattr(B, "_download", lambda url: b"%PDF-fake")
    monkeypatch.setattr(B.pdftext, "extract_text", lambda pdf, timeout=None: extrahiert)
    rec = {"slug": "musterstadt"}
    doc = {"url": "https://x/musterstadt/vorlagen/DS-2026-003/01_scan.pdf"}
    return (s3, rec, doc, "01_scan")


def test_force_ueberschreibt_ein_ocr_sidecar_nicht_mit_leerem_text(monkeypatch):
    # Sidecar traegt OCR-Text; die Neu-Extraktion des Scans liefert nichts.
    ocr_text = "Satzung ueber die Erhebung der Gebuehren " * 20
    s3 = _SidecarBucket({"musterstadt/text/01_scan.txt": ocr_text.encode()})
    args = _sidecar_args(s3, monkeypatch, extrahiert="")

    res = B._ensure_sidecar(*args, force=True, dry_run=False)

    assert res["status"] == "cached"
    assert res["text"] == ocr_text
    assert s3.puts == [], "das gefuellte OCR-Sidecar darf nicht ueberschrieben werden"


def test_force_ersetzt_ein_leeres_sidecar_sehr_wohl(monkeypatch):
    # Leeres Sidecar (ocr_pending) + jetzt brauchbarer Text -> muss geschrieben werden.
    s3 = _SidecarBucket({"musterstadt/text/01_scan.txt": b""})
    neu = "Der Rat beschliesst die Erschliessung des Gewerbegebiets. " * 10
    args = _sidecar_args(s3, monkeypatch, extrahiert=neu)

    res = B._ensure_sidecar(*args, force=True, dry_run=False)

    assert res["status"] == "extracted"
    assert len(s3.puts) == 1


def test_force_ersetzt_gefuelltes_sidecar_bei_brauchbarem_neuem_text(monkeypatch):
    # Der eigentliche Zweck von --all: mehr Seiten -> laengerer Text -> ersetzen.
    s3 = _SidecarBucket({"musterstadt/text/01_scan.txt": b"kurzer alter Text " * 20})
    neu = "viel laengerer Text aus 60 statt 15 Seiten " * 50
    args = _sidecar_args(s3, monkeypatch, extrahiert=neu)

    res = B._ensure_sidecar(*args, force=True, dry_run=False)

    assert res["status"] == "extracted"
    assert len(s3.puts) == 1


# ---------------------------------------------------------------------------
# Nacht-Schritt: fehlende Sitzungstermine der Beratungsfolge nachtragen
# ---------------------------------------------------------------------------
def test_termine_nachtragen_laeuft_im_rebuild_und_nur_dort(monkeypatch):
    """Die Termin-Anreicherung ist ein Nacht-Schritt. Der stündliche Append darf
    sie nicht anstoßen: sie liest ALLE Sidecars und holt je OParl-Kommune die
    Meetings-Liste — zu teuer fürs Stundenbudget."""
    laeufe = []
    monkeypatch.setattr(B, "_termine_nachtragen", lambda: laeufe.append(1))
    monkeypatch.setattr(B, "_planzeiten_nachtragen", lambda: laeufe.append(2))
    monkeypatch.setattr(B, "_repair_index", lambda: None)
    monkeypatch.setattr(B, "run", lambda **kw: None)
    monkeypatch.setattr(B.hc, "ping_success", lambda *a, **k: None)

    monkeypatch.setattr("sys.argv", ["x", "--append"])
    B.main()
    assert laeufe == []

    monkeypatch.setattr("sys.argv", ["x", "--rebuild"])
    B.main()
    assert laeufe == [1, 2]


def test_termine_nachtragen_reisst_den_volltext_bau_nie_mit(monkeypatch):
    """Gleiche Haltung wie beim Index-Audit: ein Konsistenz-Schritt darf den
    Suchindex nicht kippen. Der nächste Nachtlauf versucht es erneut."""
    def _wirft(**kw):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(B.beratungstermine, "run", _wirft)

    B._termine_nachtragen()          # darf nicht werfen


def test_planzeiten_nachtragen_reisst_den_volltext_bau_nie_mit(monkeypatch):
    def _wirft(**kw):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(B.sitzungszeiten, "run", _wirft)

    B._planzeiten_nachtragen()       # darf nicht werfen


def test_planzeiten_nachtragen_pingt_nur_gesund(monkeypatch):
    """Der großzügige Deadman: gepingt wird nur ein Lauf, der Einladungen lesen
    konnte. Einladungen da, aber kein Text lesbar = kaputte Sidecar-Ableitung."""
    pings = []
    monkeypatch.setattr(B.hc, "ping_success", lambda name: pings.append(name))

    monkeypatch.setattr(B.sitzungszeiten, "run",
                        lambda **kw: {"kandidaten": 40, "gelesen": 38})
    B._planzeiten_nachtragen()
    assert pings == ["planzeiten"]

    monkeypatch.setattr(B.sitzungszeiten, "run",
                        lambda **kw: {"kandidaten": 40, "gelesen": 0})
    B._planzeiten_nachtragen()
    assert pings == ["planzeiten"]


def test_planzeiten_nachtragen_entfernt_nie(monkeypatch):
    """Das Entfernen unbelegter Ist-Zeiten ist die Einmal-Reparatur, nie der Betrieb."""
    aufrufe = []
    monkeypatch.setattr(B.sitzungszeiten, "run",
                        lambda **kw: aufrufe.append(kw) or {"kandidaten": 0})

    B._planzeiten_nachtragen()

    assert aufrufe and not aufrufe[0].get("entfernen_ist_zeiten")


def test_main_baut_ohne_credentials_keinen_gcs_client(monkeypatch):
    """Der Rebuild-Lauf darf am Ende keinen GCS-Client als ARGUMENT bauen.

    `pingwache.melden` verspricht, nie zu werfen — aber ein Argument wird vor
    dem Aufruf ausgewertet und liegt damit ausserhalb seines try/except. Mit
    `s3=s3util.get_client()` fiel in CI (ohne GCP-Credentials) ein
    DefaultCredentialsError aus `main()`, und im Job waere es ein Wurf nach
    erfolgreichem Rebuild und nach dem Erfolgs-Ping. `melden` holt sich den
    Client selbst, erst nach seiner CLOUD_RUN_JOB-Abfrage.
    """
    monkeypatch.setattr(B, "_termine_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_planzeiten_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_repair_index", lambda: None)
    monkeypatch.setattr(B, "run", lambda **kw: None)
    monkeypatch.setattr(B.hc, "ping_success", lambda *a, **k: None)

    def _kein_client(*a, **k):
        raise AssertionError("main() darf keinen GCS-Client bauen")
    monkeypatch.setattr(B.s3util, "get_client", _kein_client)
    gerufen = []
    monkeypatch.setattr(B.pingwache, "melden",
                        lambda **kw: gerufen.append(kw) or None)

    monkeypatch.setattr("sys.argv", ["x", "--rebuild"])
    B.main()

    assert gerufen and "s3" not in gerufen[0]


# --- Komprimierte Kopie der DB (data/fulltext-<hash>.db.zst) ----------------
# Der Such-Dienst lädt beim Kaltstart die ganze DB, und GCS→Cloud Run deckelt
# bei ~60–70 MiB/s je Instanz. zstd -3 drittelt die Bytes. ADDITIV: `db` bleibt
# die normale DB (alte Dienst-Revisionen lesen nur sie), die Kopie tritt als
# `db_zst` + `db_size` daneben.

class _ZstWriter(io.BytesIO):
    def __init__(self, ablage, key):
        super().__init__()
        self._ablage, self._key = ablage, key

    def close(self):
        self._ablage[self._key] = self.getvalue()
        super().close()


class _ZstObjekt:
    def __init__(self, ablage, key, kaputt=False):
        self._ablage, self._key, self._kaputt = ablage, key, kaputt
        self.cache_control = None

    def open(self, mode="rb", **kw):
        assert mode == "wb"
        if self._kaputt:
            raise OSError("GCS-Schluckauf")
        return _ZstWriter(self._ablage, self._key)


class _ZstBucket:
    def __init__(self, kaputt=False):
        self.ablage, self._kaputt = {}, kaputt

    def blob(self, key):
        return _ZstObjekt(self.ablage, key, self._kaputt)


def test_zst_kopie_entpackt_sich_zur_identischen_db(tmp_path):
    db = tmp_path / "f.db"
    _build(str(db), [_row("a", "melle", "Windpark", "Windpark am Hang " * 200)])
    s3 = _ZstBucket()

    zkey = B._upload_zst(s3, str(db), "data/fulltext-abc.db")

    assert zkey == "data/fulltext-abc.db.zst"
    entpackt = zstandard.ZstdDecompressor().decompressobj().decompress(s3.ablage[zkey])
    assert entpackt == db.read_bytes()
    assert len(s3.ablage[zkey]) < db.stat().st_size


def test_zst_upload_fehler_reisst_den_lauf_nicht_mit(tmp_path):
    """Ohne Kopie lädt der Dienst eben die normale DB — langsamer, aber der
    Index kommt trotzdem ins Manifest."""
    db = tmp_path / "f.db"
    _build(str(db), [_row("a", "melle", "Windpark", "Windpark")])

    assert B._upload_zst(_ZstBucket(kaputt=True), str(db), "data/fulltext-abc.db") is None


def test_next_manifest_traegt_zst_kopie_und_entpackte_groesse():
    m = B._next_manifest({"db": "data/fulltext-old.db"}, mode="append",
                         db_key="data/fulltext-new.db", now_iso="2026-09-24T10:00:00+00:00",
                         usable=3, db_zst="data/fulltext-new.db.zst", db_size=4096)
    assert m["db"] == "data/fulltext-new.db"
    assert m["db_zst"] == "data/fulltext-new.db.zst"
    assert m["db_size"] == 4096


def test_next_manifest_ohne_zst_erbt_nie_die_kopie_der_vorigen_db():
    """`_next_manifest` schreibt per dict(prev) fort. Ohne Kopie in diesem Lauf
    dürfte die Kopie der VORIGEN DB nicht stehen bleiben."""
    prev = {"db": "data/fulltext-old.db", "db_zst": "data/fulltext-old.db.zst",
            "db_size": 999}
    m = B._next_manifest(prev, mode="append", db_key="data/fulltext-new.db",
                         now_iso="2026-09-24T10:00:00+00:00", usable=3)
    assert not m.get("db_zst")
    assert not m.get("db_size")


def _zstblob(name, day, hour=0):
    return _PruneBlob(name, dt.datetime(2026, 7, day, hour, 1, tzinfo=dt.timezone.utc))


def test_prune_raeumt_die_zst_kopien_mit_ihrer_db_weg():
    blobs = []
    for d in (1, 2, 3, 4):
        blobs += [_dbblob(f"data/fulltext-{d}.db", d),
                  _zstblob(f"data/fulltext-{d}.db.zst", d)]
    s3 = _PruneBucket(blobs)

    deleted = B._prune_old_dbs(s3, keep_key="data/fulltext-4.db", keep=2)

    assert set(deleted) == {"data/fulltext-1.db", "data/fulltext-1.db.zst",
                            "data/fulltext-2.db", "data/fulltext-2.db.zst"}


def test_prune_behaelt_die_zst_kopie_des_aktuellen_keys():
    blobs = [_dbblob("data/fulltext-1.db", 1), _zstblob("data/fulltext-1.db.zst", 1),
             _dbblob("data/fulltext-5.db", 5), _dbblob("data/fulltext-6.db", 6)]
    s3 = _PruneBucket(blobs)

    # Aktuell ist die ÄLTESTE (z.B. ein Rückweg); keep=1 hielte sonst nur die 6.
    deleted = B._prune_old_dbs(s3, keep_key="data/fulltext-1.db", keep=1)

    assert "data/fulltext-1.db" not in deleted
    assert "data/fulltext-1.db.zst" not in deleted
    assert deleted == ["data/fulltext-5.db"]


def test_prune_raeumt_eine_verwaiste_zst_kopie_weg():
    blobs = [_zstblob("data/fulltext-1.db.zst", 1),
             _dbblob("data/fulltext-5.db", 5), _zstblob("data/fulltext-5.db.zst", 5)]
    s3 = _PruneBucket(blobs)

    deleted = B._prune_old_dbs(s3, keep_key="data/fulltext-5.db", keep=3)

    assert deleted == ["data/fulltext-1.db.zst"]


# --- --nur-zst: Kopie für die aktuelle DB nachziehen -------------------------
# Für den Übergang (Manifest ohne Kopie) und als Reparatur, wenn ein Upload der
# Kopie scheiterte. Das Manifest wird per CAS ergänzt, und nur, wenn es noch
# dieselbe DB nennt: ein Append dazwischen hätte schon eine eigene Kopie.

def _cas_fake(stand):
    def cas_update(bucket, key, mutator, **kw):
        assert key == B.MANIFEST_KEY
        neu = mutator(json.loads(json.dumps(stand["m"])))
        if neu is not None:
            stand["m"] = neu
        return neu
    return cas_update


def test_zst_nachziehen_ergaenzt_das_manifest(monkeypatch, tmp_path):
    db = tmp_path / "cur.db"
    _build(str(db), [_row("a", "melle", "Windpark", "Windpark")])
    stand = {"m": {"db": "data/fulltext-cur.db", "usable": 1}}
    monkeypatch.setattr(B, "_load_manifest", lambda s3: dict(stand["m"]))
    monkeypatch.setattr(B, "_fetch_current_db", lambda s3, m: str(db))
    monkeypatch.setattr(B.s3util, "cas_update", _cas_fake(stand))
    s3 = _ZstBucket()
    groesse = db.stat().st_size

    B.zst_nachziehen(s3)

    assert stand["m"] == {"db": "data/fulltext-cur.db", "usable": 1,
                          "db_zst": "data/fulltext-cur.db.zst",
                          "db_size": groesse}
    assert "data/fulltext-cur.db.zst" in s3.ablage


def test_zst_nachziehen_laesst_ein_inzwischen_neues_manifest_stehen(monkeypatch, tmp_path):
    db = tmp_path / "cur.db"
    _build(str(db), [_row("a", "melle", "Windpark", "Windpark")])
    stand = {"m": {"db": "data/fulltext-cur.db"}}
    monkeypatch.setattr(B, "_load_manifest", lambda s3: dict(stand["m"]))

    def fetch(s3, m):
        stand["m"] = {"db": "data/fulltext-neuer.db"}  # Append schreibt dazwischen
        return str(db)
    monkeypatch.setattr(B, "_fetch_current_db", fetch)
    monkeypatch.setattr(B.s3util, "cas_update", _cas_fake(stand))

    B.zst_nachziehen(_ZstBucket())

    assert stand["m"] == {"db": "data/fulltext-neuer.db"}


# ---------------------------------------------------------------------------
# Leer-Signal der komprimierten Kopie (seit 2026-09-24)
# ---------------------------------------------------------------------------
# Scheitert der zstd-Upload, läuft der Pass trotzdem sauber durch und das
# Manifest trägt keine Kopie. Der Such-Dienst fällt dann still auf die große
# DB zurück, und jeder Kaltstart kostet ~20 statt ~5 s. Das einzige Signal ist
# der ausbleibende Erfolgs-Ping (docs/alarme.md).
def test_kopie_gesund_nur_mit_passender_kopie():
    db = "data/fulltext-abc.db"
    assert B.kopie_gesund({"db": db, "db_zst": db + ".zst", "db_size": 100})
    assert not B.kopie_gesund({"db": db})
    assert not B.kopie_gesund({"db": db, "db_zst": None, "db_size": None})
    assert not B.kopie_gesund({"db": db, "db_zst": "data/fulltext-alt.db.zst", "db_size": 100})
    assert not B.kopie_gesund({"db": db, "db_zst": db + ".zst", "db_size": 0})
    assert not B.kopie_gesund(None)


def _rebuild_main(monkeypatch, manifest):
    pings = []
    monkeypatch.setattr(B, "_termine_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_planzeiten_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_repair_index", lambda: None)
    monkeypatch.setattr(B, "_split_erneuern", lambda: None)
    monkeypatch.setattr(B, "run", lambda **kw: manifest)
    monkeypatch.setattr(B.hc, "ping_success", lambda name: pings.append(name))
    monkeypatch.setattr(B.pingwache, "melden", lambda **kw: None)
    monkeypatch.setattr("sys.argv", ["x", "--rebuild"])
    B.main()
    return pings


def test_rebuild_pingt_nur_mit_komprimierter_kopie(monkeypatch):
    db = "data/fulltext-abc.db"
    assert _rebuild_main(monkeypatch, {"db": db, "db_zst": db + ".zst", "db_size": 9}) == [
        "fulltext_rebuild"]
    assert _rebuild_main(monkeypatch, {"db": db, "db_zst": None, "db_size": None}) == []
