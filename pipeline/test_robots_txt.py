"""Tests für die zentrale robots.txt-Prüfung (robots_txt.py).

Jeder Abruf eines Portals läuft über `scrape_vorlagen.make_session`, und dort
prüft `robots_txt.bewachen` vor dem Senden, ob die robots.txt des Hosts den
Pfad für unseren User-Agent erlaubt. Kein Test geht ins Netz: `_holen` ist die
einzige Netzstelle und wird hier ersetzt.
"""
from pathlib import Path

import pytest
import requests
from requests.adapters import BaseAdapter

import robots_txt as R
import takt

FIX = Path(__file__).parent / "tests" / "fixtures" / "robots"


def _fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class _Quelle:
    """Steht für `_holen`: liefert je Host (status, text) und zählt Abrufe."""

    def __init__(self, antworten):
        self.antworten = antworten
        self.abrufe = []

    def __call__(self, url):
        self.abrufe.append(url)
        host = url.split("/")[2]
        antwort = self.antworten.get(host, (404, ""))
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


@pytest.fixture
def quelle(monkeypatch):
    def setzen(antworten):
        q = _Quelle(antworten)
        monkeypatch.setattr(R, "_holen", q)
        return q
    R.zuruecksetzen()
    yield setzen
    R.zuruecksetzen()


# ---------------------------------------------------------------------------
# Urteil je Pfad
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("datei,pfad,erwartet", [
    ("alles_verboten.txt", "/public/vo040", False),
    ("alles_verboten.txt", "/", False),
    ("ics_ausnahme.txt", "/termine/ics/rat.ics", True),
    ("ics_ausnahme.txt", "/oparl/v1/body", False),
    ("teilsperre.txt", "/api.php?action=vorlage", True),
    ("teilsperre.txt", "/documents.php?id=1", False),
    ("teilsperre.txt", "/config/x", False),
    ("nur_suchmaschinen.txt", "/si0040.php", False),
    ("leer.txt", "/irgendwas", True),
    ("wildcard.txt", "/dokument.pdf", False),
    ("wildcard.txt", "/dokument.pdf?x=1", True),
    ("wildcard.txt", "/internes/a", False),
    ("wildcard.txt", "/intern/oeffentlich/a", True),
    ("eigener_bot.txt", "/oeffentlich", True),
    ("eigener_bot.txt", "/privat/a", False),
    ("allow_vor_disallow.txt", "/pdf_melle/123.pdf", False),
    ("allow_vor_disallow.txt", "/bi/si0040.asp", True),
])
def test_urteil_je_pfad(quelle, datei, pfad, erwartet):
    quelle({"portal.example": (200, _fixture(datei))})
    assert R.erlaubt(f"https://portal.example{pfad}") is erwartet


# ---------------------------------------------------------------------------
# Kodierung: robots.txt ist UTF-8 (RFC 9309), mit oder ohne BOM
# ---------------------------------------------------------------------------
_ECHTES_HOLEN = R._holen


def _antwort(inhalt: bytes, content_type="text/plain"):
    r = requests.Response()
    r.status_code = 200
    r.headers["Content-Type"] = content_type
    r._content = inhalt
    # wie HTTPAdapter.build_response: text/plain ohne charset heißt ISO-8859-1
    r.encoding = requests.utils.get_encoding_from_headers(r.headers)
    return r


def test_bom_vor_user_agent_verbietet_trotzdem(monkeypatch):
    """requests dekodiert text/plain ohne charset als ISO-8859-1; das BOM hinge
    dann an `User-agent` und die Sperre fiele still weg."""
    R.zuruecksetzen()
    monkeypatch.setattr(R, "_holen", _ECHTES_HOLEN)
    monkeypatch.setattr(R.requests, "get", lambda *a, **k: _antwort(
        b"\xef\xbb\xbfUser-agent: *\nDisallow: /\n"))
    assert R.erlaubt("https://portal.example/public/vo040") is False


def test_parsen_entfernt_ein_fuehrendes_bom():
    gruppen = R.parsen("\ufeffUser-agent: *\nDisallow: /\n")
    assert gruppen and "*" in gruppen[0]["agents"]
    assert R.regel_fuer(R.gruppe_fuer(gruppen)[0], "/a") == (False, "/")


