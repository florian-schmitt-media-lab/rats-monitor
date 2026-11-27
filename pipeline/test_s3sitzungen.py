"""Tests für den Sitzungs-Index (s3sitzungen.py) — Schwester zu s3index.py.

to_index_record normalisiert einen Sitzungs-Record (mit gefetchten Dokumenten)
auf ein schlankes Schema mit öffentlichen GCS-URLs; merge_new merged idempotent
per id in data/sitzungen.json (read-merge-write, fehlertolerant). Fake-Bucket
statt echtem GCS.
"""
import json

import s3util
import s3sitzungen
from fake_gcs import FakeBucket

BASE = s3util.PUBLIC_BASE




def _sitzung(**over):
    base = dict(
        slug="melle", stadt="Melle", kommune="Melle", source_id="4711",
        gremium="Rat der Stadt Melle", sitzungsdatum="2026-03-12",
        oeffentlich=1, detail_url=f"{BASE}/melle/si/4711",
        dokumente=[
            {"doktyp": "protokoll", "label": "Niederschrift", "status": "genehmigt",
             "freigabedatum": "2026-04-01", "quelle_doc_id": "D1",
             "s3_key": "melle/sitzungen/4711/protokoll_D1.pdf", "pdf_url": "http://ris/1"},
        ],
    )
    base.update(over)
    return base


# --- to_index_record -------------------------------------------------------

def test_to_index_record_baut_schlankes_schema_mit_public_urls():
    ir = s3sitzungen.to_index_record(_sitzung())
    assert ir["id"] == "melle:4711"
    assert ir["slug"] == "melle" and ir["stadt"] == "Melle"
    assert ir["gremium"] == "Rat der Stadt Melle"
    assert ir["sitzungsdatum"] == "2026-03-12"
    d = ir["dokumente"][0]
    assert d["doktyp"] == "protokoll" and d["label"] == "Niederschrift"
    # s3_key wird zur öffentlichen GCS-URL aufgelöst.
    assert d["url"] == f"{BASE}/melle/sitzungen/4711/protokoll_D1.pdf"


def test_to_index_record_dokument_url_faellt_auf_pdf_url_zurueck():
    # Ohne s3_key (z.B. skipped ohne Re-Download) -> RIS-pdf_url als Fallback.
    s = _sitzung(dokumente=[{"doktyp": "tagesordnung", "quelle_doc_id": "D2",
                             "pdf_url": "http://ris/2"}])
    ir = s3sitzungen.to_index_record(s)
    assert ir["dokumente"][0]["url"] == "http://ris/2"


def test_to_index_record_traegt_die_vorlage_am_top_nur_wo_es_sie_gibt():
    # more! rubin hängt den Auszug an den Punkt und damit an die Vorlage;
    # ohne die Angabe im Index findet `protokollauszug` ihn nicht (Dornum).
    # Wo der Adapter nichts weiß, bleibt das Feld weg (jedes Byte geht raus).
    s = _sitzung(dokumente=[
        {"doktyp": "protokollauszug", "quelle_doc_id": "A1", "pdf_url": "http://ris/a",
         "vorlage_source_id": "81706100225"},
        {"doktyp": "protokoll", "quelle_doc_id": "P1", "pdf_url": "http://ris/p"}])
    a, p = s3sitzungen.to_index_record(s)["dokumente"]
    assert a["vorlage_source_id"] == "81706100225"
    assert "vorlage_source_id" not in p


def test_to_index_record_dokument_ohne_jede_url_wird_uebersprungen():
    s = _sitzung(dokumente=[{"doktyp": "protokoll", "quelle_doc_id": "D9"}])
    assert s3sitzungen.to_index_record(s)["dokumente"] == []


# --- merge_new -------------------------------------------------------------

def test_merge_new_schreibt_und_liest_zurueck():
    s3 = FakeBucket()
    assert s3sitzungen.merge_new(s3, [_sitzung()]) == 1
    idx = s3sitzungen.load_index(s3)
    assert len(idx) == 1 and idx[0]["id"] == "melle:4711"


def test_merge_new_ist_idempotent_und_aktualisiert_dokumente():
    s3 = FakeBucket()
    s3sitzungen.merge_new(s3, [_sitzung()])
    # Dieselbe Sitzung, jetzt mit zusätzlicher Beschlussübersicht (später erschienen).
    docs = _sitzung()["dokumente"] + [
        {"doktyp": "beschlussuebersicht", "label": "Beschlussübersicht",
         "quelle_doc_id": "D3", "s3_key": "melle/sitzungen/4711/beschlussuebersicht_D3.pdf"}]
    assert s3sitzungen.merge_new(s3, [_sitzung(dokumente=docs)]) == 1  # weiterhin 1 Sitzung
    idx = s3sitzungen.load_index(s3)
    assert len(idx) == 1
    assert len(idx[0]["dokumente"]) == 2  # auf den neuen Stand aktualisiert


def test_merge_new_sortiert_neueste_sitzung_zuerst():
    s3 = FakeBucket()
    s3sitzungen.merge_new(s3, [
        _sitzung(source_id="1", sitzungsdatum="2026-01-05"),
        _sitzung(source_id="2", sitzungsdatum="2026-06-20"),
    ])
    idx = s3sitzungen.load_index(s3)
    assert [r["source_id"] for r in idx] == ["2", "1"]


def test_merge_new_ist_fehlertolerant():
    class _Boom:
        def get_blob(self, key):
            raise RuntimeError("GCS weg")
    # Index-Update darf den Scraping-Lauf nie killen -> None statt Exception.
    assert s3sitzungen.merge_new(_Boom(), [_sitzung()]) is None
