"""Pass der Stufe 1: inkrementell, gebremst, mit eigenem Leer-Signal."""
import json
import sqlite3

import storyalarm
import storyalarm_zustand as sz
from fake_gcs import FakeBucket

HEUTE = "2026-10-12"
BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


def _db(tmp_path, zeilen):
    pfad = tmp_path / "f.db"
    if pfad.exists():
        pfad.unlink()
    con = sqlite3.connect(pfad)
    con.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT, stadt TEXT,"
                " vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT, body TEXT,"
                " detail_url TEXT, pdf_view_url TEXT, gremium TEXT, sitzungsdatum TEXT, sitzung_id TEXT)")
    for z in zeilen:
        con.execute("INSERT INTO docs(doc_id, slug, vorlagennummer, betreff, rolle, body, sitzungsdatum, sitzung_id)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (z["doc_id"], z.get("slug", "musterstadt"), z.get("vorlagennummer"), z.get("betreff", ""),
                     z["rolle"], z["body"], z.get("sitzungsdatum"), z.get("sitzung_id")))
    con.commit()
    con.close()
    return str(pfad)


def _rec(vid, nummer, datum="2026-09-01", art="Mitteilungsvorlage", betreff="Genehmigung der Haushaltssatzung"):
    stem = nummer.replace("/", "_")
    return {"id": vid, "slug": "musterstadt", "vorlagennummer": nummer, "betreff": betreff,
            "vorlagenart": art, "freigabedatum": datum,
            "pdf_view_url": f"{BASE}/musterstadt/vorlagen/{stem}/00_vorlage.pdf", "beratungen": []}


TEXT_AUFSICHT = ("Das MI hat mit Schreiben vom 14.04.2026 die Haushaltssatzung der Stadt "
                 "Musterstadt eingeschränkt genehmigt.")
BELEG = {"ergebnis": "angenommen", "mehrheit": "mehrheitlich", "stufe": "protokoll",
         "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-06-23",
         "beleg": "Abstimmungsergebnis: Mehrheitlich gegen die Fraktion Liste Föhre und die Fraktion Stadtliste angenommen",
         "pdf_url": f"{BASE}/musterstadt/sitzungen/rat-2026-06-23/protokoll.pdf"}


def _quellen(records=None, status=None):
    return {"records": records if records is not None else [_rec("musterstadt:1", "DS/2026/8238")],
            "status": status if status is not None else {"musterstadt:2": BELEG},
            "personen": []}


def _lauf(tmp_path, privat, *, zeilen=None, quellen=None, **kw):
    db = _db(tmp_path, zeilen if zeilen is not None else
             [{"doc_id": "DS_2026_8238__00_vorlage", "rolle": "vorlage", "body": TEXT_AUFSICHT,
               "vorlagennummer": "DS/2026/8238"}])
    stats = {}
    storyalarm.run_stufe1(None, db, HEUTE, stats, ["musterstadt"], privat=privat,
                          quellen=quellen or _quellen(), **kw)
    return stats


def test_lauf_schreibt_kandidaten_ins_journal_und_markiert_gescannt(tmp_path):
    privat = FakeBucket()
    stats = _lauf(tmp_path, privat)
    j = privat.json("storyalarm/zustand/musterstadt.json")
    assert sorted(k["signal"] for k in j["kandidaten"].values()) == ["aufsichts_konflikt", "koalitionsbruch"]
    g = privat.json("storyalarm/gescannt/musterstadt.json")
    assert g["docids"] == {"DS_2026_8238__00_vorlage": len(TEXT_AUFSICHT)}
    assert "musterstadt:2" in g["belege"]
    assert stats["slugs"]["musterstadt"]["kandidaten"] == 2
    assert storyalarm.lauf_gesund(stats)


def test_zweiter_lauf_scannt_nichts_neu(tmp_path):
    privat = FakeBucket()
    _lauf(tmp_path, privat)
    stats = _lauf(tmp_path, privat)
    s = stats["slugs"]["musterstadt"]
    assert s["sidecars_gescannt"] == 0 and s["belege_neu"] == 0


def test_dry_run_schreibt_nichts(tmp_path):
    privat = FakeBucket()
    stats = _lauf(tmp_path, privat, dry_run=True)
    assert privat.puts == []
    assert stats["slugs"]["musterstadt"]["kandidaten"] == 2


