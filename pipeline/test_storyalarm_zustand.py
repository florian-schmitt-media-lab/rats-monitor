"""Journal der Stufe 1: rein, idempotent, additiv; CAS gegen einen echten Fake."""
import json

import pytest

import storyalarm_zustand as sz
from fake_gcs import FakeBucket

RUN = "2026-10-12T03:20:00+00:00"


def _k(kid, signal="abweichler", vorlage="musterstadt:1", status="offen", **kw):
    k = {"id": kid, "signal": signal, "slug": "musterstadt", "docid": "d", "vorlage_id": vorlage,
         "sitzung_id": None, "datum": "2026-06-30", "fundstelle": "…", "ausloeser": "…",
         "erkannt_am": "2026-10-12", "status": status, "details": {}}
    k.update(kw)
    return k


def _a(vid, h="h1"):
    return {"vorlage_id": vid, "sitzungsdatum": "2026-06-30", "gremium": "Rat", "form": "akteure",
            "beleg_hash": h, "segmente": [], "signale": []}


def test_leeres_journal_hat_das_schema():
    j = sz.leer("musterstadt")
    assert j == {"v": 1, "slug": "musterstadt", "stand": None, "kandidaten": {}, "abstimmungen": []}


def test_merge_legt_kandidaten_und_abstimmungen_an():
    j = sz.merge(sz.leer("musterstadt"), [_k("k-1")], RUN, abstimmungen=[_a("musterstadt:1")])
    assert list(j["kandidaten"]) == ["k-1"]
    assert j["abstimmungen"][0]["vorlage_id"] == "musterstadt:1"
    assert j["stand"] == RUN


def test_derselbe_lauf_zweimal_gemergt_aendert_nichts():
    einmal = sz.merge(sz.leer("musterstadt"), [_k("k-1")], RUN, abstimmungen=[_a("musterstadt:1")])
    zweimal = sz.merge(json.loads(json.dumps(einmal)), [_k("k-1")], RUN, abstimmungen=[_a("musterstadt:1")])
    assert zweimal == einmal


def test_merge_loescht_nie():
    alt = sz.merge(sz.leer("musterstadt"), [_k("k-1")], RUN)
    neu = sz.merge(alt, [], "2026-10-13T03:20:00+00:00")
    assert "k-1" in neu["kandidaten"]


def test_status_laeuft_nur_vorwaerts():
    alt = sz.merge(sz.leer("musterstadt"), [_k("k-1", status="fund")], RUN)
    neu = sz.merge(alt, [_k("k-1", status="offen")], RUN)
    assert neu["kandidaten"]["k-1"]["status"] == "fund"


def test_erkannt_am_bleibt_das_erste_datum():
    alt = sz.merge(sz.leer("musterstadt"), [_k("k-1")], RUN)
    neu = sz.merge(alt, [_k("k-1", erkannt_am="2026-12-01")], RUN)
    assert neu["kandidaten"]["k-1"]["erkannt_am"] == "2026-10-12"


def test_zweiter_kandidat_derselben_vorlage_und_signal_wird_nicht_angelegt():
    # Dedup auf vorlage_id je Signal auch über Läufe: das Protokoll kommt Wochen
    # nach der Vorlage und darf denselben Vorgang nicht ein zweites Mal melden.
    alt = sz.merge(sz.leer("musterstadt"), [_k("k-1")], RUN)
    neu = sz.merge(alt, [_k("k-2")], RUN)
    assert list(neu["kandidaten"]) == ["k-1"]
    anders = sz.merge(alt, [_k("k-3", signal="koalitionsbruch")], RUN)
    assert set(anders["kandidaten"]) == {"k-1", "k-3"}


def test_geaenderter_beleg_wird_neue_abstimmung_alter_bleibt():
    alt = sz.merge(sz.leer("musterstadt"), [], RUN, abstimmungen=[_a("musterstadt:1", "h1")])
    neu = sz.merge(alt, [], RUN, abstimmungen=[_a("musterstadt:1", "h2")])
    assert [a["beleg_hash"] for a in neu["abstimmungen"]] == ["h1", "h2"]


