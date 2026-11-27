"""Städteportale auf ALLRIS net und ALLRIS classic.

Rosenhagen, Eschental und Birkenhain auf ALLRIS net, Kirschfeld auf ALLRIS classic
(wie Lindenfeld: `_r`-Masken, kein si018, Sitzungen aus dem ICS-Export),
dazu Uetersen auf more! rubin. Kein Netz.
"""
import re

import pytest

import adapter_allris as AL
import adapter_allrisnet as AN
import adapter_gremieninfo as GI
import build_summaries as bs
import summary_prompt as sp
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, AL, AN)

PORTALE = {
    "allrisneth": (AN, "Stadt Rosenhagen", "https://allrisnet-h.example.org/public/"),
    "allrisneti": (AN, "Stadt Eschental", "https://allrisnet-i.example.org/public/"),
    "allrisnetj": (AN, "Stadt Birkenhain", "https://allrisnet-j.example.org/public/"),
    "allrisd": (AL, "Stadt Kirschfeld", "https://allris-d.example.org/bi/"),
    "uetersen": (GI, "Stadt Uetersen", "https://ratsinfo.uetersen.de/"),
}


def test_kirschfeld_holt_die_sitzungen_aus_dem_ics_export():
    # si018_r antwortet nicht, si010_r trägt den vCalendar-Export.
    cfg = PC.cfg("allrisd")
    assert cfg["sitzungen_quelle"] == "ics" and cfg["kalender_maske"] == "si010_r"
    assert "maske_suffix" not in cfg  # Default „_r"


def test_birkenhain_beiratsvorlage_ist_eine_vorlage():
    """Birkenhain: „Vorlage_KJB" (Kinder- und Jugendbeirat: Abstimmung,
    Sachstandsbericht, Wahl) — gemischt, also die allgemeine Art.
    Sie hat im Open-Source-Stand keinen Prompt (summary_prompt, über PROMPTS)."""
    from adapter_session import normalize_art
    assert normalize_art("Vorlage_KJB") == "Vorlage"
    assert sp.prompt_for({"vorlagenart": "Vorlage"}) is None


# ---------------------------------------------------------------------------
# ALLRIS net: Sperrseite bei zu vielen Zugriffen
# ---------------------------------------------------------------------------
class _Antwort:
    def __init__(self, text):
        self.text, self.status_code, self.history, self.url = text, 200, [], ""
        self.encoding = "utf-8"

    def raise_for_status(self):
        pass


class _Sitzung:
    def __init__(self, text):
        self._text = text

    def get(self, url, **kw):
        return _Antwort(self._text)


def test_gewoehnliche_seite_ohne_timer_bleibt_leer():
    s = _Sitzung("<html><body><div id='mainContent'>keine Treffer</div></body></html>")
    assert AN._uebersicht(s, PC.cfg("allrisneth"), "vo040", "BEGINN=1&ENDE=2") == ""


# ---------------------------------------------------------------------------
# ALLRIS net: Takt je Portal
# ---------------------------------------------------------------------------
class _Uhr:
    def __init__(self):
        self.jetzt, self.geschlafen = 1000.0, []

    def monotonic(self):
        return self.jetzt

    def sleep(self, s):
        self.geschlafen.append(s)
        self.jetzt += s


def _mit_uhr(monkeypatch):
    uhr = _Uhr()
    monkeypatch.setattr(AN.time, "monotonic", uhr.monotonic)
    monkeypatch.setattr(AN.time, "sleep", uhr.sleep)
    monkeypatch.setattr(AN, "_TAKT", {})
    return uhr


def test_birkenhain_haelt_einen_mindestabstand_zwischen_abrufen(monkeypatch):
    """Ein Portal mit `min_abstand` bekommt seine Abrufe gleichmäßig verteilt.
    Der Abstand gilt je Portal über alle Worker hinweg, nicht je Thread."""
    uhr = _mit_uhr(monkeypatch)
    cfg = PC.cfg("allrisnetj")
    abstand = cfg["min_abstand"]
    s = _Sitzung("<html><body>ok</body></html>")
    for _ in range(3):
        AN._seite(s, cfg, "vo020?VOLFDNR=1")
    assert uhr.geschlafen == [abstand, abstand]


def test_portal_ohne_takt_wartet_nicht(monkeypatch):
    uhr = _mit_uhr(monkeypatch)
    s = _Sitzung("<html><body>ok</body></html>")
    for _ in range(3):
        AN._seite(s, PC.cfg("allrisneth"), "vo020?VOLFDNR=1")
    assert uhr.geschlafen == []


def test_kirschfelds_anlagen_vorlage_ist_ein_bericht():
    """Kirschfeld: „VO nur Anlage (ö)" trägt Berichtskataloge (Haushalts-
    und Finanzdaten) — ohne Mapping bekämen sie nie eine
    Zusammenfassung. Im Open-Source-Stand hat „Bericht" keinen Prompt."""
    from adapter_session import normalize_art
    assert normalize_art("VO nur Anlage (ö)") == "Bericht"
    assert sp.prompt_for({"vorlagenart": "Bericht"}) is None


@pytest.mark.parametrize("zeile", [
    "Sitzung des Kreisausschusses",
    "öffentliche Sitzung des Ausschusses für Bauen und Feuerwehr",
    "öffentliche/nichtöffentliche Sitzung der Ratsversammlung der Stadt Kirschfeld",
    "nichtöffentliche Sitzung des Hauptausschusses",
])
def test_terminzeilen_werden_erkannt(zeile):
    assert AL.IST_SITZUNGSZEILE.match(zeile)


def test_ein_gremiumsname_ist_keine_terminzeile():
    assert not AL.IST_SITZUNGSZEILE.match("Ratsversammlung der Stadt Kirschfeld")
    assert not AL.IST_SITZUNGSZEILE.match("Ausschuss für Stadtentwicklung und Umwelt")