def test_altersbremse_haelt_alte_dokumente_aus_der_nacht(tmp_path):
    privat = FakeBucket()
    alt = _quellen(records=[_rec("musterstadt:1", "DS/2021/0001", datum="2021-06-01")], status={})
    stats = _lauf(tmp_path, privat, quellen=alt, max_alter_tage=120,
                  zeilen=[{"doc_id": "DS_2021_0001__00_vorlage", "rolle": "vorlage", "body": TEXT_AUFSICHT}])
    s = stats["slugs"]["musterstadt"]
    assert s["sidecars_gescannt"] == 0 and s["zu_alt"] == 1
    # nicht als gescannt markiert: der explizite Backfill holt es später
    assert sz.lade_gescannt(privat, "musterstadt")["docids"] == {}


def test_since_scannt_auch_bereits_gescanntes_erneut(tmp_path):
    privat = FakeBucket()
    _lauf(tmp_path, privat)
    stats = _lauf(tmp_path, privat, since="2021-01-01")
    assert stats["slugs"]["musterstadt"]["sidecars_gescannt"] == 1


def test_zeitbudget_bricht_sauber_ab_und_der_rest_kommt_morgen(tmp_path):
    privat = FakeBucket()
    uhr = iter([0] + [1000] * 20)
    stats = _lauf(tmp_path, privat, max_laufzeit_sec=600, uhr=lambda: next(uhr))
    s = stats["slugs"]["musterstadt"]
    assert s["abgebrochen"] is True
    assert sz.lade_gescannt(privat, "musterstadt")["docids"] == {}


def test_einladung_wird_nicht_gescannt(tmp_path):
    privat = FakeBucket()
    stats = _lauf(tmp_path, privat, zeilen=[{"doc_id": "sitzung__1__einladung_2", "rolle": "einladung",
                                             "body": TEXT_AUFSICHT, "sitzung_id": "musterstadt:1"}])
    assert stats["slugs"]["musterstadt"]["sidecars_gescannt"] == 0


def test_kein_privater_bucket_ist_ein_fehler_kein_wurf(tmp_path, monkeypatch):
    monkeypatch.setattr(storyalarm.s3util, "_ENV", {})
    stats = {}
    storyalarm.run_stufe1(None, _db(tmp_path, []), HEUTE, stats, ["musterstadt"], quellen=_quellen())
    assert stats["fehler"] and not storyalarm.lauf_gesund(stats)


def test_stand_haelt_die_letzten_laeufe(tmp_path):
    privat = FakeBucket()
    _lauf(tmp_path, privat)
    stand = privat.json("storyalarm/stand.json")
    assert stand["laeufe"][-1]["stufe"] == 1
    assert stand["laeufe"][-1]["slugs"]["musterstadt"]["kandidaten"] == 2


# --- Leer-Signal ------------------------------------------------------------

def _s(**kw):
    basis = {"vorlagen_neu": 0, "sidecars_gescannt": 0, "belege_neu": 0, "form_akteure": 0,
             "form_zahlen": 0, "form_keine": 0, "rest_unparsed": 0}
    basis.update(kw)
    return {"slugs": {"musterstadt": basis}, "fehler": []}


def test_ruhige_nacht_ist_gesund():
    assert storyalarm.lauf_gesund(_s())


def test_bestand_waechst_aber_nichts_gescannt_ist_krank():
    assert not storyalarm.lauf_gesund(_s(vorlagen_neu=25, sidecars_gescannt=0))
    assert storyalarm.lauf_gesund(_s(vorlagen_neu=25, sidecars_gescannt=3))
    assert storyalarm.lauf_gesund(_s(vorlagen_neu=19, sidecars_gescannt=0))


def test_parser_kollaps_ist_krank():
    assert not storyalarm.lauf_gesund(_s(belege_neu=20, form_keine=20))
    assert storyalarm.lauf_gesund(_s(belege_neu=20, form_keine=19, form_akteure=1))
    assert not storyalarm.lauf_gesund(_s(belege_neu=20, form_akteure=20, rest_unparsed=11))


def test_befunde_nennen_den_grund():
    (b,) = storyalarm.befunde(_s(vorlagen_neu=25, sidecars_gescannt=0))
    assert "musterstadt" in b and "25" in b


# --- Schalter --------------------------------------------------------------

def test_slugs_aus_env_default_leer_und_mehrere_trenner():
    assert storyalarm.slugs_aus_env({}) == []
    assert storyalarm.slugs_aus_env({"STORYALARM_SLUGS": "musterstadt; melle,uetersen"}) == [
        "musterstadt", "melle", "uetersen"]


def test_stufe2_ist_benannt_aber_nicht_gebaut():
    import inspect
    assert "run_stufe2" in dir(storyalarm)
    assert "run_stufe2(" not in inspect.getsource(storyalarm.run_stufe1)