def test_umlaut_pfad_wird_als_utf8_gelesen(monkeypatch):
    R.zuruecksetzen()
    monkeypatch.setattr(R, "_holen", _ECHTES_HOLEN)
    monkeypatch.setattr(R.requests, "get", lambda *a, **k: _antwort(
        "User-agent: *\nDisallow: /sitzungsübersicht\n".encode("utf-8")))
    assert R.erlaubt("https://portal.example/sitzungs%C3%BCbersicht") is False
    assert R.erlaubt("https://portal.example/sitzungen") is True


# ---------------------------------------------------------------------------
# Geist der Datei: sperrt sie die Suchmaschinen namentlich, gilt das auch für uns
# ---------------------------------------------------------------------------
def test_namentliche_sperre_aller_gaengigen_bots_gilt_auch_fuer_uns(quelle):
    """Keine `*`-Gruppe, keine für uns, aber Googlebot und Bingbot gesperrt:
    gemeint sind alle Crawler."""
    quelle({"portal.example": (200, _fixture("alle_gaengigen_bots.txt"))})
    ok, grund = R.urteil("https://portal.example/bi/si0040.php")
    assert ok is False
    assert "Googlebot" in grund


@pytest.mark.parametrize("text,pfad,erwartet", [
    # nur KI-Crawler gesperrt: Suchmaschinen dürfen, wir auch
    ("User-agent: GPTBot\nDisallow: /\n", "/bi/a", True),
    # Bingbot allein reicht
    ("User-agent: Bingbot\nDisallow: /\n", "/bi/a", False),
    # nur ein Teilbaum für Googlebot gesperrt
    ("User-agent: Googlebot\nDisallow: /intern/\n", "/bi/a", True),
    ("User-agent: Googlebot\nDisallow: /intern/\n", "/intern/x", False),
    # eine `*`-Gruppe sagt ausdrücklich, was für alle übrigen gilt
    ("User-agent: Googlebot\nDisallow: /\n\nUser-agent: *\nAllow: /\n", "/bi/a", True),
    # eine eigene Gruppe für uns geht vor
    ("User-agent: Googlebot\nDisallow: /\n\nUser-agent: RatsMonitorBot\nAllow: /\n", "/bi/a", True),
])
def test_stellvertreter_nur_ohne_eigene_und_ohne_stern_gruppe(quelle, text, pfad, erwartet):
    quelle({"portal.example": (200, text)})
    assert R.erlaubt(f"https://portal.example{pfad}") is erwartet


def test_robots_txt_selbst_ist_immer_erlaubt(quelle):
    quelle({"portal.example": (200, _fixture("alles_verboten.txt"))})
    assert R.erlaubt("https://portal.example/robots.txt") is True


def test_user_agent_ist_ehrlich_und_ohne_kontakt_default():
    assert R.USER_AGENT.startswith("RatsMonitorBot/")
    assert "Mozilla" not in R.USER_AGENT
    assert R.produkt_token() == "ratsmonitorbot"


@pytest.mark.parametrize("ua,token", [
    ("RatsMonitorBot/1.0", "ratsmonitorbot"),
    ("RatsMonitorBot (+https://example.org/bot)", "ratsmonitorbot"),
    ("RatsMonitorBot", "ratsmonitorbot"),
    ("Rats_Monitor-Bot/2 (+https://example.org)", "rats_monitor-bot"),
])
def test_produkt_token_auch_ohne_slash(ua, token):
    assert R.produkt_token(ua) == token


def test_user_agent_per_env(monkeypatch):
    import importlib
    monkeypatch.setenv("RATSMONITOR_USER_AGENT", "MeinBot/2.0 (+https://example.org/bot)")
    try:
        neu = importlib.reload(R)
        assert neu.USER_AGENT == "MeinBot/2.0 (+https://example.org/bot)"
        assert neu.produkt_token() == "meinbot"
    finally:
        monkeypatch.delenv("RATSMONITOR_USER_AGENT")
        importlib.reload(R)


# ---------------------------------------------------------------------------
# Statustabelle
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("status,erwartet", [
    (404, True), (410, True), (400, True),
    (401, False), (403, False),
    (408, False), (429, False),
    (500, False), (503, False),
])
def test_status_der_robots_txt(quelle, status, erwartet):
    quelle({"portal.example": (status, "")})
    assert R.erlaubt("https://portal.example/public/vo040") is erwartet


