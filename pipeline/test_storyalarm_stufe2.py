"""Nachtlauf Stufe 2: offene Kandidaten -> Zuordnung, Recherche, Veröffentlichung."""
import copy

import pytest

import build_fulltext_db as bfd
import storyalarm_fund
import storyalarm_store as st
import storyalarm_stufe2 as s2
import storyalarm_werkzeug as wz
from fake_gcs import FakeBucket
from test_storyalarm_recherche import DOC, HEUTE, KANDIDAT, FakeLaufzeit, dossier
from test_storyalarm_werkzeug import EXPLORER, PERSONEN, STATUS, ZEILEN

ZUSTAND = "storyalarm/zustand/musterstadt.json"
AN = {"STORYALARM_RECHERCHE_MAX_PRO_LAUF": "5", "STORYALARM_BUDGET_USD_MONAT": "10",
      "STORYALARM_SLUGS": "musterstadt"}


@pytest.fixture
def werkzeuge(tmp_path):
    pfad = str(tmp_path / "mini.db")
    bfd._build_db(ZEILEN, pfad)
    return wz.LokaleWerkzeuge(pfad, EXPLORER, STATUS, PERSONEN, slug="musterstadt", heute=HEUTE)


def kandidat(nr, vorlage_id="musterstadt:40559", **extra):
    return {**KANDIDAT, "id": f"k-{nr:012x}", "vorlage_id": vorlage_id, **extra}


def bucket(*kandidaten, funde=(), stand=None):
    b = FakeBucket()
    b.setze(ZUSTAND, {"v": 1, "slug": "musterstadt", "stand": None, "abstimmungen": [],
                      "kandidaten": {k["id"]: k for k in kandidaten}})
    for f in funde:
        st.veroeffentliche(b, f, jetzt="2026-09-21T00:00:00+00:00")
    if stand:
        b.setze(s2.STAND_KEY, stand)
    return b


def bestehender(vorlage_id="musterstadt:40559"):
    return {"v": 1, "id": storyalarm_fund.fund_id_testlauf(2), "slug": "musterstadt", "gebiet": "musterstadt",
            "herkunft": "testlauf", "testlauf_nr": 2, "bestand": True, "kategorie": "geld",
            "signale": ["kostensprung"], "staerke": "stark", "titel": "Stadtbibliothek", "befund": "B.",
            "gefunden_am": "2026-09-21", "anker": {"vorlage_ids": [vorlage_id]}, "belege": [],
            "offen": [], "akten": [], "beteiligte": [], "zuordnung": {"bestaetigt_durch": []}}


def lauf(b, werkzeuge, laufzeit, env=AN, stats=None):
    stats = {} if stats is None else stats
    s2.run_stufe2(b, werkzeuge, HEUTE, stats, laufzeit, env=env)
    return stats["stufe2"]


def test_ohne_deckel_ist_stufe2_aus_und_schreibt_nichts(werkzeuge):
    b = bucket(kandidat(1, vorlage_id="musterstadt:40741"))
    puts = len(b.puts)
    lz = FakeLaufzeit(dossier())
    s = lauf(b, werkzeuge, lz, env={})
    assert s["aus"] is True and lz.auftraege == [] and len(b.puts) == puts


def test_zugeordneter_kandidat_wird_kein_zweiter_fund(werkzeuge):
    b = bucket(kandidat(1), funde=[bestehender()])
    lz = FakeLaufzeit(dossier())
    s = lauf(b, werkzeuge, lz)
    assert lz.auftraege == [] and s["zugeordnet"] == 1 and s["recherchiert"] == 0
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "fund" and k["stufe2"]["fund_id"] == bestehender()["id"]
    assert k["stufe2"]["zugeordnet"] is True
    fund = st.lade_fund(b, "musterstadt", bestehender()["id"])
    assert fund["zuordnung"]["bestaetigt_durch"] == ["k-000000000001"]


