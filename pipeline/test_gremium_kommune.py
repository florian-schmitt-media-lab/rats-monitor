"""Die Kommune am GREMIUM — von der Quelle bis in `data/gremien.json`.

Ein Amtsportal trägt die Gremien mehrerer Gemeinden unter EINEM Slug, und dort
ist der Gremiumsname nicht eindeutig: ein Amtsportal führt „Gemeindevertretung"
dreizehnmal. Die Sitzungsseite verbindet Sitzung und Besetzung über den NAMEN
(`frontend/lib/gremien.ts`) — ohne eine zweite Angabe zeigt sie in einem Amt die
Mitglieder einer FREMDEN Gemeinde, nicht etwa gar keine.

`sitzungen.json` trägt die Kommune je Sitzung längst; hier kommt die andere
Seite dazu. Der Wert ist ZEICHENGLEICH mit dem der Sitzung: jeder Adapter
benutzt dieselbe Ableitung mit demselben Rückfall wie sein Sitzungs-Pfad —
sonst träfe der Join im Frontend nicht.
"""
import store


def _fresh():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def test_gremien_hat_die_spalte_kommune():
    cols = {r[1] for r in _fresh().execute("PRAGMA table_info(gremien)")}
    assert "kommune" in cols


def test_upsert_gremium_schreibt_die_kommune():
    conn = _fresh()
    store.upsert_gremium(conn, {"slug": "sessiong", "stadt": "Amt Probeinsel",
                                "quelle": "session", "source_id": "21",
                                "name": "Gemeindevertretung",
                                "kommune": "Gemeinde Lindendorf"})
    row = conn.execute("SELECT kommune FROM gremien WHERE id='sessiong:21'").fetchone()
    assert row[0] == "Gemeinde Lindendorf"


def test_ein_leerer_lauf_ueberschreibt_die_kommune_nicht():
    """Dieselbe Regel wie bei `upsert_person`/`upsert_mitgliedschaft`: ein
    Lauf ohne die Angabe (Amt-Mandant, abgeleitetes Gremium ohne Ortsname)
    darf einen bereits gefüllten Wert nicht leeren."""
    conn = _fresh()
    rec = {"slug": "sessiong", "stadt": "Amt Probeinsel", "quelle": "session",
           "source_id": "21", "name": "Gemeindevertretung"}
    store.upsert_gremium(conn, {**rec, "kommune": "Gemeinde Lindendorf"})
    store.upsert_gremium(conn, rec)                      # zweiter Lauf ohne Angabe
    row = conn.execute("SELECT kommune FROM gremien WHERE id='sessiong:21'").fetchone()
    assert row[0] == "Gemeinde Lindendorf"