@pytest.mark.parametrize("status", [408])
def test_drosselung_gilt_wie_5xx_nur_zehn_minuten(quelle, monkeypatch, status):
    """408 sagt „nicht jetzt", nicht „keine robots.txt": verboten, aber nur so
    lange gemerkt wie ein Serverfehler. 429 sperrt den Host (eigener Test)."""
    uhr = [1000.0]
    monkeypatch.setattr(R, "_jetzt", lambda: uhr[0])
    q = quelle({"portal.example": (status, "")})
    ok, grund = R.urteil("https://portal.example/a")
    assert not ok and str(status) in grund
    uhr[0] += 11 * 60
    q.antworten["portal.example"] = (404, "")
    assert R.erlaubt("https://portal.example/a") is True
    assert len(q.abrufe) == 2


def test_netzfehler_heisst_verboten(quelle):
    quelle({"portal.example": requests.exceptions.ConnectTimeout("zu")})
    assert R.erlaubt("https://portal.example/a") is False


def test_gate_seite_statt_robots_txt_heisst_verboten(quelle):
    gate_html = '<html><body><altcha-widget challengeurl="/_gate/challenge"></altcha-widget></body></html>'
    quelle({"portal.example": (200, gate_html)})
    assert R.erlaubt("https://portal.example/a") is False


def test_urteil_nennt_den_grund(quelle):
    quelle({"a.example": (403, ""), "b.example": (200, _fixture("alles_verboten.txt"))})
    ok, grund = R.urteil("https://a.example/x")
    assert not ok and "403" in grund
    ok, grund = R.urteil("https://b.example/x")
    assert not ok and "Disallow" in grund


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def test_ein_abruf_je_host(quelle):
    q = quelle({"portal.example": (200, _fixture("teilsperre.txt"))})
    for pfad in ("/a", "/b", "/documents.php", "/c?x=1"):
        R.erlaubt(f"https://portal.example{pfad}")
    assert q.abrufe == ["https://portal.example/robots.txt"]


def test_scheme_und_port_sind_eigene_eintraege(quelle):
    q = quelle({})
    R.erlaubt("https://portal.example/a")
    R.erlaubt("http://portal.example/a")
    R.erlaubt("https://portal.example:8443/a")
    assert len(q.abrufe) == 3


def test_ergebnis_gilt_24_stunden(quelle, monkeypatch):
    uhr = [1000.0]
    monkeypatch.setattr(R, "_jetzt", lambda: uhr[0])
    q = quelle({"portal.example": (200, _fixture("teilsperre.txt"))})
    R.erlaubt("https://portal.example/a")
    uhr[0] += 23 * 3600
    R.erlaubt("https://portal.example/a")
    assert len(q.abrufe) == 1
    uhr[0] += 2 * 3600
    R.erlaubt("https://portal.example/a")
    assert len(q.abrufe) == 2


def test_fehler_gilt_nur_zehn_minuten(quelle, monkeypatch):
    uhr = [1000.0]
    monkeypatch.setattr(R, "_jetzt", lambda: uhr[0])
    q = quelle({"portal.example": (503, "")})
    assert R.erlaubt("https://portal.example/a") is False
    uhr[0] += 9 * 60
    R.erlaubt("https://portal.example/a")
    assert len(q.abrufe) == 1
    uhr[0] += 2 * 60
    q.antworten["portal.example"] = (404, "")
    assert R.erlaubt("https://portal.example/a") is True
    assert len(q.abrufe) == 2


# ---------------------------------------------------------------------------
# Crawl-delay
# ---------------------------------------------------------------------------
def test_crawl_delay_setzt_den_takt(quelle, monkeypatch):
    monkeypatch.setattr(takt, "_ABSTAND", {})
    quelle({"melle.example": (200, _fixture("allow_vor_disallow.txt")),
            "bot.example": (200, _fixture("eigener_bot.txt"))})
    R.erlaubt("https://melle.example/bi/a")
    R.erlaubt("https://bot.example/a")
    assert takt.abstand_fuer("melle.example") == 2.0
    assert takt.abstand_fuer("bot.example") == 3.0


