"""Ablage der Funde im privaten Bucket (docs/storyalarm.md, Abschnitt „Objekte“)."""
import json

import pytest

import storyalarm_store as st
from fake_gcs import FakeBucket

JETZT = "2026-10-12T09:00:00+00:00"


def fund(nr=1, **extra):
    f = {"v": 1, "id": f"f-{nr:012x}", "slug": "musterstadt", "gebiet": "musterstadt",
         "herkunft": "testlauf", "testlauf_nr": nr, "bestand": True, "kategorie": "geld",
         "signale": ["kostensprung"], "staerke": "stark", "titel": f"Fund {nr}",
         "befund": "Befund.", "gefunden_am": "2026-09-21",
         "anker": {"vorlage_ids": [f"musterstadt:{1000 + nr}"]}, "belege": [], "offen": [],
         "akten": [], "beteiligte": []}
    f.update(extra)
    return f


def test_keys_liegen_unter_storyalarm_prefix():
    # Die bedingte IAM-Bindung `storyalarm-prefix` gilt nur dort; anderswo wäre
    # jeder Schreibversuch ein stiller 403.
    assert st.PREFIX == "storyalarm/"
    assert st.key_fund("musterstadt", "f-000000000001") == "storyalarm/funde/musterstadt/f-000000000001.json"
    assert st.key_archiv("f-000000000001", 2) == "storyalarm/archiv/f-000000000001/2.json"
    assert st.key_index("musterstadt") == "storyalarm/index/musterstadt.json"
    assert st.KEY_VERWEISE == "storyalarm/verweise.json"


def test_veroeffentlichen_schreibt_detail_index_und_verweise():
    b = FakeBucket()
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    detail = b.json("storyalarm/funde/musterstadt/f-000000000001.json")
    assert detail["fassung"] == 1 and detail["erstellt"] == JETZT and detail["aktualisiert"] == JETZT
    index = st.lade_index(b, "musterstadt")
    assert [e["id"] for e in index["funde"]] == ["f-000000000001"]
    assert index["slug"] == "musterstadt" and index["v"] == 1
    verweise = b.json("storyalarm/verweise.json")
    assert verweise["vorlagen"] == {"musterstadt:1001": ["f-000000000001"]}
    assert st.lade_fund(b, "musterstadt", "f-000000000001")["titel"] == "Fund 1"
    # Reihenfolge: Detail vor Index vor Verweisen
    assert [k for k, _ in b.puts] == [st.key_fund("musterstadt", "f-000000000001"),
                                      st.key_index("musterstadt"), st.KEY_VERWEISE]


def test_zweimal_veroeffentlichen_aendert_nichts():
    b = FakeBucket()
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    vorher = list(b.puts)
    ergebnis = st.veroeffentliche(b, fund(1), jetzt="2026-10-13T09:00:00+00:00")
    assert b.puts == vorher
    assert ergebnis == {"detail": "unveraendert", "index": False, "verweise": False}


def test_neue_fassung_archiviert_die_alte():
    b = FakeBucket()
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    st.veroeffentliche(b, fund(1, befund="Neuer Befund."), jetzt="2026-10-13T09:00:00+00:00")
    alt = b.json("storyalarm/archiv/f-000000000001/1.json")
    neu = b.json("storyalarm/funde/musterstadt/f-000000000001.json")
    assert alt["befund"] == "Befund." and alt["fassung"] == 1
    assert neu["befund"] == "Neuer Befund." and neu["fassung"] == 2
    assert neu["erstellt"] == JETZT and neu["aktualisiert"] == "2026-10-13T09:00:00+00:00"
    assert len(st.lade_index(b, "musterstadt")["funde"]) == 1