def test_recherche_veroeffentlicht_den_fund_und_zaehlt_die_kosten(werkzeuge):
    b = bucket(kandidat(1))
    s = lauf(b, werkzeuge, FakeLaufzeit(dossier()))
    assert s["recherchiert"] == 1 and s["funde"] == 1 and s["kosten_usd"] == pytest.approx(0.12)
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "fund"
    index = st.lade_index(b, "musterstadt")["funde"]
    assert [e["id"] for e in index] == [k["stufe2"]["fund_id"]]
    assert index[0]["bestand"] is False and index[0]["herkunft"] == "nachtlauf"
    stand = b.json(s2.STAND_KEY)
    assert stand["recherche_monat"]["2026-10"] == {"kosten_usd": pytest.approx(0.12), "recherchen": 1}
    assert stand["laeufe"][-1]["stufe"] == 2


def test_beispiele_kommen_aus_den_veroeffentlichten_testlauf_funden(werkzeuge):
    muster = {**bestehender("musterstadt:777"), "id": storyalarm_fund.fund_id_testlauf(s2.rc.BEISPIEL_NRS[0]),
              "testlauf_nr": s2.rc.BEISPIEL_NRS[0], "titel": "Musterfund der Testseite"}
    b = bucket(kandidat(1), funde=[muster])
    lz = FakeLaufzeit(dossier())
    lauf(b, werkzeuge, lz)
    assert "Musterfund der Testseite" in lz.auftraege[0]["system"]


def test_deckel_pro_lauf_laesst_den_rest_offen(werkzeuge):
    b = bucket(kandidat(1, vorlage_id="musterstadt:40741", datum="2025-09-05"), kandidat(2, datum="2026-01-01"))
    s = lauf(b, werkzeuge, FakeLaufzeit(dossier()), env={**AN, "STORYALARM_RECHERCHE_MAX_PRO_LAUF": "1"})
    assert s["recherchiert"] == 1 and s["stau"] == 1
    ks = b.json(ZUSTAND)["kandidaten"]
    # Der jüngere Kandidat zuerst.
    assert ks["k-000000000002"]["status"] == "fund" and ks["k-000000000001"]["status"] == "offen"


def test_monatsbudget_stoppt_die_recherche(werkzeuge):
    b = bucket(kandidat(1), stand={"v": 1, "laeufe": [],
                                   "recherche_monat": {"2026-10": {"kosten_usd": 10.0, "recherchen": 40}}})
    lz = FakeLaufzeit(dossier())
    s = lauf(b, werkzeuge, lz)
    assert lz.auftraege == [] and s["budget_erreicht"] is True and s["stau"] == 1
    assert b.json(ZUSTAND)["kandidaten"]["k-000000000001"]["status"] == "offen"


def test_verworfener_kandidat_bekommt_status_und_grund(werkzeuge):
    d = dossier(verwerfen="Formularfeld F, abgelehnte Alternative")
    b = bucket(kandidat(1))
    s = lauf(b, werkzeuge, FakeLaufzeit(d))
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "verworfen" and "Formularfeld" in k["stufe2"]["grund"]
    assert s["verworfen"] == 1 and s["funde"] == 0


def test_budgetabbruch_bleibt_offen_und_wird_beim_zweiten_mal_verworfen(werkzeuge):
    b = bucket(kandidat(1))
    lz = FakeLaufzeit(None, abbruch="budget")
    s = lauf(b, werkzeuge, lz)
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "offen" and k["stufe2"]["versuche"] == 1 and s["budget_abbrueche"] == 1
    lauf(b, werkzeuge, lz)
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "verworfen" and k["stufe2"]["versuche"] == 2


def zitat_verfehlt():
    d = dossier()
    d["belege"][2]["zitat"] = "Der Rat hat die Kostensteigerung scharf kritisiert"
    return d


def test_verfehltes_zitat_bekommt_einen_zweiten_versuch(werkzeuge):
    b = bucket(kandidat(1))
    lz = FakeLaufzeit(zitat_verfehlt())
    s = lauf(b, werkzeuge, lz)
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "offen" and k["stufe2"]["versuche"] == 1
    assert k["stufe2"]["grund"] == "Beleg verfehlt: Nr. 3"
    assert s["verworfen"] == 0 and s["wiederholt"] == 1
    assert st.lade_index(b, "musterstadt")["funde"] == []
    lauf(b, werkzeuge, lz)
    k = b.json(ZUSTAND)["kandidaten"]["k-000000000001"]
    assert k["status"] == "verworfen" and k["stufe2"]["versuche"] == 2