# ---------------------------------------------------------------------------
# bewachen: Prüfung vor dem Senden
# ---------------------------------------------------------------------------
class _FakeAdapter(BaseAdapter):
    """Transport ohne Netz: je URL eine feste Antwort, zählt Sendungen."""

    def __init__(self, antworten):
        super().__init__()
        self.antworten = antworten
        self.gesendet = []

    def send(self, request, **kw):
        self.gesendet.append(request.url)
        status, kopf = self.antworten.get(request.url, (200, {}))
        r = requests.Response()
        r.status_code = status
        r.headers.update(kopf)
        r._content = b"ok"
        r.url = request.url
        r.request = request
        r.connection = self
        return r

    def close(self):
        pass


def _session(antworten):
    s = requests.Session()
    a = _FakeAdapter(antworten)
    s.mount("https://", a)
    R.bewachen(s)
    return s, a


def test_bewachen_wirft_vor_dem_senden(quelle):
    quelle({"portal.example": (200, _fixture("alles_verboten.txt"))})
    s, a = _session({})
    with pytest.raises(R.RobotsVerboten):
        s.get("https://portal.example/public/vo040")
    assert a.gesendet == []


def test_bewachen_laesst_erlaubtes_durch(quelle):
    quelle({"portal.example": (200, _fixture("teilsperre.txt"))})
    s, a = _session({})
    assert s.get("https://portal.example/api.php?x=1").status_code == 200
    assert a.gesendet == ["https://portal.example/api.php?x=1"]


def test_redirect_ziel_wird_geprueft(quelle):
    quelle({"frei.example": (404, ""),
            "zu.example": (200, _fixture("alles_verboten.txt"))})
    s, a = _session({"https://frei.example/a": (302, {"Location": "https://zu.example/b"})})
    with pytest.raises(R.RobotsVerboten):
        s.get("https://frei.example/a")
    assert a.gesendet == ["https://frei.example/a"]


def test_bewachen_setzt_den_user_agent(quelle):
    quelle({})
    s, a = _session({})
    assert s.headers["User-Agent"] == R.USER_AGENT


# ---------------------------------------------------------------------------
# Merker gegen geschluckte Ausnahmen
# ---------------------------------------------------------------------------
def test_pruefen_wirft_nach_geschluckter_ausnahme(quelle):
    quelle({"portal.example": (200, _fixture("teilsperre.txt"))})
    s, _ = _session({})
    R.vergessen()
    try:
        s.get("https://portal.example/documents.php?id=7")
    except R.RobotsVerboten:
        pass   # ein Adapter, der Nebenwege still überspringt
    with pytest.raises(R.RobotsVerboten, match="Melle"):
        R.pruefen("Melle")
    R.vergessen()
    R.pruefen("Melle")


def test_pruefen_ohne_befund_wirft_nicht(quelle):
    quelle({})
    R.vergessen()
    R.pruefen("Melle")


def test_eine_logzeile_je_host(quelle, capsys):
    quelle({"portal.example": (200, _fixture("alles_verboten.txt"))})
    s, _ = _session({})
    for pfad in ("/a", "/b", "/c"):
        with pytest.raises(R.RobotsVerboten):
            s.get(f"https://portal.example{pfad}")
    zeilen = [z for z in capsys.readouterr().out.splitlines() if "[robots] VERBOTEN" in z]
    assert zeilen == ["[robots] VERBOTEN portal.example /a"]
    assert R.befunde()["portal.example"]["anzahl"] == 3


def test_make_session_ist_bewacht(quelle):
    """Jeder Adapter holt seine Session aus make_session: dort hängt die Prüfung."""
    import scrape_vorlagen
    quelle({"portal.example": (200, _fixture("alles_verboten.txt"))})
    s = scrape_vorlagen.make_session(captcha_alarm=False)
    a = _FakeAdapter({})
    s.mount("https://", a)
    with pytest.raises(R.RobotsVerboten):
        s.get("https://portal.example/a")
    assert a.gesendet == []
    assert s.headers["User-Agent"] == R.USER_AGENT


