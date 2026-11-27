"""Takt je Host (`takt.py`): kleinster Abstand zwischen zwei Abrufen desselben
Portals, über alle Worker einer Session hinweg."""
import pytest

import takt


class _Uhr:
    def __init__(self):
        self.t = 100.0
        self.geschlafen = []

    def jetzt(self):
        return self.t

    def schlafen(self, s):
        self.geschlafen.append(round(s, 3))
        self.t += s


def _frisch(monkeypatch, abstaende, mindestens=0.0):
    uhr = _Uhr()
    monkeypatch.setattr(takt, "MINDESTABSTAND", mindestens)
    monkeypatch.setattr(takt, "_ABSTAND", dict(abstaende))
    monkeypatch.setattr(takt, "_LETZTER", {})
    monkeypatch.setattr(takt, "_jetzt", uhr.jetzt)
    monkeypatch.setattr(takt, "_schlafen", uhr.schlafen)
    return uhr


def test_zweiter_abruf_desselben_hosts_wartet_den_rest(monkeypatch):
    uhr = _frisch(monkeypatch, {"portal-a.example": 1.5})
    takt.warte("https://portal-a.example/vorlagen")
    uhr.t += 0.4
    takt.warte("https://portal-a.example/termine")
    assert uhr.geschlafen == [1.1]


def test_anderer_host_und_host_ohne_takt_warten_nicht(monkeypatch):
    uhr = _frisch(monkeypatch, {"portal-a.example": 1.5})
    takt.warte("https://portal-a.example/vorlagen")
    takt.warte("https://portal-b.example/vorlagen")
    takt.warte("https://buergerinfo.norden.de/si0040.asp")
    assert uhr.geschlafen == []


def test_bewachte_session_taktet_jeden_abruf(monkeypatch):
    uhr = _frisch(monkeypatch, {"x.example": 2.0})

    class Req:
        url = "https://x.example/a"

    class S:
        def send(self, request, **kw):
            return "ok"

    s = takt.bewachen(S())
    assert s.send(Req()) == "ok" and s.send(Req()) == "ok"
    assert uhr.geschlafen == [2.0]


def test_ab_werk_wartet_jeder_host_den_mindestabstand(monkeypatch):
    """Auch ohne Crawl-delay bekommt kein Portal mehr als einen Abruf je
    Mindestabstand, gleich wie viele Worker anfragen."""
    uhr = _frisch(monkeypatch, {}, mindestens=1.0)
    takt.warte("https://kleines-rathaus.example/a")
    uhr.t += 0.25
    takt.warte("https://kleines-rathaus.example/b")
    assert uhr.geschlafen == [0.75]


def test_crawl_delay_darf_den_mindestabstand_nur_erhoehen(monkeypatch):
    uhr = _frisch(monkeypatch, {"a.example": 0.2, "b.example": 3.0}, mindestens=1.0)
    for host in ("a.example", "b.example"):
        takt.warte(f"https://{host}/1")
        takt.warte(f"https://{host}/2")
    assert uhr.geschlafen == [1.0, 3.0]


def test_mindestabstand_ab_werk_ist_eine_sekunde():
    import importlib
    import os
    alt = os.environ.pop("RATSMONITOR_MINDESTABSTAND", None)
    try:
        assert importlib.reload(takt).MINDESTABSTAND == 1.0
    finally:
        if alt is not None:
            os.environ["RATSMONITOR_MINDESTABSTAND"] = alt
        importlib.reload(takt)


@pytest.mark.parametrize("wert,erwartet", [("0", 0.5), ("nan", 1.0), ("inf", 60.0), ("2", 2.0)])
def test_mindestabstand_aus_env_ist_gedeckelt(monkeypatch, wert, erwartet):
    monkeypatch.setenv("RATSMONITOR_MINDESTABSTAND", wert)
    assert takt._mindestabstand() == erwartet
