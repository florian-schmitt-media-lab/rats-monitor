"""Tests für die Verdrahtung des Zeit-Splits an den Index-Schreibwegen.

Der Split ist eine Ableitung des geschriebenen Standes — sie muss deshalb an
JEDEM Schreibweg hängen, sonst driftet sie: `write_index` (Vollbau) und `_cas`
(Read-Merge-Write, also merge_new/repair/patch_*). Und sie darf einen
Scrape-Lauf nie killen; das Aktualisieren einer Anzeige-Ableitung ist nicht
wichtiger als die Wahrheit, die gerade geschrieben wurde.
"""
import datetime
import json

import fake_gcs
import s3split as S
import s3index
import s3sitzungen


# Relativ zu heute: ein festes Datum fällt irgendwann aus dem Aktuell-Fenster.
FRISCH = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()


def _rec(nr, datum):
    return {"id": f"oparla:{nr}", "slug": "oparla", "stadt": "Musterstadt",
            "source_id": nr, "vorlagennummer": nr, "freigabedatum": datum}


def _keys(b):
    return set(b.objects)


def test_write_index_leitet_ab():
    b = fake_gcs.FakeBucket()
    s3index.write_index(b, [_rec("A", FRISCH)])
    assert S.EXPLORER_AKTUELL_KEY in _keys(b)
    assert S.EXPLORER_ARCHIV_KEY in _keys(b)


def test_merge_new_leitet_ab():
    b = fake_gcs.FakeBucket()
    s3index.merge_new(b, [_rec("A", FRISCH)])
    aktuell = json.loads(b.objects[S.EXPLORER_AKTUELL_KEY].decode())
    assert [r["id"] for r in aktuell["records"]] == ["oparla:A"]


def test_ohne_schreiben_keine_ableitung():
    """`_cas` mit mutator -> None schreibt nichts (der Index behält seine
    Generation, das Frontend seinen Cache). Eine Ableitung wäre dann ein Write
    ohne Anlass — und stünde im Widerspruch zur Regel „kein Treffer, kein
    Schreiben" von patch_beratungen/patch_termin."""
    b = fake_gcs.FakeBucket()
    s3index.patch_beratungen(b, {"gibts-nicht": []})
    assert S.EXPLORER_AKTUELL_KEY not in _keys(b)


def test_eine_kaputte_ableitung_killt_den_merge_nicht(monkeypatch):
    """Regel aus `merge_new`: der Index-Update darf den Lauf nie killen. Für
    seine Ableitung gilt das erst recht."""
    b = fake_gcs.FakeBucket()

    def _explodiert(*a, **k):
        raise RuntimeError("GCS weg")

    monkeypatch.setattr(S, "schreibe_explorer", _explodiert)
    assert s3index.merge_new(b, [_rec("A", FRISCH)]) == 1
    assert json.loads(b.objects[s3index.INDEX_KEY].decode())[0]["id"] == "oparla:A"


def test_sitzungen_merge_new_leitet_ab():
    b = fake_gcs.FakeBucket()
    s3sitzungen.merge_new(b, [{"slug": "oparla", "stadt": "Musterstadt",
                               "source_id": "1", "gremium": "Rat",
                               "sitzungsdatum": "2026-05-05", "dokumente": []}])
    assert S.SITZUNGEN_AKTUELL_KEY in _keys(b)
    assert S.SITZUNGEN_ARCHIV_KEY in _keys(b)
