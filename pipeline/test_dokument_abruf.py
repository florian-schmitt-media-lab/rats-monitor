"""Tests für dokument_abruf: Dokument-Downloads aus dem eigenen Bucket oder,
im Rückfall, vom Portal über die bewachte Session.

Fehlt ein PDF im Bucket, zeigt die Dokument-URL aufs Portal. Dieser Abruf muss
denselben Regeln folgen wie jeder Adapter-Abruf: ehrlicher User-Agent,
robots.txt vor dem Senden, auch für jedes Redirect-Ziel. Kein Test geht ins
Netz: der Transport ist ein Fake-Adapter auf der echten `make_session`.
"""
import threading

import pytest
import requests
from requests.adapters import BaseAdapter

import dokument_abruf as D
import robots_txt as R
import s3util
import scrape_vorlagen

BUCKET = s3util.PUBLIC_BASE.rstrip("/")


class _Roh:
    """Body-Strom, der mitschreibt, ob gelesen wurde."""

    def __init__(self, body: bytes):
        self.body = body
        self.gelesen = 0

    def read(self, n=-1, **kw):
        if self.gelesen >= len(self.body):
            return b""
        stueck = self.body[self.gelesen:] if n is None or n < 0 \
            else self.body[self.gelesen:self.gelesen + n]
        self.gelesen += len(stueck)
        return stueck

    def close(self):
        pass


class _Transport(BaseAdapter):
    """Je URL (status, kopf, body); zählt Sendungen samt User-Agent."""

    def __init__(self, antworten=None):
        super().__init__()
        self.antworten = antworten or {}
        self.gesendet = []
        self.roh = {}

    def send(self, request, **kw):
        self.gesendet.append((request.url, request.headers.get("User-Agent")))
        status, kopf, body = self.antworten.get(request.url, (200, {}, b"%PDF-1.4"))
        r = requests.Response()
        r.status_code = status
        r.headers.update(kopf)
        r.raw = self.roh[request.url] = _Roh(body)
        r.url = request.url
        r.request = request
        r.connection = self
        return r

    def close(self):
        pass


@pytest.fixture
def netz(monkeypatch):
    """Portal-Sessions kommen aus der echten make_session, nur der Transport
    ist ersetzt; die Bucket-Session ebenso."""
    portal, bucket = _Transport(), _Transport()
    erzeugt = []
    echt = scrape_vorlagen.make_session

    def make_session(**kw):
        s = echt(**kw)
        s.mount("https://", portal)
        s.mount("http://", portal)
        erzeugt.append(kw)
        return s

    echte_bucket_session = D._bucket_session

    def bucket_session():
        s = echte_bucket_session()
        s.mount("https://", bucket)
        s.mount("http://", bucket)
        return s

    monkeypatch.setattr(scrape_vorlagen, "make_session", make_session)
    monkeypatch.setattr(D, "_bucket_session", bucket_session)
    monkeypatch.setattr(D, "_LOKAL", threading.local())
    R.zuruecksetzen()
    yield portal, bucket, erzeugt
    R.zuruecksetzen()


def _robots(monkeypatch, antworten):
    def holen(url):
        return antworten.get(url.split("/")[2], (404, ""))
    monkeypatch.setattr(R, "_holen", holen)


def test_portal_abruf_traegt_den_ehrlichen_user_agent(netz):
    portal, bucket, erzeugt = netz
    assert D.laden("https://portal.example/getfile.php?id=1", timeout=5) == b"%PDF-1.4"
    assert portal.gesendet == [("https://portal.example/getfile.php?id=1", R.USER_AGENT)]
    assert erzeugt, "Portal-Abruf muss über scrape_vorlagen.make_session laufen"
    assert bucket.gesendet == []


def test_portal_abruf_beachtet_die_robots_txt(netz, monkeypatch, capsys):
    portal, _, _ = netz
    _robots(monkeypatch, {"portal.example": (200, "User-agent: *\nDisallow: /\n")})
    assert D.laden("https://portal.example/getfile.php?id=1", timeout=5, kennung="ocr") is None
    assert portal.gesendet == []
    assert "[ocr] robots.txt verbietet" in capsys.readouterr().out


