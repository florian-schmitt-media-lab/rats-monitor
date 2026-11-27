"""Bestand nachziehen, wenn die Kommunen-Regel eines Amtsportals besser wird.

Fall vom 2026-10-06: Efeuberg-Brombeerau schreibt „Gemeindevertretung Efeuberg
(Holstein)", die Registry kennt „Gemeinde Efeuberg". Bis zum Fix in
`doktypen.kommune_aus_suffix` fielen Rat, Fraktionen und deren Vorlagen und
Sitzungen auf das Amt. Der stündliche Lauf liest den Bestand nie neu.
"""
import json

import repair_kommune as RK
import s3index
import s3sitzungen
from fake_gcs import FakeBucket
from test_s3index_audit import _rec
import pytest
import adapter_allrisnet
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Efeuberg-Brombeerau ist ein Fantasie-Testportal; die cfg kommt aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, adapter_allrisnet)

AMT = "Amt Efeuberg-Brombeerau"
CFG = {"stadt": AMT, "kommune_namen": ("Gemeinde Efeuberg", "Gemeinde Hopfenwisch")}


def _vorlage(sid, kommune, *gremien):
    rec = _rec("allrisnetm", sid)
    rec.update(stadt=AMT, kommune=kommune,
               beratungen=[{"gremium": g} for g in gremien])
    return rec


def test_korrektur_zieht_nur_den_rueckfall_aufs_amt_nach():
    recs = [
        _vorlage("1", AMT, "Hauptausschuss des Amtes", "Gemeindevertretung Efeuberg (Musterland)"),
        _vorlage("2", AMT, "Amtsausschuss Amt Efeuberg-Brombeerau"),
        # Ein gesetzter Gemeinde-Wert bleibt, auch wenn die Regel anders urteilt.
        _vorlage("3", "Gemeinde Hopfenwisch", "Gemeindevertretung Efeuberg (Musterland)"),
    ]
    assert RK.korrekturen(recs, CFG, lambda r: [b["gremium"] for b in r["beratungen"]]) == {
        "allrisnetm:1": (AMT, "Gemeinde Efeuberg")}


def test_patch_kommune_im_explorer_nur_bei_unveraendertem_altwert():
    a = s3index.to_index_record(_vorlage("1", AMT))
    b = s3index.to_index_record(_vorlage("2", "Gemeinde Hopfenwisch"))
    bucket = FakeBucket({s3index.INDEX_KEY: json.dumps([a, b])})

    n = s3index.patch_kommune(bucket, {"allrisnetm:1": (AMT, "Gemeinde Efeuberg"),
                                       "allrisnetm:2": (AMT, "Gemeinde Efeuberg")})

    neu = {r["id"]: r["kommune"] for r in bucket.json(s3index.INDEX_KEY)}
    assert n == 1
    assert neu == {"allrisnetm:1": "Gemeinde Efeuberg", "allrisnetm:2": "Gemeinde Hopfenwisch"}


def test_patch_kommune_der_sitzungen():
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [{"slug": "allrisnetm", "stadt": AMT, "kommune": AMT,
                                  "source_id": "77", "gremium": "Gemeindevertretung Efeuberg (Musterland)",
                                  "sitzungsdatum": "2026-09-01", "dokumente": []}])

    assert s3sitzungen.patch_kommune(fake, {"allrisnetm:77": (AMT, "Gemeinde Efeuberg")}) == 1
    assert s3sitzungen.load_index(fake)[0]["kommune"] == "Gemeinde Efeuberg"
    vorher = fake.objects[s3sitzungen.INDEX_KEY]
    assert s3sitzungen.patch_kommune(fake, {"allrisnetm:77": (AMT, "Gemeinde Efeuberg")}) == 0
    assert fake.objects[s3sitzungen.INDEX_KEY] is vorher


def test_run_zieht_sidecar_und_beide_indexe_nach():
    v = _vorlage("1", AMT, "Gemeindevertretung Efeuberg (Musterland)")
    bucket = FakeBucket({"allrisnetm/meta/1.json": json.dumps(v),
                         s3index.INDEX_KEY: json.dumps([s3index.to_index_record(v)])})
    s3sitzungen.merge_new(bucket, [{"slug": "allrisnetm", "stadt": AMT, "kommune": AMT,
                                    "source_id": "77", "gremium": "Gemeindevertretung Hopfenwisch b.M.",
                                    "sitzungsdatum": "2026-09-01", "dokumente": []}])
    stats = RK.run("allrisnetm", s3=bucket)

    assert stats == {"vorlagen": 1, "sitzungen": 1, "sidecars": 1, "explorer": 1,
                     "sitzungen_index": 1}
    assert bucket.json("allrisnetm/meta/1.json")["kommune"] == "Gemeinde Efeuberg"
    assert bucket.json(s3index.INDEX_KEY)[0]["kommune"] == "Gemeinde Efeuberg"
    assert s3sitzungen.load_index(bucket)[0]["kommune"] == "Gemeinde Hopfenwisch"
