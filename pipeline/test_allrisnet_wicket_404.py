"""Wicket raeumt seine Ressourcen-URLs ab — der zweite Anlauf muss rendern.

Bei einem langen Lauf scheitert ein Teil der Sitzungsdokumente mit 404, obwohl derselbe Link unmittelbar nach
dem Aufruf der Sitzungsseite ein PDF liefert. `list_sitzungsdokumente` liest
erst alle 200 Sitzungen; die zuerst gelesenen sind dann laengst aus Wickets
session-eigener Ressourcen-Karte gefallen.
"""
import adapter_allrisnet as AN


class _Antwort:
    def __init__(self, status, body=b""):
        self.status_code, self.content = status, body
        self.headers = {"content-type": "application/pdf" if status == 200 else "text/html"}


class _Session:
    """Liefert das PDF erst, NACHDEM die Sitzungsseite abgerufen wurde."""

    def __init__(self):
        self.gerendert = False
        self.aufrufe = []

    def get(self, url, timeout=None):
        self.aufrufe.append(url)
        if "to010" in url:
            self.gerendert = True
            return _Antwort(200, b"<html>")
        return _Antwort(200, b"%PDF-1.4 ...") if self.gerendert else _Antwort(404)


CFG = {"slug": "allrisneta", "base": "https://x/public/"}
SITZUNG = {"source_id": "926", "detail_url": "https://x/public/to010?SILFDNR=926"}
DOC = {"pdf_url": "./wicket/resource/org.apache.wicket.Application/doc143916.pdf"}


def test_nach_404_wird_die_sitzungsseite_neu_gerendert(monkeypatch):
    monkeypatch.setattr(AN, "PDF_PAUSE", 0)
    s = _Session()
    r = AN._hole_pdf(s, CFG, SITZUNG, DOC)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert any("to010" in u for u in s.aufrufe), "Sitzungsseite nicht neu gerendert"
    assert len(s.aufrufe) == 3, "erwartet: PDF (404), Sitzungsseite, PDF"


def test_ohne_404_bleibt_es_bei_EINEM_abruf(monkeypatch):
    """Der Normalfall darf nicht teurer werden — 214 von 384 gingen sofort."""
    monkeypatch.setattr(AN, "PDF_PAUSE", 0)
    s = _Session()
    s.gerendert = True
    AN._hole_pdf(s, CFG, SITZUNG, DOC)
    assert len(s.aufrufe) == 1


def test_ohne_detail_url_wird_die_to010_url_gebaut(monkeypatch):
    monkeypatch.setattr(AN, "PDF_PAUSE", 0)
    s = _Session()
    AN._hole_pdf(s, CFG, {"source_id": "926"}, DOC)
    assert "to010?SILFDNR=926" in s.aufrufe[1]


def test_ein_anderer_fehler_wird_nicht_wiederholt(monkeypatch):
    """Nur die abgeraeumte Ressource rechtfertigt den zweiten Anlauf; ein 500
    oder 403 wuerde damit nur die Quelle doppelt belasten."""
    monkeypatch.setattr(AN, "PDF_PAUSE", 0)

    class _Fehler(_Session):
        def get(self, url, timeout=None):
            self.aufrufe.append(url)
            return _Antwort(500)

    s = _Fehler()
    assert AN._hole_pdf(s, CFG, SITZUNG, DOC).status_code == 500
    assert len(s.aufrufe) == 1


def test_umleitung_auf_noauth_wird_wie_404_behandelt(monkeypatch):
    """Die zweite Form der abgeräumten Ressource (VG Fliederstedt, 2026-09-23):
    302 auf `/public/noauth`, danach 200 mit einer HTML-Seite „Keine
    Information verfügbar". 111 von 320 Sitzungsdokumenten scheiterten so,
    alle 111 lieferten nach frischem Render von to010 ein PDF."""
    monkeypatch.setattr(AN, "PDF_PAUSE", 0)

    class _Noauth(_Session):
        def get(self, url, timeout=None):
            self.aufrufe.append(url)
            if "to010" in url:
                self.gerendert = True
                return _Antwort(200, b"<html>")
            if self.gerendert:
                return _Antwort(200, b"%PDF-1.4 ...")
            a = _Antwort(200, b"<html>Keine Information verfuegbar</html>")
            a.headers = {"content-type": "text/html;charset=UTF-8"}
            return a

    s = _Noauth()
    r = AN._hole_pdf(s, CFG, SITZUNG, DOC)
    assert r.content.startswith(b"%PDF")
    assert len(s.aufrufe) == 3
