"""Bestand nachziehen, wenn eine Registry-Karte die Vorlagenart umdeutet.

Fall vom 2026-10-06: Efeuberg-Brombeeraus Sammelart „Vorlage" gilt seitdem als
Beschlussvorlage (`adapter_allrisnet.vorlagenart`). Der stündliche Lauf liest
den Bestand nie neu; ohne Reparatur blieben 452 Vorlagen auf „Vorlage".
"""
import json

import pytest

import adapter_allrisnet
import repair_vorlagenart as RV
import s3index
from fake_gcs import FakeBucket
from test_s3index_audit import _rec
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Efeuberg-Brombeerau ist ein Fantasie-Testportal; die cfg kommt aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, adapter_allrisnet)


def _vorlage(sid, art, betreff="Anlage von Termingeldern"):
    rec = _rec("allrisnetm", sid, betreff=betreff)
    rec.update(stadt="Amt Efeuberg-Brombeerau", vorlagenart=art, _art_raw=art)
    return rec


def test_korrekturen_folgen_der_karte():
    recs = [_vorlage("1", "Vorlage"), _vorlage("2", "Mitteilungsvorlage"),
            _vorlage("3", "Vorlage", betreff="Änderungsantrag der SPD"),
            _vorlage("4", "Änderungsantrag", betreff="Änderungsantrag der SPD")]
    assert RV.korrekturen(recs, "allrisnetm") == {
        "allrisnetm:1": ("Vorlage", "Beschlussvorlage"),
        "allrisnetm:3": ("Vorlage", "Änderungsantrag")}


def test_run_zieht_sidecar_und_index_nach():
    v = _vorlage("1", "Vorlage")
    bucket = FakeBucket({"allrisnetm/meta/1.json": json.dumps(v),
                         s3index.INDEX_KEY: json.dumps([s3index.to_index_record(v)])})

    assert RV.run("allrisnetm", s3=bucket) == {"vorlagen": 1, "sidecars": 1, "explorer": 1}
    assert bucket.json("allrisnetm/meta/1.json")["vorlagenart"] == "Beschlussvorlage"
    assert bucket.json(s3index.INDEX_KEY)[0]["vorlagenart"] == "Beschlussvorlage"
    assert RV.run("allrisnetm", s3=bucket) == {"vorlagen": 0, "sidecars": 0, "explorer": 0}


def test_korrekturen_gelten_fuer_jede_familie():
    rec = _rec("papenburg", "VL-1")
    rec.update(stadt="Stadt Papenburg", vorlagenart="Sitzungsvorlage", _art_raw="Sitzungsvorlage")
    assert RV.korrekturen([rec], "papenburg") == {
        "papenburg:VL-1": ("Sitzungsvorlage", "Beschlussvorlage")}
