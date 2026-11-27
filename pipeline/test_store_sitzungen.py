"""Tests für die Sitzung-Entität + Content-Hash-Änderungserkennung im Store.

Verhalten über die öffentliche store-Schnittstelle, gegen eine frische temporäre
SQLite-DB (kein Netz, kein GCS). Deckt ab:
- Sitzungen werden angelegt und sind idempotent (Re-Upsert = Update, kein Dup).
- Sitzungsdokumente: neu / unverändert / inhaltlich geändert (SHA-256) werden
  unterschieden -> Grundlage der Korrektur-/Genehmigungs-Erkennung.
- Die neue kommune-Facette existiert auf vorlagen und wird persistiert.
- Tagesordnungen (tops/tops_stand) im SQLite-Spiegel: Roundtrip + Merge-Regel.
"""
import json
import sqlite3

import store


def _conn(tmp_path):
    c = store.connect(db_path=str(tmp_path / "t.db"))
    store.init_db(c)
    return c


def _sitzung(**over):
    rec = {"slug": "melle", "stadt": "Melle", "quelle": "session",
           "source_id": "8248", "gremium": "Rat der Stadt Melle",
           "sitzungsdatum": "2026-02-12", "oeffentlich": 1,
           "kommune": "Stadt Melle", "detail_url": "https://x/si0057.asp?__ksinr=8248"}
    rec.update(over)
    return rec


def _doc(**over):
    d = {"doktyp": "protokoll", "status": None, "label": "Protokoll öffentlich",
         "quelle_doc_id": "137757", "pdf_url": "https://x/getfile.asp?id=137757&type=do",
         "s3_key": "melle/sitzungen/8248/00_protokoll.pdf", "s3_url": "gs://b/…",
         "bytes": 1000, "sha256": "hashA", "freigabedatum": "2026-03-20"}
    d.update(over)
    return d


def test_init_db_legt_sitzungs_tabellen_an(tmp_path):
    c = _conn(tmp_path)
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "sitzungen" in tables
    assert "sitzungsdokumente" in tables


def test_upsert_sitzung_ist_idempotent(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung())
    assert sid == "melle:8248"
    # zweiter Upsert mit geänderten Metadaten -> Update, kein zweiter Datensatz
    store.upsert_sitzung(c, _sitzung(gremium="Rat der Stadt Melle (öffentlich)"))
    rows = c.execute("SELECT gremium FROM sitzungen WHERE id=?", (sid,)).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "Rat der Stadt Melle (öffentlich)"


def test_neues_sitzungsdokument_wird_als_new_erkannt(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung())
    assert store.upsert_sitzungsdokument(c, sid, "melle", _doc()) == "new"
    docs = store.sitzungsdokumente_for(c, sid)
    assert len(docs) == 1 and docs[0]["doktyp"] == "protokoll"


def test_gleiches_dokument_gleicher_hash_ist_unchanged(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung())
    store.upsert_sitzungsdokument(c, sid, "melle", _doc())
    # erneut mit identischem sha256 -> unverändert, kein Duplikat
    assert store.upsert_sitzungsdokument(c, sid, "melle", _doc()) == "unchanged"
    assert len(store.sitzungsdokumente_for(c, sid)) == 1


def test_gleicher_key_neuer_hash_ist_changed(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung())
    store.upsert_sitzungsdokument(c, sid, "melle", _doc(sha256="hashA"))
    # gleiche Datei-URL (gleicher s3_key), aber neuer Inhalt -> Korrektur/Neufassung
    res = store.upsert_sitzungsdokument(c, sid, "melle", _doc(sha256="hashB", bytes=2000))
    assert res == "changed"
    docs = store.sitzungsdokumente_for(c, sid)
    assert len(docs) == 1
    assert docs[0]["sha256"] == "hashB" and docs[0]["bytes"] == 2000


def test_genehmigte_fassung_als_zweites_dokument(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung())
    store.upsert_sitzungsdokument(c, sid, "melle", _doc(status="vorlaeufig"))
    # genehmigte Niederschrift kommt als eigenes Dokument (anderer Key) hinzu
    res = store.upsert_sitzungsdokument(c, sid, "melle", _doc(
        status="genehmigt", quelle_doc_id="140000",
        s3_key="melle/sitzungen/8248/01_protokoll_genehmigt.pdf", sha256="hashC"))
    assert res == "new"
    docs = store.sitzungsdokumente_for(c, sid)
    assert {d["status"] for d in docs} == {"vorlaeufig", "genehmigt"}


