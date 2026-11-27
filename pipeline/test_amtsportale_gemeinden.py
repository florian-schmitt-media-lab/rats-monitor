"""Amtsportale: Gemeinde-Zuordnung über Mandanten, Gremiennamen und Körperschaft.

Portale auf drei Familien:
- SessionNet: Amt Itzehoe-Land (PHP, Mandanten BLANK -> Karte), dazu zwei
  anonymisierte Testportale: Stadt Musterburg (Portal E) und Amt Probeau
  (Portal F, Mandanten mit Präfix);
- ALLRIS net: Stadt Mistelhain, Amt Rotdornau, Amt Efeuberg-Brombeerau, Amt
  Kalmusau, Amt Zirbenau (Spalte „Körperschaft");
- ALLRIS classic: Amt Erlengrund (`/bi2/`, ohne `_r`, ICS aus `si010_j`).
Kein Netz.
"""
import re

import pytest

import adapter_allris as AL
import adapter_allrisnet as AN
import adapter_session as A
import build_summaries as bs
import doktypen
import scrape_incremental as SI
import summary_prompt as sp
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, A, AL, AN)

PORTALE = {
    "sessione": (A, "Stadt Musterburg", "https://session-e.example.org/sessione/bi/"),
    "sessionf": (A, "Amt Probeau", "https://session-f.example.org/sessionf/bi/"),
    "itzehoeland": (A, "Amt Itzehoe-Land", "https://sessionnet.amt-itzehoe-land.de/bi/"),
    "allrisnetk": (AN, "Stadt Mistelhain", "https://allrisnet-k.example.org/public/"),
    "allrisnetl": (AN, "Amt Rotdornau", "https://allrisnet-l.example.org/public/"),
    "allrisnetm": (AN, "Amt Efeuberg-Brombeerau", "https://allrisnet-m.example.org/public/"),
    "allrisnetn": (AN, "Amt Kalmusau", "https://allrisnet-n.example.org/public/"),
    "allrisneto": (AN, "Amt Zirbenau", "https://allrisnet-o.example.org/public/"),
    "allrise": (AL, "Amt Erlengrund", "https://allris-e.example.org/bi2/"),
}


# ---------------------------------------------------------------------------
# SessionNet
# ---------------------------------------------------------------------------
def test_die_aemter_iterieren_ihre_mandanten_die_stadt_nicht():
    assert PC.cfg("sessionf")["mandanten_iterieren"]
    assert A.CITIES["itzehoeland"]["mandanten_iterieren"]
    assert not PC.cfg("sessione").get("mandanten_iterieren")


def test_itzehoe_land_ist_der_php_build():
    assert A.maske(A.CITIES["itzehoeland"], "do0040") == \
        "https://sessionnet.amt-itzehoe-land.de/bi/do0040.php"


@pytest.mark.parametrize("mandant, kommune", [
    # Itzehoe-Land schreibt den Mandanten BLANK (do0040 live 2026-10-01).
    ("Lohbarbek", "Gemeinde Lohbarbek"),
    ("Heiligenstedtenerkamp", "Gemeinde Heiligenstedtenerkamp"),
    ("Amt Itzehoe-Land", "Amt Itzehoe-Land"),
])
def test_itzehoe_land_loest_den_blanken_mandanten_ueber_die_karte(mandant, kommune):
    cfg = A.CITIES["itzehoeland"]
    assert doktypen.kommune_from_mandant(mandant, cfg.get("mandanten"), cfg["stadt"]) == kommune


def test_itzehoe_land_kennt_alle_zwanzig_gemeinden():
    assert len(A.CITIES["itzehoeland"]["mandanten"]) == 20


@pytest.mark.parametrize("mandant, kommune", [
    # Portal F trägt das Präfix selbst, Schulverbände fallen aufs Amt.
    ("Gemeinde Musterstedt", "Gemeinde Musterstedt"),
    ("Stadt Probeau", "Stadt Probeau"),
    ("Schulverband Beispieldorf und Umgebung", "Amt Probeau"),
])
def test_portal_f_braucht_keine_karte(mandant, kommune):
    cfg = PC.cfg("sessionf")
    assert doktypen.kommune_from_mandant(mandant, cfg.get("mandanten"), cfg["stadt"]) == kommune


# ---------------------------------------------------------------------------
# ALLRIS net: Gremiennamen aus dem Kalender und der Beratungsfolge
# ---------------------------------------------------------------------------
def _kommune(slug, gremium):
    cfg = AN.CITIES[slug]
    return AN.kommune_aus_gremien([gremium], AN.kommune_default(cfg), AN._namen(cfg),
                                  AN._amtseigen(cfg))