def test_migration_ergaenzt_die_spalte_in_einer_alt_db():
    conn = store.connect(":memory:")
    conn.execute("CREATE TABLE gremien (id TEXT PRIMARY KEY, slug TEXT, stadt TEXT, "
                 "quelle TEXT, source_id TEXT, name TEXT, kurzname TEXT, art TEXT, "
                 "detail_url TEXT)")
    conn.execute("INSERT INTO gremien (id, slug, name) VALUES ('melle:9','melle','Rat')")
    conn.commit()
    store.init_db(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(gremien)")}
    assert "kommune" in cols
    assert conn.execute("SELECT name FROM gremien WHERE id='melle:9'").fetchone()[0] == "Rat"


# ---------------------------------------------------------------------------
# data/gremien.json (s3gremien)
# ---------------------------------------------------------------------------
def _gremium(conn, **kw):
    rec = {"slug": "sessiong", "stadt": "Amt Probeinsel", "quelle": "session",
           "source_id": "21", "name": "Gemeindevertretung"}
    rec.update(kw)
    return store.upsert_gremium(conn, rec)


def test_der_index_traegt_die_kommune():
    import s3gremien
    conn = _fresh()
    _gremium(conn, kommune="Gemeinde Lindendorf")
    eintrag = s3gremien.build_for_slug(conn, "sessiong")[0]
    assert eintrag["kommune"] == "Gemeinde Lindendorf"


def test_ohne_kommune_steht_das_feld_gar_nicht_im_index():
    """`gremien.json` geht komplett an jeden Client. Ein `"kommune": null` an
    rund 3.000 Gremien waere reines Gewicht — dieselbe Regel wie bei
    `aufgeloest` und `partei`: das Feld erscheint nur, wenn es etwas sagt."""
    import s3gremien
    conn = _fresh()
    _gremium(conn, slug="melle", stadt="Melle", name="Rat der Stadt Melle")
    eintrag = s3gremien.build_for_slug(conn, "melle")[0]
    assert "kommune" not in eintrag


def test_der_index_baut_auch_aus_einer_db_ohne_die_spalte():
    """`build_gremien_index.baue` laeuft auf einer Feld-DB, die die Migration
    noch nicht gesehen hat — das darf sie nicht mit einem SQL-Fehler killen."""
    import s3gremien
    conn = store.connect(":memory:")
    conn.execute("CREATE TABLE gremien (id TEXT PRIMARY KEY, slug TEXT, stadt TEXT, "
                 "quelle TEXT, source_id TEXT, name TEXT, kurzname TEXT, art TEXT, "
                 "detail_url TEXT)")
    conn.execute("CREATE TABLE mitgliedschaften (id INTEGER PRIMARY KEY, slug TEXT, "
                 "person_id TEXT, gremium_id TEXT, rolle TEXT, von TEXT, bis TEXT)")
    conn.execute("CREATE TABLE personen (id TEXT PRIMARY KEY, name TEXT, nachname TEXT, "
                 "fraktion TEXT, canonical_id TEXT, partei TEXT)")
    conn.execute("INSERT INTO gremien (id, slug, name) VALUES ('melle:9','melle','Rat')")
    conn.commit()
    eintraege = s3gremien.build_for_slug(conn, "melle")
    assert [e["name"] for e in eintraege] == ["Rat"]
    assert "kommune" not in eintraege[0]


# ---------------------------------------------------------------------------
# Die vier Amts-Adapter: die Ableitung existierte schon, sie war nur beim
# Gremien-Scrape nicht verdrahtet. Jeder benutzt dieselbe Funktion mit
# demselben Rueckfall wie sein Sitzungs-Pfad — sonst schrieben die beiden
# Seiten verschiedene Namen und der Join im Frontend traefe nicht.
# ---------------------------------------------------------------------------
from unittest.mock import MagicMock

import scrape_stammdaten as SS

import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _ohne_pausen(monkeypatch):
    """Die Netz-Shells pausieren zwischen den Requests — im Test nicht."""
    monkeypatch.setattr(SS.time, "sleep", lambda *_a, **_k: None)


def _temp_db(monkeypatch, tmp_path):
    db = str(tmp_path / "t.db")
    orig = store.connect
    monkeypatch.setattr(store, "connect", lambda *a, **k: orig(db))
    monkeypatch.setattr(SS.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(SS.s3util, "get_client", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kein GCS")))
    return db


def _kommunen(db, slug):
    conn = store.connect(db)
    out = {r["name"]: r["kommune"] for r in conn.execute(
        "SELECT name, kommune FROM gremien WHERE slug=?", (slug,))}
    conn.close()
    return out


class _MandantenSession:
    """Antwortet je nach `__cpanr`: eine Gremienzeile mit dem Mandanten im Namen.

    Ohne `__cpanr` (die Amt-Sicht) steht dort der Amtsausschuss — genau so
    verhaelt sich das Portal (s. `adapter_session.parse_mandanten`)."""

    def __init__(self, info_html, ext="asp"):
        self.info_html, self.ext, self.urls = info_html, ext, []

    def get(self, url, **kw):
        import re as _re
        self.urls.append(url)
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        # Ein Portal kann auf einem Host `info.<domain>` liegen — ein
        # Substring-Test auf "info." traefe dort JEDE Maske.
        if url.endswith(("info.asp", "info.php")):
            resp.text = self.info_html
        else:
            m = _re.search(r"__cpanr=(\d+)", url)
            nr, name = (m.group(1), "Gemeindevertretung") if m else ("1", "Amtsausschuss")
            resp.text = (f'<html><body><a href="kp0040.{self.ext}?__kgrnr={nr}">'
                         f'{name}</a></body></html>')
        return resp


def test_session_bestandskommune_bekommt_keine_kommune():
    """Ein Portal, eine Kommune: es gibt nichts abzuleiten, und ein Wert waere
    nur Gewicht in `gremien.json`."""
    import adapter_session as A
    sess = _MandantenSession("<html></html>")
    gremien = SS.session_list_gremien(sess, A.CITIES["melle"])
    assert [g.get("kommune") for g in gremien] == [None]


def test_session_scrape_schreibt_die_kommune_in_die_db(tmp_path, monkeypatch):
    import adapter_session as A
    db = _temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(SS, "make_session", lambda: MagicMock())
    monkeypatch.setattr(SS, "session_list_gremien", lambda s, cfg: [
        {"source_id": "11", "name": "Gemeindevertretung",
         "detail_url": "http://x/g", "kommune": "Gemeinde Lindendorf"},
        {"source_id": "1", "name": "Amtsausschuss",
         "detail_url": "http://x/a", "kommune": None}])
    monkeypatch.setattr(SS, "session_parse_mitglieder", lambda s, cfg, nr: [])
    SS.scrape_gremien_session(PC.cfg("sessiong"), workers=1)
    assert _kommunen(db, "sessiong") == {"Gemeindevertretung": "Gemeinde Lindendorf",
                                           "Amtsausschuss": None}


def test_rubin_gremium_erbt_die_kommune_seiner_koerperschaft(tmp_path, monkeypatch):
    """more! rubin nennt die Kommune an der KÖRPERSCHAFT des Gremiums;
    `adapter_gremieninfo.list_gremien` legt sie schon ans Gremium (und hat den
    Zweckverband dabei bereits auf den Portal-Traeger zurueckgesetzt) — hier
    fehlte nur die Durchreichung in die DB."""
    import adapter_gremieninfo as GI
    db = _temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(SS, "make_session", lambda: MagicMock())
    monkeypatch.setattr(GI, "list_gremien", lambda s, cfg: [
        {"source_id": "HO-GV", "name": "Gemeindevertretung", "mitglieder": [],
         "kommune": "Gemeinde Hörnum"},
        {"source_id": "AZV", "name": "Verbandsversammlung", "mitglieder": [],
         "kommune": "Amt Landschaft Sylt"}])
    SS.scrape_gremien_rubin(GI.CITIES["amtsylt"])
    assert _kommunen(db, "amtsylt") == {"Gemeindevertretung": "Gemeinde Hörnum",
                                        "Verbandsversammlung": "Amt Landschaft Sylt"}


def test_allrisnet_gremium_erbt_die_kommune_aus_seinem_namen(tmp_path, monkeypatch):
    """Amt Ahornbach: die Gemeinde steht im Gremiumnamen. Benutzt wird
    `adapter_allrisnet.kommune_aus_gremien` — dieselbe Funktion, die der
    Vorlagen-/Sitzungs-Pfad schon fuer den Kommune-Split benutzt, samt ihres
    Rueckfalls auf das Amt."""
    import adapter_allrisnet as AN
    db = _temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(SS, "make_session", lambda: MagicMock())
    monkeypatch.setattr(AN, "list_gremien", lambda s, cfg: [
        {"source_id": "5", "name": "Gemeindevertretung der Gemeinde Farnkamp",
         "detail_url": "http://x/5"},
        {"source_id": "1", "name": "Amtsausschuss", "detail_url": "http://x/1"}])
    monkeypatch.setattr(AN, "list_mitglieder", lambda s, cfg, gid: [])
    SS.scrape_gremien_allrisnet(PC.cfg("allrisneta"), workers=1)
    assert _kommunen(db, "allrisneta") == {
        "Gemeindevertretung der Gemeinde Farnkamp": "Gemeinde Farnkamp",
        "Amtsausschuss": "Amt Ahornbach"}
