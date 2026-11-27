"""Deadman-Pings (healthcheck.py): Erfolgs- und Fehlschlag-Ping.

Gestubbt wird nur der Transport (`urllib.request.urlopen`), nie die Logik.
"""
import urllib.request

import healthcheck as hc


class _Aufnahme:
    """Nimmt auf, was an urlopen ging, statt es zu senden."""

    def __init__(self, wirft=None):
        self.anfragen, self.wirft = [], wirft

    def __call__(self, req, timeout=None):
        if isinstance(req, str):
            req = urllib.request.Request(req)
        self.anfragen.append(req)
        if self.wirft:
            raise self.wirft
        return self


def test_ping_fail_schickt_den_grund_an_die_fail_url(monkeypatch):
    auf = _Aufnahme()
    monkeypatch.setattr(hc.urllib.request, "urlopen", auf)
    monkeypatch.setenv("HC_PING_KALTTEST", "https://hc.example/ping/abc")
    hc.ping_fail("kalttest", "heute_ttfb ist=2.10 budget=1.20")
    (req,) = auf.anfragen
    assert req.full_url == "https://hc.example/ping/abc/fail"
    assert req.get_method() == "POST"
    assert req.data.decode("utf-8") == "heute_ttfb ist=2.10 budget=1.20"


def test_ping_fail_kuerzt_den_grund_auf_zehn_kilobyte(monkeypatch):
    # Mehrbyte-Zeichen am Schnitt: gekürzt wird in Bytes, und was ankommt,
    # bleibt gültiges UTF-8.
    auf = _Aufnahme()
    monkeypatch.setattr(hc.urllib.request, "urlopen", auf)
    monkeypatch.setenv("HC_PING_KALTTEST", "https://hc.example/ping/abc")
    hc.ping_fail("kalttest", "ä" * 20_000)
    (req,) = auf.anfragen
    assert 9_000 < len(req.data) <= 10_240
    assert set(req.data.decode("utf-8")) == {"ä"}


def test_ping_fail_ohne_env_var_sendet_nichts(monkeypatch):
    # Lokale Läufe dürfen den Cloud-Check nicht bewegen.
    auf = _Aufnahme()
    monkeypatch.setattr(hc.urllib.request, "urlopen", auf)
    monkeypatch.delenv("HC_PING_KALTTEST", raising=False)
    hc.ping_fail("kalttest", "egal")
    assert auf.anfragen == []


def test_ping_fail_schluckt_netzfehler(monkeypatch):
    monkeypatch.setattr(hc.urllib.request, "urlopen", _Aufnahme(wirft=OSError("weg")))
    monkeypatch.setenv("HC_PING_KALTTEST", "https://hc.example/ping/abc")
    hc.ping_fail("kalttest", "egal")        # wirft nicht


def test_ping_success_mit_rumpf_schickt_die_zusammenfassung(monkeypatch):
    auf = _Aufnahme()
    monkeypatch.setattr(hc.urllib.request, "urlopen", auf)
    monkeypatch.setenv("HC_PING_KALTTEST", "https://hc.example/ping/abc")
    hc.ping_success("kalttest", body="heute_ttfb ist=0.40 budget=1.20")
    (req,) = auf.anfragen
    assert req.full_url == "https://hc.example/ping/abc"
    assert req.get_method() == "POST"
    assert req.data.decode("utf-8") == "heute_ttfb ist=0.40 budget=1.20"


def test_ping_success_ohne_rumpf_bleibt_der_einfache_aufruf(monkeypatch):
    auf = _Aufnahme()
    monkeypatch.setattr(hc.urllib.request, "urlopen", auf)
    monkeypatch.setenv("HC_PING_OPARLA", "https://hc.example/ping/os")
    hc.ping_success("oparla")
    (req,) = auf.anfragen
    assert req.full_url == "https://hc.example/ping/os"
    assert req.get_method() == "GET"