# ---------------------------------------------------------------------------
# Werkzeug-Sperre, Abgleich des Tokens, eigener User-Agent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text,erwartet", [
    # Skripte wie unseres ausgesperrt, Suchmaschinen und `*` dürfen
    ("User-agent: *\nAllow: /\n\nUser-agent: python-requests\nDisallow: /\n", False),
    ("User-agent: Scrapy\nUser-agent: curl\nDisallow: /\n", False),
    ("User-agent: Wget\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /\n", False),
    # nur ein Teilbaum für Werkzeuge gesperrt: andere Pfade bleiben frei
    ("User-agent: python-requests\nDisallow: /intern/\n", True),
    # eine Gruppe für uns geht auch hier vor
    ("User-agent: python-requests\nDisallow: /\n\nUser-agent: RatsMonitorBot\nAllow: /\n", True),
])
def test_gesperrte_abrufwerkzeuge_gelten_fuer_uns(quelle, text, erwartet):
    quelle({"portal.example": (200, text)})
    assert R.erlaubt("https://portal.example/bi/si0040.php") is erwartet


def test_gruppe_mit_kuerzerem_namen_unseres_bots_gilt(quelle):
    """`User-agent: RatsMonitor` meint uns, auch wenn unser Token länger ist."""
    quelle({"portal.example": (200, "User-agent: *\nAllow: /\n\nUser-agent: RatsMonitor\nDisallow: /\n")})
    assert R.erlaubt("https://portal.example/a") is False


def test_eigener_user_agent_umgeht_keine_sperre_gegen_ratsmonitorbot(quelle, monkeypatch):
    import importlib
    monkeypatch.setenv("RATSMONITOR_USER_AGENT", "MeinBot/2.0 (+https://example.org/bot)")
    try:
        neu = importlib.reload(R)
        monkeypatch.setattr(neu, "_holen", lambda url: (
            200, "User-agent: *\nAllow: /\n\nUser-agent: RatsMonitorBot\nDisallow: /\n"))
        assert neu.erlaubt("https://portal.example/a") is False
    finally:
        monkeypatch.delenv("RATSMONITOR_USER_AGENT")
        importlib.reload(R)


@pytest.mark.parametrize("ua", [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Mozilla/5.0",
    "curl/8.0",
    "python-requests/2.32",
])
def test_browser_oder_werkzeug_als_user_agent_wird_abgelehnt(ua):
    with pytest.raises(ValueError):
        R.pruefe_user_agent(ua)


def test_eigener_bot_name_als_user_agent_ist_erlaubt():
    assert R.pruefe_user_agent("MeinBot/2.0 (+https://example.org/bot)") == \
        "MeinBot/2.0 (+https://example.org/bot)"


@pytest.mark.parametrize("ua", [
    "MeinBot/1.0 (operator: betrieb@example.org)",
    "MeinBot/1.0 (+https://example.org/kooperation)",
])
def test_kontaktangaben_mit_browserwort_als_teilstring_sind_erlaubt(ua):
    assert R.pruefe_user_agent(ua) == ua


@pytest.mark.parametrize("ua", ["Python/3.12 aiohttp/3.9", "Scrapy-Rats/1.0"])
def test_werkzeug_an_spaeterer_stelle_wird_abgelehnt(ua):
    with pytest.raises(ValueError):
        R.pruefe_user_agent(ua)


def test_robots_txt_mit_429_sperrt_den_host(quelle):
    import portal_block
    portal_block.zuruecksetzen()
    quelle({"portal.example": (429, "")})
    assert R.erlaubt("https://portal.example/a") is False
    with pytest.raises(portal_block.PortalGesperrt):
        portal_block.pruefen()
    portal_block.zuruecksetzen()


def test_robots_txt_mit_challenge_pfad_ist_keine_gate_seite(quelle):
    quelle({"portal.example": (200, "User-agent: *\nDisallow: /cdn-cgi/challenge-platform/\n")})
    assert R.erlaubt("https://portal.example/a") is True


@pytest.mark.parametrize("ua", ["Apache-HttpClient/4.5", "RatsMonitorBot/1.0 python-requests/2.3"])
def test_weitere_werkzeuge_im_user_agent_werden_abgelehnt(ua):
    with pytest.raises(ValueError):
        R.pruefe_user_agent(ua)


def test_url_pfad_in_klammern_ist_kein_produkt():
    ua = "MeinBot/1.0 (+https://example.de/java/)"
    assert R.pruefe_user_agent(ua) == ua
