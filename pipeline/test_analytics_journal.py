"""Tests für `analytics_journal` — den Python-Schreiber des Roh-Event-Journals."""
from datetime import datetime, timezone

import pytest
from google.api_core import exceptions as gexc  # noqa: F401  (Konvention der Nachbartests)

import analytics_journal as aj


def test_prefix_ist_festgenagelt():
    """Die IAM-Bindung des App-SA hängt an genau diesem Prefix.

    Wer ihn verschiebt, verliert das Schreibrecht der Python-Seite — und zwar
    still, weil alle Journal-Schreiber fail-open sind (Muster
    `test_abo_store.py`)."""
    assert aj.PREFIX == "analytics/journal/"


def test_schluessel_traegt_tag_zeit_und_batch():
    """Zeit VOR Batch-Id, damit das Prefix-Listing chronologisch sortiert."""
    empfangen = datetime(2026, 8, 24, 9, 15, 30, tzinfo=timezone.utc)
    assert aj.schluessel("8f41abcd", empfangen) == \
        "analytics/journal/2026-08-24/111530-8f41abcd.json"


class FakeBlob:
    def __init__(self, bucket, name):
        self.bucket, self.name = bucket, name
        self.content_type = None
        self.cache_control = None

    def upload_from_string(self, data, content_type=None, **kw):
        if self.bucket.wirft:
            raise RuntimeError("GCS ist gerade schlecht gelaunt")
        self.bucket.objekte[self.name] = data


class FakeBucket:
    def __init__(self, wirft=False):
        self.objekte, self.wirft = {}, wirft

    def blob(self, name):
        return FakeBlob(self, name)


def test_objekt_hat_die_form_aus_der_spec():
    empfangen = datetime(2026, 8, 24, 9, 15, 30, tzinfo=timezone.utc)
    o = aj.objekt("web", "3f9ab2c1d4e5f607",
                  [{"art": "seite", "pfad": "/explorer"}],
                  batch="8f41abcd", empfangen=empfangen)
    assert o == {
        "v": 1, "batch": "8f41abcd", "empfangen": "2026-08-24T09:15:30Z",
        "quelle": "web", "nutzer": "3f9ab2c1d4e5f607",
        "events": [{"art": "seite", "pfad": "/explorer"}],
    }


def test_ohne_pseudonym_steht_null_im_objekt():
    """Eine unsignierte Such-Kennung zählt anonym weiter, nicht gar nicht."""
    o = aj.objekt("search", None, [], batch="x")
    assert o["nutzer"] is None


def test_schreibe_legt_genau_ein_objekt_ab():
    bucket = FakeBucket()
    ok = aj.sicher_schreibe("web", "abc", [{"art": "seite"}],
                            journal=aj.GcsJournal(bucket=bucket),
                            batch="deadbeef",
                            empfangen=datetime(2026, 8, 24, 9, 15, 30, tzinfo=timezone.utc))
    assert ok
    assert list(bucket.objekte) == ["analytics/journal/2026-08-24/111530-deadbeef.json"]


def test_gleicher_batch_ueberschreibt_sich_selbst():
    """Idempotenz: das doppelt gelieferte Beacon darf nicht doppelt zählen."""
    bucket = FakeBucket()
    j = aj.GcsJournal(bucket=bucket)
    zeit = datetime(2026, 8, 24, 9, 15, 30, tzinfo=timezone.utc)
    for _ in range(2):
        aj.sicher_schreibe("web", "abc", [], journal=j, batch="deadbeef", empfangen=zeit)
    assert len(bucket.objekte) == 1


def test_schreibfehler_wirft_nicht(capsys):
    """Ein GCS-Schluckauf darf weder die Suche noch den Mailversand kippen."""
    ok = aj.sicher_schreibe("search", "abc", [],
                            journal=aj.GcsJournal(bucket=FakeBucket(wirft=True)))
    assert ok is False
    assert "nicht geschrieben" in capsys.readouterr().out
