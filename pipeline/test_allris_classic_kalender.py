"""ALLRIS classic: Kalender-Export, Hinweisseiten und Sitzungsstatus.

Drei Seams, sonst nichts:
1. reine Parser gegen eingefrorene Seiten (tests/fixtures/allris_<slug>_<maske>.*),
2. die Netz-Shells (list_sitzungen, fetch) über eine Stub-Session,
3. der Kommune-Split, der ohne `kommune_namen` nichts tun darf.

Die Test-Portale (tests/portal_cfgs.py) holen ihre Sitzungen aus dem
vCalendar-Export der portaleigenen Kalendermaske statt aus der si018-Übersicht.
"""
import os
from datetime import date

import pytest

import adapter_allris as AL
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, AL)

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _roh(name) -> bytes:
    with open(os.path.join(FIX, name), "rb") as f:
        return f.read()


class _Resp:
    def __init__(self, content: bytes, status=200):
        self.content, self.status_code, self.encoding = content, status, None
        self.headers = {}

    @property
    def text(self):
        return self.content.decode(self.encoding or "utf-8")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _Session:
    """Antwortet je URL-Bruchstück mit einer Fixture; merkt sich jede URL."""

    def __init__(self, routen: dict):
        self.routen, self.urls = routen, []

    def get(self, url, timeout=None, **k):
        self.urls.append(url)
        for teil, inhalt in self.routen.items():
            if teil in url:
                return _Resp(inhalt)
        return _Resp(b"not found", status=404)


@pytest.fixture(autouse=True)
def _ohne_pause(monkeypatch):
    monkeypatch.setattr(AL.time, "sleep", lambda *a, **k: None)


# ---------------------------------------------------------------------------
# Sitzungen aus dem vCalendar-Export (sitzungen_quelle "ics")
# ---------------------------------------------------------------------------


def test_export_ohne_vcalendar_ist_ein_fehler_kein_leerer_kalender():
    """Eine umgebaute Maske liefert HTML mit Status 200. Still als „0 Sitzungen"
    durchgereicht, fiele der ganze Vorlagen-Pass leer aus, ohne dass der
    Deadman es merkt."""
    cfg = PC.cfg("allrisa")
    s = _Session({"si010_r.asp": b"<html><body>Kalender</body></html>"})

    with pytest.raises(RuntimeError, match="kein vCalendar"):
        AL.list_sitzungen(s, cfg, date(2025, 9, 1), date(2026, 9, 30))


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------
def _txt(name) -> str:
    return _roh(name).decode("utf-8")


# ---------------------------------------------------------------------------
# Kommune-Split: ohne `kommune_namen` keine Kommune
# ---------------------------------------------------------------------------


def test_lkos_fetch_setzt_keine_kommune(monkeypatch):
    """Ohne `kommune_namen` bleibt der Listing-Wert unangetastet (lkos wie bisher)."""
    cfg = AL.CITIES["lkos"]
    s = _Session({"vo020_r.asp": _roh("allris_lkos_vo020.html")})
    monkeypatch.setattr(AL.s3util, "object_exists", lambda *a, **k: 1)

    res = AL.fetch(s, object(), cfg, {"source_id": "1", "detail_url": cfg["base"] + "vo020_r.asp?VOLFDNR=1"})

    assert res["ok"] and "kommune" not in res


# ---------------------------------------------------------------------------
# Hinweisseiten und Sitzungsstatus
# ---------------------------------------------------------------------------
def test_hinweisseite_ist_keine_person():
    """„Bürgerinformationssystem - Keine Information verfügbar" trägt denselben
    Rahmen (#risname h1) wie eine Personenseite des älteren Layouts, ist aber
    keine: der Titel darf nicht zum Personennamen werden."""
    d = AL.parse_person_detail(_txt("allris_to010_kuenftig.html"), AL.CITIES["lkos"]["base"])

    assert d["name"] is None and d["mitgliedschaften"] == []


@pytest.mark.parametrize("fixture,base_slug", [
    ("allris_to010_kreistag_nichtoeff.html", "lkos"),
])
def test_gemischter_status_ist_oeffentlich(fixture, base_slug):
    """„öffentlich/nichtöffentlich" ist der Normalfall jeder Ratssitzung: es gibt
    einen öffentlichen Teil. Als 0 gelesen stünde im Frontend „Nichtöffentliche
    Sitzung". Gleiche Regel wie bei SessionNet: was mit „öffentlich" beginnt, ist
    öffentlich."""
    t = AL.parse_tagesordnung(_txt(fixture), AL.CITIES[base_slug]["base"])

    assert t["oeffentlich"] == 1


# ---------------------------------------------------------------------------
# Zeitzonen im Kalender-Export
# ---------------------------------------------------------------------------


def test_dtstart_ohne_z_ist_schon_ortszeit():
    """Nur `…Z` ist UTC. Eine Form mit TZID (oder ohne Zonenangabe) ist bereits
    Ortszeit — als UTC gelesen stünde die Sitzung zwei Stunden zu spät im Index
    und eine Abendsitzung am Folgetag."""
    ics = (b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:ALLRIS-Sitzung-1\r\n"
           b"DTSTART;TZID=Europe/Berlin:20260813T230000\r\nSUMMARY:Rat\r\nEND:VEVENT\r\n"
           b"BEGIN:VEVENT\r\nUID:ALLRIS-Sitzung-2\r\n"
           b"DTSTART:20260813T140000Z\r\nSUMMARY:Rat\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")

    a, b = AL.parse_kalender_ics(ics, "https://x/bi/")

    assert (a["sitzungsdatum"], a["uhrzeit"]) == ("2026-08-13", "23:00")
    assert (b["sitzungsdatum"], b["uhrzeit"]) == ("2026-08-13", "16:00")