def test_gescannt_merge_ist_additiv():
    g = sz.merge_gescannt(sz.gescannt_leer(), docids={"a": 10}, belege={"v1": "h1"})
    g = sz.merge_gescannt(g, docids={"b": 5}, belege={"v1": "h2"})
    assert g["docids"] == {"a": 10, "b": 5}
    assert g["belege"] == {"v1": "h2"}


# --- GCS -------------------------------------------------------------------

def test_merge_nach_gcs_schreibt_unter_dem_vereinbarten_key():
    b = FakeBucket()
    sz.merge_nach_gcs(b, "musterstadt", [_k("k-1")], RUN)
    assert "k-1" in b.json("storyalarm/zustand/musterstadt.json")["kandidaten"]


def test_merge_nach_gcs_verliert_keinen_fremden_schreiber():
    b = FakeBucket()
    sz.merge_nach_gcs(b, "musterstadt", [_k("k-1")], RUN)
    fremd = sz.merge(b.json("storyalarm/zustand/musterstadt.json"), [_k("k-9", vorlage="musterstadt:9")], RUN)
    gefeuert = []

    def stoeren():
        if not gefeuert:
            gefeuert.append(1)
            b.setze("storyalarm/zustand/musterstadt.json", fremd)
    b.vor_put = stoeren
    sz.merge_nach_gcs(b, "musterstadt", [_k("k-2", vorlage="musterstadt:2")], RUN, schlaf=lambda s: None)
    assert set(b.json("storyalarm/zustand/musterstadt.json")["kandidaten"]) == {"k-1", "k-2", "k-9"}


def test_ohne_aenderung_wird_nicht_geschrieben():
    b = FakeBucket()
    sz.merge_nach_gcs(b, "musterstadt", [_k("k-1")], RUN)
    vorher = len(b.puts)
    sz.merge_nach_gcs(b, "musterstadt", [_k("k-1")], RUN)
    assert len(b.puts) == vorher


def test_gescannt_nach_gcs():
    b = FakeBucket()
    sz.gescannt_nach_gcs(b, "musterstadt", docids={"a": 1}, belege={})
    sz.gescannt_nach_gcs(b, "musterstadt", docids={"b": 2}, belege={"v": "h"})
    g = sz.lade_gescannt(b, "musterstadt")
    assert g["docids"] == {"a": 1, "b": 2} and g["belege"] == {"v": "h"}


def test_lade_ohne_objekt_ist_leer():
    assert sz.lade(FakeBucket(), "musterstadt") == sz.leer("musterstadt")


@pytest.mark.parametrize("key", ["storyalarm/zustand/musterstadt.json", "storyalarm/gescannt/musterstadt.json"])
def test_keys_liegen_unter_dem_iam_prefix(key):
    # Die bedingte Bindung `storyalarm-prefix` (setup_storyalarm_iam.sh) erlaubt dem
    # App-SA nur unter storyalarm/; ein anderer Prefix wäre ein stiller 403.
    assert key in (sz.zustand_key("musterstadt"), sz.gescannt_key("musterstadt"))


def test_merge_aktualisiert_details_additiv():
    alt = sz.merge(sz.leer("musterstadt"), [_k("k-1", signal="wiederholt_abgesetzt",
                                                details={"anzahl": 2, "vorlage_ids": ["musterstadt:1"]})], RUN)
    neu = sz.merge(alt, [_k("k-1", signal="wiederholt_abgesetzt", datum="2026-08-01", fundstelle="drei",
                            details={"anzahl": 3, "vorlage_ids": ["musterstadt:2"]})], "2026-10-13T03:00:00+00:00")
    k = neu["kandidaten"]["k-1"]
    assert k["details"]["anzahl"] == 3
    assert k["details"]["vorlage_ids"] == ["musterstadt:1", "musterstadt:2"]
    assert k["datum"] == "2026-08-01" and k["fundstelle"] == "drei"
    assert neu["stand"] == "2026-10-13T03:00:00+00:00"
    nochmal = sz.merge(json.loads(json.dumps(neu)), [_k("k-1", signal="wiederholt_abgesetzt", datum="2026-08-01",
                                                        fundstelle="drei", details={"anzahl": 3, "vorlage_ids": ["musterstadt:2"]})],
                       "2026-10-14T03:00:00+00:00")
    assert nochmal == neu