def test_index_verliert_nie_eintraege():
    b = FakeBucket()
    # Ein Eintrag, dessen Detail (noch) fehlt, und ein fremder Schreiber in der Lücke.
    b.setze(st.key_index("musterstadt"),
            {"v": 1, "slug": "musterstadt", "stand": None,
             "funde": [{"id": "f-00000000000a", "titel": "alt"}]})
    zaehler = {"n": 0}

    def fremd():
        if zaehler["n"] == 1:  # beim ersten Index-Write: jemand trägt Fund 2 ein
            idx = b.json(st.key_index("musterstadt"))
            idx["funde"].append({"id": "f-00000000000b", "titel": "parallel"})
            b.vor_put = None
            b.setze(st.key_index("musterstadt"), idx)
            b.vor_put = fremd
        zaehler["n"] += 1

    b.vor_put = fremd
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    b.vor_put = None
    ids = [e["id"] for e in st.lade_index(b, "musterstadt")["funde"]]
    assert set(ids) == {"f-00000000000a", "f-00000000000b", "f-000000000001"}


def test_index_heilen_traegt_fund_ohne_eintrag_nach():
    b = FakeBucket()
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    # Lauf starb nach dem Detail: Fund 2 liegt da, steht aber nicht im Index.
    f2 = {**fund(2), "fassung": 1, "erstellt": JETZT, "aktualisiert": JETZT}
    b.setze(st.key_fund("musterstadt", f2["id"]), f2)
    assert st.index_heilen(b, "musterstadt", jetzt=JETZT) == 1
    assert {e["id"] for e in st.lade_index(b, "musterstadt")["funde"]} == {
        "f-000000000001", "f-000000000002"}
    assert "musterstadt:1002" in b.json(st.KEY_VERWEISE)["vorlagen"]
    assert st.index_heilen(b, "musterstadt", jetzt=JETZT) == 0


def test_retry_nach_fehler_hinter_dem_index_zieht_die_verweise_nach(monkeypatch):
    b = FakeBucket()
    echt = st.verweise_erneuern
    monkeypatch.setattr(st, "verweise_erneuern",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stirbt nach dem Index")))
    with pytest.raises(RuntimeError):
        st.veroeffentliche(b, fund(1), jetzt=JETZT)
    assert [e["id"] for e in st.lade_index(b, "musterstadt")["funde"]] == ["f-000000000001"]
    assert b.json(st.KEY_VERWEISE) is None
    monkeypatch.setattr(st, "verweise_erneuern", echt)
    ergebnis = st.veroeffentliche(b, fund(1), jetzt=JETZT)
    assert ergebnis == {"detail": "unveraendert", "index": False, "verweise": True}
    assert b.json(st.KEY_VERWEISE)["vorlagen"] == {"musterstadt:1001": ["f-000000000001"]}


def test_index_heilen_zieht_veraltete_verweise_nach():
    b = FakeBucket()
    st.veroeffentliche(b, fund(1), jetzt=JETZT)
    b.setze(st.KEY_VERWEISE, {"v": 1, "stand": None, "vorlagen": {}, "personen": {}, "gremien": {},
                              "sitzungen": {}})
    assert st.index_heilen(b, "musterstadt", jetzt=JETZT) == 0
    assert b.json(st.KEY_VERWEISE)["vorlagen"] == {"musterstadt:1001": ["f-000000000001"]}


def test_ungueltige_id_oder_slug_schreibt_nichts():
    b = FakeBucket()
    with pytest.raises(ValueError):
        st.veroeffentliche(b, fund(1, id="../evil"), jetzt=JETZT)
    with pytest.raises(ValueError):
        st.veroeffentliche(b, fund(1, slug="Osna/brueck"), jetzt=JETZT)
    assert b.puts == []
    assert st.lade_fund(b, "musterstadt", "../evil") is None


def test_bucket_kommt_aus_feedback_gcs_bucket(monkeypatch):
    gesehen = {}
    monkeypatch.setitem(st.s3util._ENV, "FEEDBACK_GCS_BUCKET", "privat-bucket")
    monkeypatch.setattr(st.s3util, "get_bucket", lambda name: gesehen.setdefault("name", name))
    st.bucket_aus_env()
    assert gesehen["name"] == "privat-bucket"
    monkeypatch.setitem(st.s3util._ENV, "FEEDBACK_GCS_BUCKET", "")
    with pytest.raises(RuntimeError):
        st.bucket_aus_env()
