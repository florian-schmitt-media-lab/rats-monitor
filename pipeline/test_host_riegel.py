"""Riegel je Host: Sperrt ein Portal uns erkennbar, geht kein weiterer Abruf an
diesen Host hinaus, gleich welcher Adapter oder welche Schleife es versucht.

Geprüft an der echten Session aus `scrape_vorlagen.make_session` gegen einen
lokalen HTTP-Server, der jede Anfrage zählt. Damit greift auch der Retry von
urllib3, den ein ersetzter `HTTPAdapter.send` übersprünge.
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

import gate
import portal_block as PB


class _Portal:
    """Lokaler Fake-Server: `antwort` = (status, content-type, body) je Pfad."""

    def __init__(self):
        self.anfragen = []
        self.antworten = {}
        portal = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                portal.anfragen.append(self.path)
                antwort = portal.antworten.get(
                    self.path, (200, "text/html; charset=utf-8", b"<html>ok</html>"))
                status, typ, body = antwort[:3]
                kopf = antwort[3] if len(antwort) > 3 else {}
                self.send_response(status)
                self.send_header("Content-Type", typ)
                for k, v in kopf.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def schliessen(self):
        self.server.shutdown()


@pytest.fixture
def portal(monkeypatch):
    import scrape_vorlagen
    import zeitbudget
    monkeypatch.setattr(zeitbudget, "_frist", None)
    monkeypatch.setattr(scrape_vorlagen, "_captcha_alert", lambda url, kind: None)
    # Der Backoff des Retry soll den Test nicht verlangsamen.
    monkeypatch.setattr("urllib3.util.retry.Retry.sleep", lambda self, response=None: None)
    PB.vergessen()
    p = _Portal()
    yield p
    p.schliessen()
    PB.vergessen()


def _session():
    import scrape_vorlagen
    s = scrape_vorlagen.make_session()
    # Der lokale Server spricht http; dieselbe Adapter-Konfiguration wie für https.
    s.mount("http://", s.get_adapter("https://portal.example/"))
    return s


GATE = (200, "text/html", b"<html><altcha-widget></altcha-widget></html>")


def test_nach_einem_gate_geht_kein_weiterer_abruf_an_den_host(portal):
    portal.antworten["/a"] = GATE
    s = _session()
    with pytest.raises(gate.GateBlockiert):
        s.get(portal.url + "/a")
    for pfad in ("/b", "/c"):
        with pytest.raises(PB.PortalGesperrt):
            s.get(portal.url + pfad)
    # Auch eine frische Session desselben Prozesses fragt nicht mehr an.
    with pytest.raises(PB.PortalGesperrt):
        _session().get(portal.url + "/d")
    assert portal.anfragen == ["/a"]


def test_ein_gate_ist_eine_sperre_fuer_die_jobs(portal):
    """Die Jobs behandeln ein Gate wie jede Sperre: kein Retry, Pause."""
    import portal_sperre
    portal.antworten["/a"] = GATE
    with pytest.raises(gate.GateBlockiert) as ex:
        _session().get(portal.url + "/a")
    assert portal_sperre.ist_sperre(ex.value)
    with pytest.raises(PB.PortalGesperrt):
        PB.pruefen("Teststadt")


def test_429_wird_nicht_wiederholt_und_sperrt_den_host(portal):
    portal.antworten["/a"] = (429, "text/plain", b"zu viele")
    s = _session()
    with pytest.raises(PB.PortalGesperrt):
        s.get(portal.url + "/a")
    with pytest.raises(PB.PortalGesperrt):
        s.get(portal.url + "/b")
    assert portal.anfragen == ["/a"]


VERBOTEN = (403, "text/html", b"<html>Forbidden</html>")


def test_drei_403_in_folge_sperren_den_host(portal):
    for pfad in ("/a", "/b", "/c"):
        portal.antworten[pfad] = VERBOTEN
    s = _session()
    for pfad in ("/a", "/b"):
        assert s.get(portal.url + pfad).status_code == 403
    with pytest.raises(PB.PortalGesperrt):
        s.get(portal.url + "/c")
    with pytest.raises(PB.PortalGesperrt):
        s.get(portal.url + "/d")
    assert portal.anfragen == ["/a", "/b", "/c"]


def test_einzelne_403_zwischen_erfolgen_sperren_nicht(portal):
    """Ein einzelnes nicht freigegebenes Dokument ist keine Sperre."""
    portal.antworten["/x"] = VERBOTEN
    s = _session()
    for pfad in ("/x", "/ok", "/x", "/ok", "/x", "/ok"):
        s.get(portal.url + pfad)
    PB.pruefen()
    assert len(portal.anfragen) == 6


# ---------------------------------------------------------------------------
# Nachbesserungen aus dem Review
# ---------------------------------------------------------------------------
def test_einzelnes_kaputtes_dokument_mit_5xx_setzt_den_host_nicht_aus(portal):
    portal.antworten["/kaputt.pdf"] = (500, "text/plain", b"x")
    s = _session()
    for pfad in ("/kaputt.pdf", "/ok", "/kaputt.pdf", "/ok", "/kaputt.pdf", "/ok"):
        try:
            s.get(portal.url + pfad)
        except requests.exceptions.RetryError:
            pass
    PB.pruefen()
    assert portal.anfragen[-1] == "/ok"


def test_drei_erschoepfte_5xx_in_folge_setzen_den_host_aus(portal):
    for pfad in ("/a", "/b", "/c"):
        portal.antworten[pfad] = (503, "text/plain", b"busy")
    s = _session()
    for pfad in ("/a", "/b", "/c"):
        with pytest.raises(requests.exceptions.RetryError):
            s.get(portal.url + pfad)
    n = len(portal.anfragen)
    with pytest.raises(PB.HostAusgesetzt):
        s.get(portal.url + "/d")
    assert len(portal.anfragen) == n


def test_403_hinter_einem_erfolg_sind_einzelfehler(portal):
    """Nicht freigegebene Anlagen hinter einem erfolgreichen Listing sind
    Alltag, auch mehrere hintereinander."""
    for pfad in ("/a1", "/a2", "/a3", "/a4"):
        portal.antworten[pfad] = VERBOTEN
    s = _session()
    s.get(portal.url + "/liste")
    for pfad in ("/a1", "/a2", "/a3", "/a4"):
        assert s.get(portal.url + pfad).status_code == 403
    PB.pruefen()


def test_viele_403_in_folge_sperren_auch_nach_einem_erfolg(portal):
    s = _session()
    s.get(portal.url + "/liste")
    for i in range(PB.MAX_ABWEISUNGEN_NACH_ERFOLG):
        portal.antworten[f"/x{i}"] = VERBOTEN
    with pytest.raises(PB.PortalGesperrt):
        for i in range(PB.MAX_ABWEISUNGEN_NACH_ERFOLG):
            s.get(portal.url + f"/x{i}")
    assert len(portal.anfragen) == 1 + PB.MAX_ABWEISUNGEN_NACH_ERFOLG


def test_eine_sperre_gilt_fuer_den_ganzen_prozess_auch_nach_vergessen(portal):
    """Zwei Kommunen auf einem Host: die zweite fragt den gesperrten Host nicht
    neu an, und ihr Pass sieht die Sperre."""
    portal.antworten["/a"] = GATE
    with pytest.raises(gate.GateBlockiert):
        _session().get(portal.url + "/a")
    PB.vergessen()                     # nächste Kommune
    with pytest.raises(PB.PortalGesperrt):
        _session().get(portal.url + "/b")
    with pytest.raises(PB.PortalGesperrt):
        PB.pruefen("Zweite Kommune")
    assert portal.anfragen == ["/a"]


def test_abgewiesene_abrufe_schlafen_nicht_den_takt(portal, monkeypatch):
    import takt
    geschlafen = []
    monkeypatch.setattr(takt, "MINDESTABSTAND", 5.0)
    monkeypatch.setattr(takt, "_schlafen", lambda s: geschlafen.append(s))
    portal.antworten["/a"] = GATE
    s = _session()
    with pytest.raises(gate.GateBlockiert):
        s.get(portal.url + "/a")
    geschlafen.clear()
    for i in range(5):
        with pytest.raises(PB.PortalGesperrt):
            s.get(portal.url + f"/x{i}")
    assert geschlafen == []


def test_gate_marker_in_grosser_seite_ist_kein_gate(portal):
    """Eine normale Seite mit eingebettetem reCAPTCHA-Formular ist kein Gate."""
    portal.antworten["/gross"] = (200, "text/html",
                                  b"<html>" + b"x" * (70 * 1024) + b"g-recaptcha</html>")
    assert _session().get(portal.url + "/gross").status_code == 200
    PB.pruefen()


def test_als_sperre_holt_eine_geschluckte_sperre_hinter_anderem_fehler_ein():
    PB.vergessen()
    PB.merken("portal.example", "Gate (altcha)")
    ex = PB.als_sperre(RuntimeError("Teststadt: Zugriff durch Gate blockiert"), "Teststadt")
    assert isinstance(ex, PB.PortalGesperrt)
    PB.zuruecksetzen()
    anders = RuntimeError("Timeout")
    assert PB.als_sperre(anders) is anders


def test_geschluckte_sperre_plus_anderer_fehler_pausiert_die_kommune(monkeypatch):
    import scrape_incremental as SI
    vermerkt, zweiter, failed = [], [], []
    monkeypatch.setattr(SI.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))

    def pass_mit_gate():
        PB.merken("portal.example", "Gate (altcha)")
        raise RuntimeError("Teststadt: Zugriff durch Gate blockiert (kind=altcha)")

    ok, _, _, _ = SI._run_passes([("Teststadt", pass_mit_gate),
                                  ("Teststadt", lambda: zweiter.append(1) or (0, []))],
                                 failed_out=failed, slug="teststadt")
    assert ok is False and zweiter == [] and failed == []
    assert vermerkt == ["teststadt"]


# ---------------------------------------------------------------------------
# Zweite Review-Runde
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("status", [429, 503])
def test_retry_after_wird_nicht_im_lauf_abgewartet_und_nicht_wiederholt(portal, status):
    portal.antworten["/a"] = (status, "text/plain", b"spaeter", {"Retry-After": "120"})
    s = _session()
    try:
        s.get(portal.url + "/a")
    except PB.PortalGesperrt:
        pass
    assert portal.anfragen == ["/a"]


def test_weiterleitung_auf_gesperrten_fremden_host_sperrt_den_ausgangshost_nicht(portal):
    PB.merken("localhost", "Gate (altcha)")
    port = portal.server.server_address[1]
    portal.antworten["/anlage"] = (302, "text/plain", b"", {"Location": f"http://localhost:{port}/x"})
    s = _session()
    with pytest.raises(PB.PortalGesperrt):
        s.get(portal.url + "/anlage")
    assert PB.gesperrt("127.0.0.1") is None
    assert s.get(portal.url + "/ok").status_code == 200


@pytest.mark.parametrize("muster", [
    "/d{i}.pdf", "/bi/getfile.php?id={i}&type=do", "/bi/getfile.asp?id={i}",
    "/bi/do027.asp?DOLFDNR={i}", "/api.php?document_type_id=13&id={i}",
    "/public/attachment?id={i}", "/download/{i}",
])
def test_403_auf_dokumente_zaehlen_nicht_als_abweisung(portal, muster):
    pfade = [muster.format(i=i) for i in range(12)]
    for pfad in pfade:
        portal.antworten[pfad] = VERBOTEN
    s = _session()
    for pfad in pfade:
        assert s.get(portal.url + pfad).status_code == 403
    PB.pruefen()


def test_ausgesetzter_host_bleibt_fuer_die_weiteren_paesse_der_kommune_ausgesetzt(portal, monkeypatch):
    import scrape_incremental as SI
    for pfad in ("/a", "/b", "/c"):
        portal.antworten[pfad] = (503, "text/plain", b"busy")

    def vorlagen():
        s = _session()
        for pfad in ("/a", "/b", "/c"):
            try:
                s.get(portal.url + pfad)
            except requests.exceptions.RetryError:
                pass
        return (0, [])

    def protokolle():
        try:
            _session().get(portal.url + "/p")
        except PB.HostAusgesetzt:
            pass
        return (0, [])

    SI._run_passes([("Teststadt", vorlagen), ("Teststadt", protokolle)], slug="teststadt")
    assert "/p" not in portal.anfragen
