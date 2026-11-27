"""Konvention: ein Portal wird nur über `scrape_vorlagen.make_session` abgerufen.

Nur dort prüft `robots_txt` vor dem Abruf die robots.txt des Hosts und setzt
den ehrlichen User-Agent. Ein Modul, das selbst `requests.get` oder `urlopen`
aufruft, ginge an der Prüfung vorbei und schickte obendrein den Default-UA
(`Python-urllib`, `python-requests`).

Erlaubt sind direkte Aufrufe nur an Stellen, die keine Portale abrufen (eigene
Dienste und Bucket, bezahlte APIs, Alarmwege), und jede trägt ihren Grund im
Code:

- je Zeile: `...  # http-konvention: <Grund>`
- je Funktion: derselbe Kommentar auf der `def`-Zeile; er gilt für den
  ganzen Rumpf der Funktion.

Geprüft werden alle Python-Dateien im Repo (Pipeline,
`tests/`, `.claude/`, `frontend/scripts/`), ohne `node_modules` und
`tests/fixtures`. Testmodule (`test_*.py`, `conftest.py`) bleiben außen vor:
sie bauen Fake-Transporte und gehen nie ins Netz (conftest.py).
"""
import ast
import http.server
import re
import threading
from pathlib import Path

import pytest

import robots_txt

ROOT = Path(__file__).resolve().parent.parent

_AUSGESCHLOSSEN = ("node_modules", ".git", "__pycache__", ".venv", "venv",
                   "_local_out", ".abo-daten", ".next")
_AUSGESCHLOSSEN_PFADE = ("pipeline/tests/fixtures/",)

_DIREKT = re.compile(
    r"\brequests\.(get|post|put|head|patch|delete|request|Session|session)\s*\("
    r"|\bfrom\s+requests\s+import\b"
    r"|\burlopen\b"
    r"|\bbuild_opener\b"
    r"|\bhttp\.client\b"
    r"|\burllib3\b"
    r"|\bcurl_cffi\b"
    r"|\bhttpx\b"
    r"|\baiohttp\b")

_MARKE = re.compile(r"#\s*http-konvention:\s*\S")


def _dateien():
    for pfad in sorted(ROOT.rglob("*.py")):
        rel = pfad.relative_to(ROOT).as_posix()
        teile = rel.split("/")
        if any(t in _AUSGESCHLOSSEN for t in teile[:-1]):
            continue
        if any(rel.startswith(p) for p in _AUSGESCHLOSSEN_PFADE):
            continue
        if teile[-1].startswith("test_") or teile[-1] == "conftest.py":
            continue
        yield rel, pfad.read_text(encoding="utf-8")


def _ausgenommene_zeilen(text: str) -> set:
    """Zeilennummern mit Marke, plus der ganze Rumpf markierter Funktionen."""
    zeilen = text.splitlines()
    frei = {nr for nr, z in enumerate(zeilen, 1) if _MARKE.search(z)}
    try:
        baum = ast.parse(text)
    except SyntaxError:
        return frei
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kopf_ende = knoten.body[0].lineno - 1 if knoten.body else knoten.lineno
            if any(nr in frei for nr in range(knoten.lineno, max(kopf_ende, knoten.lineno) + 1)):
                frei.update(range(knoten.lineno, (knoten.end_lineno or knoten.lineno) + 1))
    return frei


def verstoesse_in(text: str, name: str = "x.py") -> list:
    frei = _ausgenommene_zeilen(text)
    out = []
    for nr, zeile in enumerate(text.splitlines(), 1):
        if nr in frei:
            continue
        code = zeile.split("#", 1)[0]
        if _DIREKT.search(code):
            out.append(f"{name}:{nr}: {zeile.strip()}")
    return out