def test_leer_signal_auch_wenn_alle_zitate_verfehlt_werden(werkzeuge):
    b = bucket(*[kandidat(i) for i in range(1, 4)])
    s = lauf(b, werkzeuge, FakeLaufzeit(zitat_verfehlt()))
    assert s["recherchiert"] == 3 and s["wiederholt"] == 3
    assert any("verworfen" in g for g in s2.befunde(s))


def test_nachtlauf_heilt_index_und_verweise_je_slug(werkzeuge):
    b = bucket(funde=[bestehender()])
    # Ein früherer Lauf starb nach dem Detail: Fund liegt da, Index und Verweise fehlen.
    f2 = {**bestehender("musterstadt:40741"), "id": storyalarm_fund.fund_id_testlauf(3), "testlauf_nr": 3,
          "fassung": 1, "erstellt": "2026-09-21T00:00:00+00:00", "aktualisiert": "2026-09-21T00:00:00+00:00"}
    b.setze(st.key_fund("musterstadt", f2["id"]), f2)
    s = lauf(b, werkzeuge, FakeLaufzeit(dossier()))
    assert s["index_geheilt"] == 1 and s["fehler"] == 0
    assert f2["id"] in {e["id"] for e in st.lade_index(b, "musterstadt")["funde"]}
    assert b.json(st.KEY_VERWEISE)["vorlagen"]["musterstadt:40741"] == [f2["id"]]


def test_fehler_beim_heilen_bleibt_in_seiner_kommune(werkzeuge, monkeypatch):
    b = bucket()
    gesehen = []

    def heilen(s3, slug, jetzt=None):
        gesehen.append(slug)
        if slug == "musterstadt":
            raise RuntimeError("kaputt")
        return 2
    monkeypatch.setattr(s2.storyalarm_store, "index_heilen", heilen)
    s = lauf(b, werkzeuge, FakeLaufzeit(dossier()), env={**AN, "STORYALARM_SLUGS": "musterstadt;melle"})
    assert gesehen == ["musterstadt", "melle"]
    assert s["index_geheilt"] == 2 and s["fehler"] == 1
    assert any("Index heilen" in m for m in s["fehlermeldungen"])


def test_leer_signal_wenn_alle_recherchen_verworfen_werden(werkzeuge):
    b = bucket(*[kandidat(i) for i in range(1, 4)])
    s = lauf(b, werkzeuge, FakeLaufzeit(dossier(verwerfen="Routine")))
    assert s["recherchiert"] == 3 and s["funde"] == 0
    assert any("verworfen" in g for g in s2.befunde(s))
    s_ok = lauf(bucket(kandidat(9)), werkzeuge, FakeLaufzeit(dossier()))
    assert s2.befunde(s_ok) == []


def test_status_laeuft_nur_vorwaerts_auch_bei_fremdem_schreiber(werkzeuge):
    b = bucket(kandidat(1))
    original = b.json(ZUSTAND)

    def stufe1_schreibt_dazwischen():
        b.vor_put = None
        neu = copy.deepcopy(original)
        neu["kandidaten"]["k-0000000000ff"] = kandidat(255, vorlage_id="musterstadt:40741")
        b.setze(ZUSTAND, neu)
    b.vor_put = stufe1_schreibt_dazwischen
    lauf(b, werkzeuge, FakeLaufzeit(dossier()), env={**AN, "STORYALARM_RECHERCHE_MAX_PRO_LAUF": "1"})
    ks = b.json(ZUSTAND)["kandidaten"]
    assert "k-0000000000ff" in ks


def test_slugs_aus_env_trennen_wie_stufe1():
    """Am Job steht STORYALARM_SLUGS mit Semikolon (gcloud trennt am Komma)."""
    import storyalarm
    import storyalarm_stufe2 as st2
    for roh in ("musterstadt;melle", "musterstadt,melle", "musterstadt melle"):
        env = {"STORYALARM_SLUGS": roh}
        assert st2._slugs(env) == ["musterstadt", "melle"]
        assert st2._slugs(env) == storyalarm.slugs_aus_env(env)
