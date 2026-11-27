"""Tests für die Erkennung einer Portal-Sperre am Abruf (portal_block.py).

Ein Portal kann mit einer Wicket-Fehlerseite sperren (HTTP 200, „Zu viele
Zugriffe"). Früher prüfte das nur ALLRIS net, und die Pool-Pässe schluckten
die Ausnahme als Einzelfehler. Jetzt prüft `portal_block` die fertige
Antwort jeder Session und merkt sich den Befund, auch wenn ihn jemand schluckt.
"""

import pytest
import requests
from urllib3.exceptions import MaxRetryError, ResponseError

import portal_block as PB

# Selbstgebaute Mini-Sperrseite: nur der Fehlerblock, den `portal_block` erkennt.
SPERRSEITE = (
    '<!DOCTYPE html><html lang="de"><head><title>ALLRIS - Suchen</title></head>'
    '<body><div class="message_header">Es ist ein Fehler aufgetreten</div>'
    '<div class="message_text">Zu viele Zugriffe aus Ihrem Netzwerk, Zugriff '
    'temporär gesperrt.</div></body></html>'
).encode("utf-8")
URL = "https://allrisnet-j.example.org/public/vo040"


def _antwort(inhalt: bytes, typ="text/html;charset=UTF-8", url=URL):
    r = requests.Response()
    r.status_code = 200
    r._content = inhalt
    r.headers["Content-Type"] = typ
    r.encoding = "utf-8"
    r.url = url
    return r


def _retry(status):
    grund = ResponseError(ResponseError.SPECIFIC_ERROR.format(status_code=status))
    return requests.exceptions.RetryError(MaxRetryError(None, URL, reason=grund))


@pytest.fixture(autouse=True)
def _leer():
    PB.vergessen()
    yield
    PB.vergessen()


def test_sperrseite_ist_ein_befund():
    assert "Zu viele Zugriffe" in PB.befund(_antwort(SPERRSEITE))


def test_sperrtext_in_grosser_seite_ist_keiner():
    """Eine Sperrseite ist klein. In einer großen Seite (Protokoll als HTML)
    ist derselbe Satz Inhalt, kein Befund, und wird gar nicht erst dekodiert."""
    gross = b"<html><body>" + b"x" * (64 * 1024) + SPERRSEITE + b"</body></html>"
    assert PB.befund(_antwort(gross)) is None


def test_wicket_ajax_antwort_als_xml_wird_geprueft():
    assert PB.befund(_antwort(SPERRSEITE, typ="text/xml;charset=UTF-8"))


def test_pdf_wird_nicht_geprueft():
    assert PB.befund(_antwort(SPERRSEITE, typ="application/pdf")) is None


def test_zugriff_verweigert_ist_keine_sperre():
    """ALLRIS classic meldet „Zugriff verweigert" bei nicht öffentlichen
    Dokumenten: eine Konfiguration, keine Sperre."""
    seite = b'<html><div class="message_text">Zugriff verweigert</div></html>'
    assert PB.befund(_antwort(seite)) is None


def test_erschoepfte_429_sind_ein_befund():
    assert "429" in PB.befund_retry(_retry(429))


def test_erschoepfte_503_sind_keiner():
    assert PB.befund_retry(_retry(503)) is None


def test_bewachen_wirft_und_merkt_sich_die_sperre():
    s = requests.Session()
    s.send = lambda request, **kw: _antwort(SPERRSEITE)
    PB.bewachen(s)

    with pytest.raises(PB.PortalGesperrt) as ex:
        s.get(URL)
    assert "Zu viele Zugriffe" in str(ex.value)

    # Wer die Ausnahme schluckt, hebt den Befund nicht auf.
    with pytest.raises(PB.PortalGesperrt) as ex:
        PB.pruefen("Stadt Birkenhain")
    assert "Stadt Birkenhain" in str(ex.value)
    assert "allrisnet-j.example.org" in str(ex.value)

    PB.vergessen()
    PB.pruefen("Stadt Birkenhain")


def test_bewachen_macht_aus_erschoepften_429_eine_sperre():
    s = requests.Session()

    def send(request, **kw):
        raise _retry(429)

    s.send = send
    PB.bewachen(s)
    with pytest.raises(PB.PortalGesperrt) as ex:
        s.get(URL)
    assert isinstance(ex.value.__cause__, requests.exceptions.RetryError)
    with pytest.raises(PB.PortalGesperrt):
        PB.pruefen()


def test_bewachen_laesst_normale_antworten_durch():
    s = requests.Session()
    s.send = lambda request, **kw: _antwort(b"<html>ok</html>")
    PB.bewachen(s)
    assert s.get(URL).text == "<html>ok</html>"
    PB.pruefen()


# ---------------------------------------------------------------------------
# Verdrahtung in scrape_vorlagen.make_session: echte Session, nur der Adapter
# (das Netz) ist ersetzt.
# ---------------------------------------------------------------------------
@pytest.fixture
def netz(monkeypatch):
    import scrape_vorlagen
    import zeitbudget
    monkeypatch.setattr(zeitbudget, "_frist", None)
    alarme = []
    monkeypatch.setattr(scrape_vorlagen, "_captcha_alert",
                        lambda url, kind: alarme.append(kind))
    box = {}

    def send(self, request, **kw):
        if "fehler" in box:
            raise box["fehler"]
        r = _antwort(box["inhalt"], typ=box.get("typ", "text/html;charset=UTF-8"),
                     url=request.url)
        r.request = request
        return r

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return box, alarme, scrape_vorlagen.make_session()


def test_make_session_erkennt_die_sperrseite(netz):
    box, _, s = netz
    box["inhalt"] = SPERRSEITE
    with pytest.raises(PB.PortalGesperrt):
        s.get(URL)
    with pytest.raises(PB.PortalGesperrt):
        PB.pruefen("Stadt Birkenhain")


def test_make_session_macht_aus_erschoepften_429_eine_sperre(netz):
    box, _, s = netz
    box["fehler"] = _retry(429)
    with pytest.raises(PB.PortalGesperrt):
        s.get(URL)


def test_make_session_laesst_erschoepfte_503_als_netzfehler(netz):
    box, _, s = netz
    box["fehler"] = _retry(503)
    with pytest.raises(requests.exceptions.RetryError) as ex:
        s.get(URL)
    assert not isinstance(ex.value, PB.PortalGesperrt)
    # Ein einzelner erschöpfter Retry ist weder Sperre noch Aussetzen.
    PB.pruefen()


def test_eine_gate_seite_ist_eine_sperre_mit_eigenem_alarm(netz):
    """Das Gate behält seinen Alarm (`_gate_blocked`, Mail, `gate.GateBlockiert`)
    und gilt zugleich als Sperre: der Host bleibt gemerkt."""
    import gate
    box, alarme, s = netz
    box["inhalt"] = b"<html>just a moment, checking your browser</html>"
    with pytest.raises(gate.GateBlockiert):
        s.get(URL)
    assert getattr(s, "_gate_blocked", None) == "cloudflare"
    assert alarme == ["cloudflare"]
    with pytest.raises(PB.PortalGesperrt):
        PB.pruefen()