def test_kein_modul_ruft_am_wachter_vorbei_ab():
    verstoesse = []
    for name, text in _dateien():
        verstoesse += verstoesse_in(text, name)
    assert not verstoesse, (
        "Direkter HTTP-Abruf ohne robots.txt-Prüfung, bitte make_session() bzw. "
        "dokument_abruf.laden() nutzen oder die Stelle mit "
        "`# http-konvention: <Grund>` begründen:\n" + "\n".join(verstoesse))


def test_scan_erfasst_auch_nebenordner():
    namen = {name for name, _ in _dateien()}
    assert "pipeline/scrape_vorlagen.py" in namen
    assert any(n.startswith("pipeline/tests/") for n in namen)
    assert not any("node_modules" in n or n.startswith("pipeline/tests/fixtures/") for n in namen)


@pytest.mark.parametrize("code", [
    "r = requests.get(url)",
    "s = requests.session()",
    "from requests import get",
    "import http.client",
    "import urllib3",
    "opener = urllib.request.build_opener()",
    "from urllib.request import urlopen",
    "with urllib.request.urlopen(url) as r:",
])
def test_regex_erkennt_jeden_abrufweg(code):
    assert verstoesse_in(code)


def test_ausnahme_gilt_je_zeile_nicht_je_datei():
    text = ("a = requests.get(x)  # http-konvention: eigener Bucket\n"
            "b = requests.get(y)\n")
    assert verstoesse_in(text) == ["x.py:2: b = requests.get(y)"]


def test_ausnahme_braucht_einen_grund():
    assert verstoesse_in("a = requests.get(x)  # http-konvention:\n")


def test_ausnahme_je_funktion_gilt_nur_fuer_ihren_rumpf():
    text = ("def bucket(url):  # http-konvention: eigener Bucket\n"
            "    with urllib.request.urlopen(url) as r:\n"
            "        return r.read()\n"
            "\n"
            "def portal(url):\n"
            "    return requests.get(url)\n")
    assert verstoesse_in(text) == ["x.py:6: return requests.get(url)"]


def test_kein_browser_user_agent():
    """Ein Bot, der robots.txt als RatsMonitorBot liest und als Chrome abruft,
    wäre inkonsistent."""
    treffer = [name for name, text in _dateien() if "Mozilla/5.0" in text]
    assert not treffer, treffer


# ---------------------------------------------------------------------------
# Was wirklich rausgeht: jeder Portal-Abrufweg trägt RatsMonitorBot, nie den
# Default-UA einer Bibliothek (Python-urllib, python-requests).
# ---------------------------------------------------------------------------
_ECHTES_HOLEN = robots_txt._holen


@pytest.fixture
def portal(monkeypatch):
    """Ein lokaler HTTP-Server als Portal; er merkt sich die User-Agents."""
    gesehen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            gesehen.append(self.headers.get("User-Agent"))
            body = b"User-agent: *\nAllow: /\n" if self.path == "/robots.txt" else b"%PDF-1.4"
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    import dokument_abruf
    monkeypatch.setattr(dokument_abruf, "_LOKAL", threading.local())
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", gesehen
    finally:
        server.shutdown()
        server.server_close()


def test_portal_abrufe_tragen_den_ehrlichen_user_agent(portal):
    basis, gesehen = portal
    import build_fulltext_db, build_markup, ocr_backfill, scrape_vorlagen
    scrape_vorlagen.make_session(captcha_alarm=False).get(basis + "/vo0050.php", timeout=5)
    assert build_fulltext_db._download(basis + "/a.pdf") == b"%PDF-1.4"
    assert build_markup._download(basis + "/b.pdf") == b"%PDF-1.4"
    assert ocr_backfill._download(basis + "/c.pdf") == b"%PDF-1.4"
    assert _ECHTES_HOLEN(basis + "/robots.txt")[0] == 200
    assert len(gesehen) == 5
    falsch = [ua for ua in gesehen if ua != robots_txt.USER_AGENT]
    assert not falsch, f"Default- oder fremder User-Agent beim Portal-Abruf: {falsch}"
