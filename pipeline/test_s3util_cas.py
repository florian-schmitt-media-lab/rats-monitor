"""`cas_update` — Read-Merge-Write, das eine parallele Änderung nicht verliert.

Der Schutz fehlte genau dort, wo zwei Schreiber sicher aufeinandertreffen: die
drei aggregierten Indexe (explorer.json, sitzungen.json, gremien.json) wurden
von jedem Schreiber unbedingt überschrieben. Ein lokaler Lauf parallel zum
stündlichen Job verlor deshalb still seine Änderungen.
"""
import json

import pytest
from google.api_core import exceptions as gexc

import s3util
from fake_gcs import FakeBucket

KEY = "data/x.json"


def test_schreibt_das_ergebnis_des_mutators():
    bucket = FakeBucket({KEY: json.dumps({"a": 1})})

    s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={})

    assert bucket.json(KEY) == {"a": 1, "b": 2}


def test_fremde_aenderung_ueberlebt_den_konflikt():
    """Der eigentliche Zweck: der zweite Schreiber verliert nichts mehr.

    Der Störenfried schreibt GENAU in der Lücke zwischen unserem Lesen und
    unserem Schreiben — vor dem Fix hätte unser Upload seine Zeile überbügelt.
    """
    bucket = FakeBucket({KEY: json.dumps({"a": 1})})
    einmal = [True]

    def stoere():
        if einmal.pop() if einmal else False:
            bucket.setze(KEY, {"a": 1, "fremd": 9})

    bucket.vor_put = stoere

    s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={})

    assert bucket.json(KEY) == {"a": 1, "fremd": 9, "b": 2}


def test_ohne_aenderung_wird_nicht_geschrieben():
    """`None` heisst "nichts zu tun" — der Index behält Generation und Cache.

    Die Reparatur-Wege (patch_termin, patch_beratungen) laufen oft ins Leere;
    ein Write ohne Änderung kostete jedes Mal die Frontend-Caches.
    """
    bucket = FakeBucket({KEY: json.dumps({"a": 1})})

    assert s3util.cas_update(bucket, KEY, lambda alt: None, default={}) is None
    assert bucket.puts == [], "kein Upload"
    assert bucket.generations[KEY] == 1, "Generation unverändert"


def test_legt_neu_an_und_verliert_den_anleger_nicht():
    """Generation 0 heisst "es gibt noch nichts" — und ist als Precondition
    genau die Aussage "es gibt es immer noch nicht". Legt jemand in der Lücke
    an, wird sein Stand gelesen statt überbügelt."""
    bucket = FakeBucket()
    einmal = [True]

    def stoere():
        if einmal:
            einmal.pop()
            bucket.setze(KEY, {"fremd": 9})

    bucket.vor_put = stoere

    s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={})

    assert bucket.json(KEY) == {"fremd": 9, "b": 2}


def test_gibt_auf_statt_still_zu_verlieren():
    """Ein Dauerkonflikt muss WERFEN. Still aufgeben wäre exakt der Fehler,
    den diese Funktion behebt — nur mit mehr Code davor."""
    bucket = FakeBucket({KEY: json.dumps({"a": 1})})
    bucket.vor_put = lambda: bucket.setze(KEY, {"a": 1, "immer": "neu"})

    with pytest.raises(RuntimeError, match="Versuche"):
        s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2},
                          default={}, versuche=3, log=lambda *a, **k: None)


def test_mutator_sieht_bei_der_wiederholung_den_frischen_stand():
    """Kontrakt für die Aufrufer: der mutator läuft erneut, und zwar auf dem
    Stand des fremden Schreibers — nicht auf dem veralteten. Wer darin zählt,
    muss den Zähler zu Beginn zurücksetzen (sonst zählt er doppelt)."""
    bucket = FakeBucket({KEY: json.dumps({"n": 1})})
    gesehen = []
    einmal = [True]

    def stoere():
        if einmal:
            einmal.pop()
            bucket.setze(KEY, {"n": 2})

    bucket.vor_put = stoere

    def mutator(alt):
        gesehen.append(alt["n"])
        return {"n": alt["n"] + 10}

    s3util.cas_update(bucket, KEY, mutator, default={})

    assert gesehen == [1, 2], "zweiter Lauf muss den FRISCHEN Stand sehen"
    assert bucket.json(KEY) == {"n": 12}