def test_redirect_ziel_wird_gegen_seine_robots_txt_geprueft(netz, monkeypatch):
    portal, _, _ = netz
    _robots(monkeypatch, {"zu.example": (200, "User-agent: *\nDisallow: /\n")})
    portal.antworten["https://frei.example/doc.pdf"] = (
        302, {"Location": "https://zu.example/doc.pdf"}, b"")
    assert D.laden("https://frei.example/doc.pdf", timeout=5) is None
    assert [u for u, _ in portal.gesendet] == ["https://frei.example/doc.pdf"]


def test_bucket_abruf_ohne_robots_und_ohne_redirect(netz, monkeypatch):
    portal, bucket, erzeugt = netz
    # Selbst eine Sperre für den Bucket-Host gilt nicht: das ist unser Speicher.
    _robots(monkeypatch, {BUCKET.split("/")[2]: (200, "User-agent: *\nDisallow: /\n")})
    url = f"{BUCKET}/oparla/pdf/1.pdf"
    assert D.laden(url, timeout=5) == b"%PDF-1.4"
    assert [u for u, _ in bucket.gesendet] == [url]
    assert portal.gesendet == [] and erzeugt == []
    # Ein Redirect aus dem Bucket heraus wird nicht verfolgt.
    weiter = f"{BUCKET}/x/pdf/2.pdf"
    bucket.antworten[weiter] = (302, {"Location": "https://portal.example/a.pdf"}, b"")
    assert D.laden(weiter, timeout=5) is None
    assert portal.gesendet == []


def test_fehlerstatus_heisst_none(netz):
    portal, _, _ = netz
    portal.antworten["https://portal.example/weg.pdf"] = (404, {}, b"nicht da")
    assert D.laden("https://portal.example/weg.pdf", timeout=5) is None


def test_leere_url_heisst_none(netz):
    assert D.laden("", timeout=5) is None
    assert D.laden(None, timeout=5) is None


def test_grenze_greift_vor_dem_lesen(netz):
    portal, _, _ = netz
    url = "https://portal.example/karte.pdf"
    portal.antworten[url] = (200, {"Content-Length": "46305445"}, b"x" * 100)
    assert D.laden(url, timeout=5, max_bytes=40_000_000) is D.ZU_GROSS
    assert portal.roh[url].gelesen == 0


def test_grenze_ohne_laengenangabe_prueft_die_gelesene_groesse(netz, monkeypatch):
    portal, _, _ = netz
    monkeypatch.setattr(D, "_STUECK", 500)
    url = "https://portal.example/karte.pdf"
    portal.antworten[url] = (200, {}, b"x" * 2_000)
    assert D.laden(url, timeout=5, max_bytes=1_000) is D.ZU_GROSS
    assert portal.roh[url].gelesen < 2_000
    assert D.laden(url, timeout=5, max_bytes=5_000) == b"x" * 2_000


def test_eine_session_je_thread(netz):
    _, _, erzeugt = netz
    D.laden("https://portal.example/a.pdf", timeout=5)
    D.laden("https://portal.example/b.pdf", timeout=5)
    assert len(erzeugt) == 1
    t = threading.Thread(target=D.laden, args=("https://portal.example/c.pdf",),
                         kwargs={"timeout": 5})
    t.start()
    t.join()
    assert len(erzeugt) == 2


def test_downloader_der_jobs_laufen_ueber_dokument_abruf(monkeypatch):
    """Die drei Rückfall-Downloader der Jobs reichen URL und Grenze durch."""
    import build_fulltext_db, build_markup, ocr_backfill
    aufrufe = []

    def laden(url, **kw):
        aufrufe.append((url, kw))
        return b"%PDF"
    monkeypatch.setattr(D, "laden", laden)
    assert build_fulltext_db._download("https://portal.example/a.pdf") == b"%PDF"
    assert build_markup._download("https://portal.example/b.pdf") == b"%PDF"
    assert ocr_backfill._download("https://portal.example/c.pdf") == b"%PDF"
    assert [u for u, _ in aufrufe] == ["https://portal.example/a.pdf",
                                       "https://portal.example/b.pdf",
                                       "https://portal.example/c.pdf"]
    assert aufrufe[2][1]["max_bytes"] == ocr_backfill.DOCAI_MAX_BYTES
    assert ocr_backfill.ZU_GROSS is D.ZU_GROSS
