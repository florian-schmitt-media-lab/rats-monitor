"""Tests für die Gate-Erkennung (gate.py).

Ratsmonitor löst keine Anti-Bot-Gates. Eine Gate-Seite wird erkannt, die
Session als blockiert markiert, alarmiert, und der Abruf wirft `GateBlockiert`,
statt dass die Seite als „200 mit null Zeilen" bei einem Parser ankommt.
Kein Netzwerk nötig.
"""
import os

import pytest
import requests
from requests.adapters import BaseAdapter

import gate

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def test_is_gate_erkennt_gate_seiten_und_verneint_normale_seiten():
    assert gate.is_gate(_read("gate_altcha.html")) is True
    assert gate.is_gate(_read("gate_waf.html")) is True
    assert gate.is_gate(_read("session_do0040.html")) is False
    assert gate.is_gate("") is False
    assert gate.is_gate("<html><body>irgendwas</body></html>") is False


def test_gate_kind_klassifiziert_den_typ():
    assert gate.gate_kind(_read("gate_altcha.html")) == "altcha"
    assert gate.gate_kind(_read("gate_waf.html")) == "waf"
    assert gate.gate_kind('<script src="https://www.google.com/recaptcha/api.js">') == "recaptcha"
    assert gate.gate_kind('<div class="h-captcha"></div>') == "hcaptcha"
    assert gate.gate_kind("<title>Just a moment...</title>") == "cloudflare"
    assert gate.gate_kind("<p>Zum Schutz vor automatisierten Zugriffen</p>") == "unknown"
    assert gate.gate_kind("<html>Listing</html>") is None


def test_das_modul_erkennt_und_meldet_nur():
    """Die öffentliche Schnittstelle ist Erkennen und Melden: zwei Prüfer, der
    Session-Haken und die Ausnahme `GateBlockiert`."""
    oeffentlich = {n for n, w in vars(gate).items()
                   if not n.startswith("_") and callable(w)
                   and getattr(w, "__module__", None) == gate.__name__}
    assert oeffentlich == {"is_gate", "gate_kind", "install_gate_handling", "GateBlockiert"}


class _Transport(BaseAdapter):
    """Liefert für jede URL dieselbe HTML-Antwort und zählt Sendungen."""

    def __init__(self, html, typ="text/html; charset=utf-8"):
        super().__init__()
        self.html, self.typ, self.gesendet = html, typ, []

    def send(self, request, **kw):
        self.gesendet.append(request.url)
        r = requests.Response()
        r.status_code = 200
        r.headers["Content-Type"] = self.typ
        r._content = self.html.encode("utf-8")
        r.encoding = "utf-8"
        r.url = request.url
        r.request = request
        return r

    def close(self):
        pass


def _session(html, alert=None, typ="text/html; charset=utf-8"):
    s = requests.Session()
    t = _Transport(html, typ)
    s.mount("https://", t)
    gate.install_gate_handling(s, alert=alert)
    return s, t


def test_gate_wirft_markiert_und_alarmiert_ohne_retry():
    alarme = []
    s, t = _session(_read("gate_waf.html"), alert=lambda url, kind: alarme.append((url, kind)))
    with pytest.raises(gate.GateBlockiert):
        s.get("https://portal.example/vorlagen")
    assert s._gate_blocked == "waf"
    assert alarme == [("https://portal.example/vorlagen", "waf")]
    assert t.gesendet == ["https://portal.example/vorlagen"]     # kein zweiter Versuch


def test_normale_seite_geht_durch():
    s, t = _session("<html><body>Vorlagen</body></html>", alert=lambda *a: 1 / 0)
    assert s.get("https://portal.example/vorlagen").status_code == 200
    assert getattr(s, "_gate_blocked", None) is None


def test_nicht_html_wird_nicht_geprueft():
    s, _ = _session(_read("gate_altcha.html"), typ="application/pdf")
    assert s.get("https://portal.example/doc.pdf").status_code == 200


def test_ohne_alarm_callback_wirft_es_trotzdem():
    s, _ = _session(_read("gate_altcha.html"))
    with pytest.raises(gate.GateBlockiert):
        s.get("https://portal.example/a")
    assert s._gate_blocked == "altcha"


def test_werfender_alarm_verdeckt_das_gate_nicht():
    def kaputt(url, kind):
        raise RuntimeError("Mail kaputt")
    s, _ = _session(_read("gate_altcha.html"), alert=kaputt)
    with pytest.raises(gate.GateBlockiert):
        s.get("https://portal.example/a")