class _LesefehlerBucket(FakeBucket):
    """Bucket, dessen Lesen die ersten `n` Male mit NotFound antwortet.

    Das ist kein erfundener Fall: GCS heftet an den Download die zuvor
    gelesene Generation. Ersetzt ein fremder Schreiber das Objekt genau
    dazwischen, kommt **404** zurück, obwohl der Key existiert (s.
    get_json_with_generation).
    """

    def __init__(self, objects=None, wirft=0):
        super().__init__(objects)
        self.wirft = wirft

    def get_blob(self, key):
        blob = super().get_blob(key)
        if blob is not None and self.wirft > 0:
            bucket = self

            def _wirf():
                bucket.wirft -= 1
                raise gexc.NotFound("generation weg")

            blob.download_as_bytes = _wirf
        return blob


def test_ueberholte_generation_beim_lesen_setzt_neu_an():
    bucket = _LesefehlerBucket({KEY: json.dumps({"a": 1})},
                               wirft=s3util.GENERATION_VERSUCHE)

    s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={},
                      log=lambda *a, **k: None)

    assert bucket.json(KEY) == {"a": 1, "b": 2}


def test_log_darf_eine_schlichte_funktion_sein():
    """`flush=True` gehört in den Default, nicht in den Aufruf: sonst bricht
    jedes übergebene Log, das nur eine Nachricht entgegennimmt."""
    zeilen = []
    bucket = FakeBucket({KEY: json.dumps({"a": 1})})
    einmal = [True]
    bucket.vor_put = lambda: einmal and (einmal.pop(), bucket.setze(KEY, {"a": 2}))

    s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={},
                      log=zeilen.append)

    assert zeilen and KEY in zeilen[0]


def test_wartet_zwischen_den_versuchen_und_zwar_nicht_im_gleichtakt():
    """Ohne Pause laufen zwei Schreiber in einen Livelock: sie lesen gleich
    schnell neu, stossen wieder zusammen und verbrauchen ihre Versuche
    gegeneinander. Bei der Abnahme gegen echtes GCS (2026-08-24, drei Prozesse
    im Dauerfeuer) ist genau daran einer von dreien gestorben, während die
    beiden anderen vollständig durchliefen.

    Der Jitter ist der zweite Teil: ohne ihn warten beide GLEICH lang und
    treffen sich im nächsten Versuch wieder."""
    wartezeiten = []

    def lauf():
        bucket = FakeBucket({KEY: json.dumps({"a": 1})})
        rest = [3]

        def stoere():
            if rest[0]:
                rest[0] -= 1
                bucket.setze(KEY, {"a": 1, "runde": rest[0]})

        bucket.vor_put = stoere
        s3util.cas_update(bucket, KEY, lambda alt: {**alt, "b": 2}, default={},
                          log=lambda *a: None, schlaf=wartezeiten.append)

    lauf()
    erste = list(wartezeiten)
    assert len(erste) == 3, "je Konflikt eine Pause"
    assert all(t > 0 for t in erste), "die Pause muss echt sein"
    assert erste[-1] > erste[0], "spätere Versuche warten länger"

    wartezeiten.clear()
    lauf()
    assert wartezeiten != erste, "Jitter: zwei Schreiber warten nicht gleich lang"


# --- Objekt-Metadaten ------------------------------------------------------

def test_put_bytes_legt_metadaten_am_objekt_ab():
    """Formatversionen brauchen eine Kennung, die im Listing sichtbar ist.

    Ohne Objekt-Metadaten hieße ein Formatwechsel, alle Objekte einzeln zu
    lesen — bei 41.118 Sidecars keine Option. put_pdf_bytes konnte das schon,
    put_bytes bisher nicht.
    """
    b = FakeBucket()
    s3util.put_bytes(b, "x/markup/a.txt", b"[fett]x[/fett]",
                     content_type="text/plain", metadata={"markup-version": 1})
    assert b.get_blob("x/markup/a.txt").metadata == {"markup-version": "1"}


def test_put_bytes_ohne_metadaten_bleibt_beim_bestandsverhalten():
    b = FakeBucket()
    s3util.put_bytes(b, "x/y.json", b"{}", content_type="application/json")
    assert b.get_blob("x/y.json").metadata is None
