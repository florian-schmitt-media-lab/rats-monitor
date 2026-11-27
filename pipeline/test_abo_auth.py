"""Tests für das Abo-Token (Paket C3, abo_auth.py).

Das Token ist der Ersatz für die bisherige Krücke „wer die Adresse kennt, sieht
die Abos". Es wird von der Next-Route `/api/abo-token` hinter dem Login-Zwang
ausgestellt und vom Abo-Dienst geprüft. Beide Seiten teilen `ABO_AUTH_SECRET`.
"""
import base64
import json

import pytest

import abo_auth

SECRET = "geheim-fuer-den-test"
JETZT = 1_760_000_000.0


def _token(email="a.muster@redaktion.example", exp=JETZT + 900, secret=SECRET):
    return abo_auth.signiere(email, exp, secret)


def test_rundlauf():
    t = _token()

    assert abo_auth.pruefe(t, SECRET, jetzt=JETZT) == "a.muster@redaktion.example"


def test_abgelaufenes_token_gilt_nicht():
    t = _token(exp=JETZT - 1)

    assert abo_auth.pruefe(t, SECRET, jetzt=JETZT) is None


def test_falsche_signatur_gilt_nicht():
    t = _token(secret="anderes-geheimnis")

    assert abo_auth.pruefe(t, SECRET, jetzt=JETZT) is None


def test_manipulierte_adresse_gilt_nicht():
    """Wer die Nutzlast austauscht, ohne das Secret zu kennen, kommt nicht durch —
    genau der Angriff, den die Maskierungs-Krücke vorher nicht abwehren konnte."""
    t = _token()
    nutzlast, sig = t.split(".", 1)
    daten = json.loads(base64.urlsafe_b64decode(nutzlast + "==="))
    daten["email"] = "chef@redaktion.example"
    gefaelscht = base64.urlsafe_b64encode(
        json.dumps(daten).encode()).decode().rstrip("=")

    assert abo_auth.pruefe(f"{gefaelscht}.{sig}", SECRET, jetzt=JETZT) is None


@pytest.mark.parametrize("kaputt", ["", None, "kein-punkt", ".", "abc.", ".abc",
                                    "nicht-base64.xxxx", 42])
def test_muell_wirft_nicht(kaputt):
    assert abo_auth.pruefe(kaputt, SECRET, jetzt=JETZT) is None


def test_ohne_secret_gilt_kein_token():
    """Fehlt das Secret am Dienst, darf NICHT alles durchgewunken werden — die
    Härtung wäre sonst genau dann aus, wenn die Konfiguration schiefliegt."""
    assert abo_auth.pruefe(_token(), "", jetzt=JETZT) is None
    assert abo_auth.pruefe(_token(), None, jetzt=JETZT) is None


def test_adresse_wird_normalisiert():
    """Groß-/Kleinschreibung und Leerzeichen dürfen den Abgleich mit dem
    gespeicherten Abo nicht sprengen."""
    t = abo_auth.signiere("  A.Muster@redaktion.example ", JETZT + 900, SECRET)

    assert abo_auth.pruefe(t, SECRET, jetzt=JETZT) == "a.muster@redaktion.example"


def test_aus_header_liest_den_bearer():
    t = _token()

    assert abo_auth.aus_header(f"Bearer {t}") == t
    assert abo_auth.aus_header(f"bearer {t}") == t
    assert abo_auth.aus_header(t) == t          # nackt auch erlaubt
    assert abo_auth.aus_header("") is None
    assert abo_auth.aus_header(None) is None
