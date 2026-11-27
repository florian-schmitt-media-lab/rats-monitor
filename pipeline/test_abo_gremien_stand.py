"""Speicher des Zustands je Gremien-/Sitzungs-Abo (`abo_gremien_stand`).

Geprüft über den Generationen-Bucket aus `fake_gcs` (er prüft Preconditions
wirklich) und über den lokalen Ordner. Drei Dinge zählen: der Prefix liegt
unter `abos/` (sonst stiller 403 am Dienst-SA), das Anlegen überschreibt nie
einen vorhandenen Zustand, und ein paralleler Schreiber geht nicht verloren.
"""
import pytest

import abo_gremien_stand
from fake_gcs import FakeBucket


@pytest.fixture(params=["gcs", "lokal"])
def speicher(request, tmp_path):
    if request.param == "gcs":
        s = abo_gremien_stand.GcsStand(bucket=FakeBucket())
    else:
        s = abo_gremien_stand.LokalerStand(tmp_path / "gremien-stand")
    return s


def test_prefix_liegt_unter_abos():
    # Der App-SA darf im privaten Bucket nur unterhalb von abos/ schreiben
    # (bedingte IAM-Bindung). Ein Zustand anderswo wäre ein stiller 403.
    assert abo_gremien_stand.schluessel("9f2c") == "abos/gremien-stand/9f2c.json"
    assert abo_gremien_stand.PREFIX.startswith("abos/")


def test_anlegen_ueberschreibt_keinen_vorhandenen_zustand(speicher):
    assert speicher.anlegen("a1", {"abo_id": "a1", "erststand": "erst"}) is True
    assert speicher.anlegen("a1", {"abo_id": "a1", "erststand": "zweit"}) is False
    assert speicher.lese("a1")["erststand"] == "erst"


def test_aendern_trifft_nur_einen_vorhandenen_zustand(speicher):
    # Ein inzwischen gelöschtes Abo darf der Lauf nicht wiederbeleben.
    assert speicher.aendere("weg", lambda s: dict(s, x=1)) is None
    assert speicher.lese("weg") is None

    speicher.anlegen("a1", {"abo_id": "a1", "n": 1})
    neu = speicher.aendere("a1", lambda s: dict(s, n=s["n"] + 1))
    assert neu["n"] == 2 and speicher.lese("a1")["n"] == 2


def test_loeschen_ist_fail_open(speicher):
    speicher.anlegen("a1", {"abo_id": "a1"})
    speicher.loesche("a1")
    assert speicher.lese("a1") is None
    speicher.loesche("a1")  # zweimal löschen wirft nicht


def test_paralleler_schreiber_geht_nicht_verloren():
    bucket = FakeBucket()
    s = abo_gremien_stand.GcsStand(bucket=bucket)
    s.anlegen("a1", {"abo_id": "a1", "gemeldet": {}})
    schluessel = abo_gremien_stand.schluessel("a1")
    gestoert = {"n": 0}

    def fremd():
        # Genau in der Lücke zwischen Lesen und Schreiben schreibt jemand.
        if gestoert["n"] == 0:
            gestoert["n"] += 1
            bucket.setze(schluessel, {"abo_id": "a1", "gemeldet": {"fremd": 1}})
    bucket.vor_put = fremd

    s.aendere("a1", lambda st: dict(st, gemeldet=dict(st["gemeldet"], eigen=1)))

    assert bucket.json(schluessel)["gemeldet"] == {"fremd": 1, "eigen": 1}


def test_lese_viele_ueberspringt_fehlende(speicher):
    speicher.anlegen("a1", {"abo_id": "a1"})
    assert set(speicher.lese_viele(["a1", "a2"])) == {"a1"}
