"""Die drei aggregierten Indexe verlieren keine parallele Änderung mehr.

`data/explorer.json`, `data/sitzungen.json` und `data/gremien.json` wurden von
jedem Schreiber unbedingt überschrieben (Read-Modify-Write ohne Precondition).
Zwei Schreiber gibt es dort regelmäßig: der stündliche Cloud-Run-Job und ein
lokaler Lauf (Backfill, Einmal-Reparatur, zweite Claude-Session). Wer als
Zweiter schrieb, machte die Änderung des Ersten still rückgängig — ohne
Fehler, ohne Log. Am 2026-08-24 hat das einen Reparaturlauf getroffen.

Jeder Test hier baut denselben Unfall nach: der fremde Schreiber landet GENAU
in der Lücke zwischen unserem Lesen und unserem Schreiben (`vor_put`).
"""
import json

from fake_gcs import FakeBucket

import s3gremien
import s3index
import s3sitzungen


def _stoerenfried(bucket, key, obj):
    """Schreibt EINMAL fremd, genau bevor unser Upload rausgeht."""
    einmal = [True]

    def stoere():
        if einmal:
            einmal.pop()
            bucket.setze(key, obj)

    bucket.vor_put = stoere


def test_sitzungen_merge_new_verliert_die_fremde_sitzung_nicht():
    fremd = {"id": "melle:99", "slug": "melle", "sitzungsdatum": "2026-08-20"}
    bucket = FakeBucket({s3sitzungen.INDEX_KEY: json.dumps([])})
    _stoerenfried(bucket, s3sitzungen.INDEX_KEY, [fremd])

    s3sitzungen.merge_new(bucket, [{"slug": "melle", "source_id": "1",
                                    "sitzungsdatum": "2026-08-24"}])

    ids = {e["id"] for e in bucket.json(s3sitzungen.INDEX_KEY)}
    assert "melle:99" in ids, "die parallel geschriebene Sitzung darf nicht verschwinden"
    assert len(ids) == 2


def test_explorer_merge_new_verliert_die_fremde_vorlage_nicht():
    """Auch `explorer.json` war ungeschützt — der nächtliche Rebuild, die
    Einmal-Reparaturen und der stündliche Lauf schreiben alle darauf."""
    fremd = {"id": "melle:99", "slug": "melle", "betreff": "Parallel erfasst"}
    bucket = FakeBucket({s3index.INDEX_KEY: json.dumps([])})
    _stoerenfried(bucket, s3index.INDEX_KEY, [fremd])

    s3index.merge_new(bucket, [{"slug": "melle", "source_id": "1",
                                "betreff": "Unsere Vorlage"}])

    ids = {e["id"] for e in bucket.json(s3index.INDEX_KEY)}
    assert ids == {"melle:99", "melle:1"}


def test_gremien_merge_slugs_verliert_den_fremden_slug_nicht():
    bucket = FakeBucket({s3gremien.GREMIEN_KEY: json.dumps({})})
    _stoerenfried(bucket, s3gremien.GREMIEN_KEY, {"melle": [{"name": "Rat"}]})

    s3gremien.merge_slugs(bucket, {"oparla": [{"name": "Rat der Stadt"}]})

    assert set(bucket.json(s3gremien.GREMIEN_KEY)) == {"melle", "oparla"}