@pytest.mark.parametrize("slug, gremium, kommune", [
    # Rotdornau schreibt den Ort BLANK ans Ende.
    ("allrisnetl", "Gemeindevertretung Binsenrade", "Gemeinde Binsenrade"),
    ("allrisnetl", "Finanz- und Personalausschusses Sankt Distelmoor",
     "Gemeinde Sankt Distelmoor"),
    ("allrisnetl", "Gemeindevertretung Heidehude",
     "Gemeinde Heidehude"),
    ("allrisnetl", "Bauausschusses Rotdorn", "Stadt Rotdorn"),
    ("allrisnetl", "Ratsversammlung der Stadt Rotdorn", "Stadt Rotdorn"),
    ("allrisnetl", "Schulverbandsversammlung Rotdornau", "Amt Rotdornau"),
    ("allrisnetl", "Amtsausschusses des Amtes Rotdornau", "Amt Rotdornau"),
    # Kalmusau mischt „der Gemeinde X" und BLANK.
    ("allrisnetn", "Gemeindevertretung Wickenstedt", "Gemeinde Wickenstedt"),
    ("allrisnetn", "Ausschusses zur Prüfung des Jahresabschlusses Kalmus", "Stadt Kalmus"),
    ("allrisnetn", "Ratsversammlung der Stadt Kalmus", "Stadt Kalmus"),
    ("allrisnetn", "Bauhofausschusses des Amtes Kalmusau", "Amt Kalmusau"),
    # Efeuberg-Brombeerau schreibt meist „der Gemeinde X", Fraktionen BLANK.
    ("allrisnetm", "Gemeindevertretung der Gemeinde Kerbelloh", "Gemeinde Kerbelloh"),
    ("allrisnetm", "CDU-Fraktion der Gemeindevertretung Minzdorf", "Gemeinde Minzdorf"),
    ("allrisnetm", "Gemeindevertretung Efeuberg", "Gemeinde Efeuberg"),
    ("allrisnetm", "Verbandsversammlung des Schulverbandes Efeuberg", "Amt Efeuberg-Brombeerau"),
    # Mistelhain ist eine einzelne Stadt.
    ("allrisnetk", "Hauptausschusses", "Stadt Mistelhain"),
    ("allrisneto", "Gemeindevertretung der Gemeinde Haferkamp", "Gemeinde Haferkamp"),
    ("allrisneto", "Hauptausschusses des Amtes Zirbenau", "Amt Zirbenau"),
])
def test_allrisnet_gremium_findet_seine_gemeinde(slug, gremium, kommune):
    assert _kommune(slug, gremium) == kommune


def test_amt_kieferfeld_liest_die_koerperschaft_spalte():
    cfg = PC.cfg("allrisneto")
    assert AN._kommune_aus_koerperschaft("Gemeinde Lupinenbüll", cfg) == "Gemeinde Lupinenbüll"
    assert AN._kommune_aus_koerperschaft("Amt Zirbenau", cfg) == "Amt Zirbenau"


# ---------------------------------------------------------------------------
# ALLRIS classic: Amt Erlengrund
# ---------------------------------------------------------------------------
def test_erlenburg_liegt_unter_bi2_ohne_r_masken():
    cfg = PC.cfg("allrise")
    assert AL.maske(cfg, "vo020") == "https://allris-e.example.org/bi2/vo020.asp"
    assert cfg["sitzungen_quelle"] == "ics" and cfg["kalender_maske"] == "si010_j"


@pytest.mark.parametrize("gremium, kommune", [
    ("Gemeindevertretung Seggenmoor", "Gemeinde Seggenmoor"),
    ("Sitzung der Gemeindeversammlung Nesselhude", "Gemeinde Nesselhude"),
    ("Finanzausschuss der Gemeinde Erlenwiese", "Gemeinde Erlenwiese"),
    ("Gemeindevertretung Erlengrund", "Gemeinde Erlengrund"),
    ("Sitzung des Amtsausschusses Erlengrund", "Amt Erlengrund"),
    ("Sitzung der Verbandsversammlung des Schulverbandes Rainfarnfleth-Salbeikoog",
     "Amt Erlengrund"),
])
def test_erlenburg_gremium_findet_seine_gemeinde(gremium, kommune):
    assert AL.kommune_fuer_gremium(PC.cfg("allrise"), gremium) == kommune


# ---------------------------------------------------------------------------
# Vorlagenarten, Zusammenfassungen, Stundenlauf
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("roh, art", [
    ("Eigenbetrieb", "Beschlussvorlage"),        # Portal E: Wirtschaftsplan, Gebühren
    ("Vorlage zur Kenntnis", "Mitteilungsvorlage"),  # Efeuberg-Brombeerau
    ("Personalvorlage", "Beschlussvorlage"),     # Mistelhain
])
def test_neue_rohwerte_der_vorlagenart(roh, art):
    assert A.normalize_art(roh) == art
    assert sp.prompt_for({"vorlagenart": art}) is not None


# ---------------------------------------------------------------------------
# Gremienarten aus Kürzeln
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name, art", [
    # Itzehoe-Land kürzt die Gemeindevertretung ab (gr0040 live 2026-10-01).
    ("GV Bekdorf", "Rat"),
    ("Gv Hodorf", "Rat"),
    ("GV Heiligenstedtenerkamp", "Rat"),
    # Kein Kürzel am Anfang: bleibt, was es war.
    ("Strategieausschuss (wird es zukünftig nicht mehr geben) lt. GV-Sitzung vom 14.12.2017",
     "Ausschuss"),
    ("GVV Schulverband", "Sonstige"),
])
def test_gv_kuerzel_ist_die_gemeindevertretung(name, art):
    import scrape_stammdaten as SS
    assert SS.classify_art(name) == art


def test_portal_m_vorlage_ist_eine_beschlussvorlage():
    """Portal M führt alle Beschlussvorlagen unter der Sammelart „Vorlage"
    (daneben „Vorlage zur Kenntnis" für Mitteilungen). Die Pipeline führt sie als
    Beschlussvorlage, damit Beschluss-Status und Protokoll-Prompt greifen."""
    import adapter_allrisnet as AN
    hh = PC.cfg("allrisnetm")
    assert AN.vorlagenart(hh, "Vorlage", "Anlage von Termingeldern") == "Beschlussvorlage"
    assert AN.vorlagenart(hh, "Vorlage zur Kenntnis", "Bericht") == "Mitteilungsvorlage"
    assert AN.vorlagenart(hh, "Vorlage", "Änderungsantrag der SPD") == "Änderungsantrag"
    # Nur dort: anderswo bleibt die Sammelart, was sie ist.
    assert AN.vorlagenart(PC.cfg("allrisnetn"), "Vorlage", "X") == "Vorlage"
