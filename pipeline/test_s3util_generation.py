"""`get_json_with_generation` gegen den Schreiber, der dazwischenfunkt.

Der Helfer holt erst das Blob (und damit seine Generation) und lädt dann den
Inhalt — und `download_as_bytes` heftet die zuvor gelesene Generation an die
URL. Ersetzt in genau dieser Lücke jemand das Objekt, ist die alte Generation
weg und GCS antwortet **404**, obwohl der Key existiert.

Das ist kein theoretischer Fall: am 2026-08-21 um 08:09 hat der stündliche Job
`data/summaries.json` neu geschrieben, während der Backfill las — der Backfill
starb mitten im Lauf mit einem Traceback. Betroffen ist jeder Read-Merge-Write
auf einem Artefakt mit zwei Schreibern (summaries, abo, entities).

Ein Retry ist hier sicher: die 404 heisst „diese Fassung ist überholt", die
Antwort darauf ist, die neue zu lesen. Genau das tut der Helfer jetzt.
"""

import json

import pytest
from google.api_core import exceptions as gexc

import s3util


class FakeBlob:
    def __init__(self, inhalt, generation, *, wirft=0):
        self._inhalt = inhalt
        self.generation = generation
        self._wirft = wirft
        self.downloads = 0

    def download_as_bytes(self):
        self.downloads += 1
        if self._wirft > 0:
            self._wirft -= 1
            raise gexc.NotFound("generation weg")
        return json.dumps(self._inhalt).encode()


class FakeBucket:
    """Liefert der Reihe nach die vorgegebenen Blobs; das letzte bleibt stehen."""

    def __init__(self, blobs):
        self._blobs = list(blobs)
        self.aufrufe = 0

    def get_blob(self, key):
        self.aufrufe += 1
        i = min(self.aufrufe - 1, len(self._blobs) - 1)
        return self._blobs[i]


def test_liest_normal():
    bucket = FakeBucket([FakeBlob({"a": 1}, 42)])
    obj, gen = s3util.get_json_with_generation(bucket, "data/x.json")
    assert (obj, gen) == ({"a": 1}, 42)
    assert bucket.aufrufe == 1


def test_fehlendes_objekt_gibt_default_und_generation_null():
    bucket = FakeBucket([None])
    assert s3util.get_json_with_generation(bucket, "x", default={}) == ({}, 0)


def test_ueberholte_generation_wird_neu_gelesen():
    """Der Kern: 404 auf die gepinnte Generation → neue Fassung holen."""
    veraltet = FakeBlob({"alt": True}, 1, wirft=1)
    frisch = FakeBlob({"neu": True}, 2)
    bucket = FakeBucket([veraltet, frisch])

    obj, gen = s3util.get_json_with_generation(bucket, "data/summaries.json")

    assert (obj, gen) == ({"neu": True}, 2), "muss die NEUE Fassung liefern"
    assert bucket.aufrufe == 2, "muss das Blob neu holen, nicht nur neu laden"


def test_zwischendurch_geloescht_gibt_default():
    """Verschwindet der Key ganz, ist das kein Fehler, sondern ein leerer Stand."""
    bucket = FakeBucket([FakeBlob({"alt": True}, 1, wirft=1), None])
    assert s3util.get_json_with_generation(bucket, "x", default={}) == ({}, 0)


def test_dauerhafte_404_wird_durchgereicht():
    """Endlos neu lesen wäre schlimmer als der Abbruch: nach den Versuchen werfen."""
    dauerkrank = FakeBlob({"a": 1}, 1, wirft=99)
    bucket = FakeBucket([dauerkrank])
    with pytest.raises(gexc.NotFound):
        s3util.get_json_with_generation(bucket, "x")
    assert dauerkrank.downloads == s3util.GENERATION_VERSUCHE


def test_get_json_ueberlebt_die_ueberholte_generation_ebenfalls():
    """`get_json` hat dieselbe Lücke wie `get_json_with_generation` — und war
    ungeschützt. Am 2026-08-24 sind bei der Abnahme des Lost-Update-Schutzes
    zwei von drei parallelen Prozessen genau daran gestorben: `load_index()`
    liest über `get_json`, und ein fremder Schreiber zwischen `get_blob` und
    `download_as_bytes` macht daraus eine 404 auf einen existierenden Key."""
    veraltet = FakeBlob({"alt": True}, 1, wirft=1)
    frisch = FakeBlob({"neu": True}, 2)
    bucket = FakeBucket([veraltet, frisch])

    assert s3util.get_json(bucket, "data/explorer.json") == {"neu": True}
