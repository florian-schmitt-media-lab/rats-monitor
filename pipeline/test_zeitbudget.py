"""Zeitbudget je Kommune im Stundenlauf.

Antwortet ein Portal mit 20 bis 115 s je Seite, reißt eine Gruppe, die ihre
Portale seriell abläuft, das Task-Timeout; alle Portale dahinter laufen nie,
keines pingt. Eine Frist je Kommune hält ein langsames Portal von den übrigen
fern.
"""
import pytest

import zeitbudget as Z


class _Uhr:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def uhr(monkeypatch):
    u = _Uhr()
    monkeypatch.setattr(Z, "_jetzt", u)
    monkeypatch.setattr(Z, "_frist", None)
    return u


def test_ohne_frist_wird_nie_geworfen(uhr):
    uhr.t = 1e9
    Z.pruefen("irgendwo")
    assert not Z.abgelaufen()


def test_frist_wirft_ab_ihrem_ende_und_nur_innerhalb_der_kommune(uhr):
    with Z.kommune(60):
        uhr.t += 59
        Z.pruefen("Listing")
        uhr.t += 1
        with pytest.raises(Z.ZeitbudgetErreicht, match="Fetch"):
            Z.pruefen("Fetch")
    # Die nächste Kommune beginnt ohne die alte Frist.
    Z.pruefen("danach")


def test_frist_endet_auch_nach_einer_exception(uhr):
    with pytest.raises(ValueError):
        with Z.kommune(1):
            raise ValueError
    uhr.t += 10
    Z.pruefen("danach")


def test_ohne_budget_keine_frist(uhr):
    with Z.kommune(None):
        uhr.t += 1e6
        Z.pruefen("Backfill")


class _Session:
    def __init__(self):
        self.gesendet = []

    def send(self, request, **kw):
        self.gesendet.append(request.url)
        return "antwort"


class _Req:
    url = "https://portal/bi/si010_r.asp"


def test_waechter_laesst_nach_fristablauf_keinen_abruf_mehr_raus(uhr):
    s = Z.bewachen(_Session())
    with Z.kommune(5):
        assert s.send(_Req()) == "antwort"
        uhr.t += 5
        with pytest.raises(Z.ZeitbudgetErreicht):
            s.send(_Req())
    assert s.gesendet == ["https://portal/bi/si010_r.asp"]
    # Außerhalb einer Kommune (Index-Merge, Uploads) wirkt er nicht.
    assert s.send(_Req()) == "antwort"