# --- Befunde aus dem Gegenlesen ---------------------------------------------

def test_vorlagen_neu_zaehlt_den_tag_des_letzten_laufs_mit():
    # Der Job läuft 01:00/02:00 UTC; Vorlagen des Lauftags kommen erst danach.
    recs = [_rec("musterstadt:1", "DS/2026/0001", datum="2026-10-11"),
            _rec("musterstadt:2", "DS/2026/0002", datum="2026-10-12"),
            _rec("musterstadt:3", "DS/2026/0003", datum="2026-10-10"),
            dict(_rec("melle:4", "X"), slug="melle", freigabedatum="2026-10-12")]
    assert storyalarm.vorlagen_neu(recs, "musterstadt", "2026-10-11T02:10:00+00:00") == 2
    assert storyalarm.vorlagen_neu(recs, "musterstadt", None) is None


def test_leer_signal_greift_ueber_die_berechnung(tmp_path):
    privat = FakeBucket()
    privat.setze("storyalarm/gescannt/musterstadt.json",
                 {"v": 1, "docids": {}, "belege": {}, "lauf": "2026-10-11T02:00:00+00:00"})
    recs = [_rec(f"musterstadt:{i}", f"DS/2026/{i:04d}", datum="2026-10-11") for i in range(25)]
    stats = _lauf(tmp_path, privat, zeilen=[], quellen=_quellen(records=recs, status={}))
    assert stats["slugs"]["musterstadt"]["vorlagen_neu"] == 25
    assert not storyalarm.lauf_gesund(stats)


def test_unbekannter_slug_ist_ein_befund(tmp_path):
    db = _db(tmp_path, [{"doc_id": "DS_2026_8238__00_vorlage", "rolle": "vorlage", "body": TEXT_AUFSICHT}])
    stats = {}
    storyalarm.run_stufe1(None, db, HEUTE, stats, ["musterstädt"], privat=FakeBucket(), quellen=_quellen())
    assert stats["slugs"]["musterstädt"]["records_gesamt"] == 0
    assert not storyalarm.lauf_gesund(stats)
    assert any("musterstädt" in b for b in storyalarm.befunde(stats))


def test_db_ohne_den_slug_ist_ein_befund(tmp_path):
    stats = _lauf(tmp_path, FakeBucket(), zeilen=[])
    assert stats["slugs"]["musterstadt"]["db_zeilen"] == 0
    assert not storyalarm.lauf_gesund(stats)


def test_neueste_vorlage_kommt_vor_alten_sitzungsdokumenten_dran(tmp_path):
    # Vorlagen tragen in der DB kein sitzungsdatum; ein Abbruch am Zeitbudget
    # darf nicht ausgerechnet die Vorlagen der letzten Nacht treffen.
    privat = FakeBucket()
    zeilen = [{"doc_id": "sitzung__9__protokoll_1", "rolle": "protokoll", "body": "Protokoll ohne Befund.",
               "sitzungsdatum": "2026-01-10", "sitzung_id": "musterstadt:9"},
              {"doc_id": "DS_2026_8238__00_vorlage", "rolle": "vorlage", "body": TEXT_AUFSICHT}]
    uhr = iter([0, 0] + [1000] * 20)
    stats = _lauf(tmp_path, privat, zeilen=zeilen, max_laufzeit_sec=600, uhr=lambda: next(uhr))
    assert sz.lade_gescannt(privat, "musterstadt")["docids"] == {"DS_2026_8238__00_vorlage": len(TEXT_AUFSICHT)}
    assert stats["slugs"]["musterstadt"]["abgebrochen"] is True


def test_db_verbindung_wird_auch_beim_abbruch_geschlossen(tmp_path, monkeypatch):
    offen = []
    echt = sqlite3.connect

    class _Con:
        def __init__(self, *a, **k):
            self._c = echt(*a, **k)
            offen.append(self)
            self.zu = False

        def execute(self, *a, **k):
            return self._c.execute(*a, **k)

        def close(self):
            self.zu = True
            self._c.close()
    db = _db(tmp_path, [{"doc_id": "DS_2026_8238__00_vorlage", "rolle": "vorlage", "body": TEXT_AUFSICHT}])
    monkeypatch.setattr(storyalarm.sqlite3, "connect", _Con)
    uhr = iter([0] + [1000] * 20)
    storyalarm.run_stufe1(None, db, HEUTE, {}, ["musterstadt"], privat=FakeBucket(),
                          quellen=_quellen(), max_laufzeit_sec=600, uhr=lambda: next(uhr))
    assert offen and all(c.zu for c in offen)
