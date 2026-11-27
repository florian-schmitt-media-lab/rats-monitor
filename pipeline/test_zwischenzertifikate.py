"""Portale, die ihr Zwischenzertifikat nicht mitschicken.

Manche Portale liefern nur das Blatt-Zertifikat (openssl: „unable to verify
the first certificate"). Browser und curl holen die Zwischenstelle per AIA
nach, Python/certifi nicht: jeder Abruf warf SSLError. Die Session vertraut
deshalb certifi PLUS den mitgelieferten Zwischenstellen; die Prüfung bleibt
an, nur die Kette wird vervollständigt.

Im offenen Stand braucht kein eingetragenes Portal eine Zwischenstelle. Die
Tests setzen deshalb eine selbst erzeugte Test-CA ein
(tests/fixtures/zwischenzertifikat_test.pem, CN „Ratsmonitor Test ICA").
"""
import os
import ssl

import certifi
import pytest

import zwischenzertifikate as Z
from scrape_vorlagen import make_session

TEST_ICA = "Ratsmonitor Test ICA"


@pytest.fixture(autouse=True)
def _test_zwischenstelle(monkeypatch):
    pfad = os.path.join(os.path.dirname(__file__), "tests", "fixtures",
                        "zwischenzertifikat_test.pem")
    with open(pfad, encoding="utf-8") as f:
        monkeypatch.setattr(Z, "ZWISCHENSTELLEN", f.read())
    monkeypatch.setattr(Z, "_PFAD", None)


def _subjects(cafile):
    ctx = ssl.create_default_context(cafile=cafile)
    return [dict(x[0] for x in c["subject"]) for c in ctx.get_ca_certs()]


def test_session_vertraut_der_zwischenstelle():
    s = make_session()
    assert isinstance(s.verify, str)
    namen = {d.get("commonName") for d in _subjects(s.verify)}
    assert TEST_ICA in namen


def test_die_ueblichen_wurzeln_bleiben_vertraut():
    namen = {d.get("commonName") for d in _subjects(make_session().verify)}
    assert "ISRG Root X1" in namen
    # Keine Wurzel aus certifi geht beim Anhängen verloren.
    certifi_namen = {d.get("commonName") for d in _subjects(certifi.where())}
    assert certifi_namen <= namen


def test_ohne_zwischenstelle_ist_das_buendel_certifi(monkeypatch):
    monkeypatch.setattr(Z, "ZWISCHENSTELLEN", "")
    namen = {d.get("commonName") for d in _subjects(Z.ca_bundle())}
    assert TEST_ICA not in namen and "ISRG Root X1" in namen


def test_eine_vorgefundene_datei_wird_nie_uebernommen(tmp_path, monkeypatch):
    """Sicherheit: kein fremder Prozess darf eine CA-Datei unterschieben. Wer
    den Namen aus einem früheren Lauf kennt und dort Eigenes ablegt, darf den
    nächsten Prozess nicht erreichen: das Bündel entsteht je Prozess neu, in
    einer eigenen Datei (mkstemp, 0600)."""
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(Z, "_PFAD", None)
    frueher = Z.ca_bundle()
    monkeypatch.setattr(Z, "_PFAD", None)   # ein neuer Prozess
    with open(frueher, "w") as f:
        f.write("BOESE")
    pfad = Z.ca_bundle()
    assert "BOESE" not in open(pfad).read()
    assert TEST_ICA in {d.get("commonName") for d in _subjects(pfad)}
    assert (os.stat(pfad).st_mode & 0o077) == 0