TOP = {"nummer": "Ö 4.2.1", "betreff": "Änderungsantrag der Gruppe",
       "oeffentlich": True, "reihenfolge": 12, "vorlage_source_id": "9144672",
       "vorlagennummer": "VO/2026/8330", "vorlage_id": "oparla:9144672",
       "beschlussart": None, "bemerkung": "Tischvorlage"}


def _tops_von(conn, sid):
    """Liest die gespeicherte Tagesordnung zurück (JSON-Text -> Python)."""
    row = conn.execute("SELECT tops, tops_stand FROM sitzungen WHERE id=?",
                       (sid,)).fetchone()
    tops = json.loads(row["tops"]) if row["tops"] is not None else None
    return tops, row["tops_stand"]


def test_sitzung_tops_roundtrip(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung(tops=[TOP], tops_stand="2026-06-28"))
    tops, stand = _tops_von(c, sid)
    # Struktur muss identisch zurückkommen, nicht als JSON-String verpackt
    assert tops == [TOP]
    assert isinstance(tops[0], dict)
    assert stand == "2026-06-28"


def test_sitzung_ohne_tops_loescht_vorhandene_nicht(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung(tops=[TOP], tops_stand="2026-06-28"))
    # Der stündliche Dokumenten-Lauf kennt keine TOPs. Ein fehlendes Feld heisst
    # "nie nachgesehen" und darf den Stand des Kalenderlaufs nicht wegräumen.
    store.upsert_sitzung(c, _sitzung(gremium="Rat der Stadt Melle (neu)"))
    tops, stand = _tops_von(c, sid)
    assert tops == [TOP]
    assert stand == "2026-06-28"


def test_leere_tops_liste_ueberschreibt_den_bestand(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung(tops=[TOP], tops_stand="2026-06-28"))
    # Eine leere Liste heisst "nachgesehen, nichts gefunden" -> wird geschrieben.
    store.upsert_sitzung(c, _sitzung(tops=[], tops_stand="2026-06-30"))
    tops, stand = _tops_von(c, sid)
    assert tops == []
    assert stand == "2026-06-30"


def test_tops_stand_ohne_tops_datiert_den_bestand_nicht_vor(tmp_path):
    c = _conn(tmp_path)
    sid = store.upsert_sitzung(c, _sitzung(tops=[TOP], tops_stand="2026-06-28"))
    # Der Stand gehört zur Tagesordnung. Ohne neue TOPs bleibt er, wie er war.
    store.upsert_sitzung(c, _sitzung(tops_stand="2026-06-30"))
    assert _tops_von(c, sid) == ([TOP], "2026-06-28")


def test_alte_db_ohne_tops_spalten_wird_migriert(tmp_path):
    # DB aus der Zeit vor den Tagesordnungen: Tabelle sitzungen ohne tops.
    db = str(tmp_path / "alt.db")
    alt = sqlite3.connect(db)
    alt.execute("""
        CREATE TABLE sitzungen (
            id TEXT PRIMARY KEY, slug TEXT, stadt TEXT, quelle TEXT,
            source_id TEXT, gremium TEXT, gremium_id TEXT, sitzungsdatum TEXT,
            oeffentlich INTEGER, kommune TEXT, detail_url TEXT)
    """)
    alt.execute("INSERT INTO sitzungen (id, slug, source_id, gremium) VALUES (?,?,?,?)",
                ("melle:8248", "melle", "8248", "Rat der Stadt Melle"))
    alt.commit()
    alt.close()

    c = store.connect(db_path=db)
    store.init_db(c)
    cols = {r[1] for r in c.execute("PRAGMA table_info(sitzungen)")}
    assert {"tops", "tops_stand"} <= cols
    # Bestand bleibt erhalten und lässt sich weiter beschreiben
    store.upsert_sitzung(c, _sitzung(tops=[TOP], tops_stand="2026-06-28"))
    assert _tops_von(c, "melle:8248") == ([TOP], "2026-06-28")


def test_kommune_facette_auf_vorlagen(tmp_path):
    c = _conn(tmp_path)
    rec = {"slug": "bersenbrueck", "stadt": "Bersenbrück", "quelle": "session",
           "source_id": "5039", "vorlagennummer": "5039/2026", "betreff": "Test",
           "dienststelle": "Gemeinde Alfhausen", "vorlagenart": "Beschlussvorlage",
           "freigabedatum": "2026-05-01", "detail_url": "https://x",
           "kommune": "Gemeinde Alfhausen"}
    store.upsert_meta(c, [rec])
    row = c.execute("SELECT kommune FROM vorlagen WHERE id=?",
                    ("bersenbrueck:5039",)).fetchone()
    assert row["kommune"] == "Gemeinde Alfhausen"
