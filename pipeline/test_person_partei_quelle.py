"""Ins Feld `partei` gehoert nur, was eine Partei ist.

Am Live-Index nachgemessen: `personen.partei` ist in Wahrheit die Spalte
**"Herkunft"** der Musterstaedter Kiosk-Seite, und die traegt alles Moegliche —
Dutzende distinkte Werte, davon eine Minderheit Parteien. Der haeufigste Wert
(eine Ratsgruppe wie "Gruppe Grüne/SPD/Linke") ist eine GRUPPE, und dahinter stehen Beiraete,
Kirchen, Gewerkschaften, Verwaltungsfunktionen und Schulvertretungen. Ein Chip
"(Seniorenbeirat)" hinter einem Namen ist genau die Sorte sichtbar falscher
Anzeige, die die Redaktion gemeldet hat — nur eine Stufe subtiler.

Repariert wird an der QUELLE (Adapter), damit Mandatstraegerliste und
Gremien-Popover dieselbe Wahrheit erben; die Anzeige entscheidet nichts.

Der Vergleichsschluessel ist normalisiert (vier Gruene- und drei
Parteilos-Schreibweisen sind dasselbe), angezeigt wird eine saubere
Vorzugsschreibweise — dasselbe Muster wie bei den Fraktionen.
"""
import adapter_oparl as O
import person_merge as PM
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, O)


# --- reine Regel ----------------------------------------------------------

def test_echte_parteien_kommen_durch():
    for wert in ("CDU", "SPD", "FDP", "AfD", "BSW", "UWG", "Die Linke"):
        assert PM.normalisiere_partei(wert) == wert, wert


def test_schreibvarianten_werden_zusammengefuehrt():
    for wert in ("Bündnis 90/Die Grünen", "Bündnis90/Die Grünen",
                 "Bündnis 90/DIE GRÜNEN", "B` 90/Die Grünen",
                 "Bündnis 90 / Die Grünen"):
        assert PM.normalisiere_partei(wert) == "Bündnis 90/Die Grünen", wert
    for wert in ("Parteilos", "parteilos", "Partei los"):
        assert PM.normalisiere_partei(wert) == "parteilos", wert


def test_gruppen_und_fraktionen_sind_keine_parteien():
    assert PM.normalisiere_partei("Gruppe Grüne/SPD/Linke") is None
    assert PM.normalisiere_partei("Gruppe FDP/Freie Wähler") is None
    assert PM.normalisiere_partei("CDU-Fraktion") is None


def test_beiraete_verbaende_und_funktionen_fallen_raus():
    for wert in ("Migrationsbeirat", "Inklusionsforum", "Seniorenbeirat",
                 "Behindertenbeirat", "Vertretung Jugendparlament", "Stadtrat",
                 "Erster Stadtrat", "Stadträtin", "Städtischer Bauhof",
                 "Eigenbetrieb Gebäudewirtschaft", "ver.di",
                 "Katholische Kirche", "Evangelische Kirche", "Stadtbrandmeister",
                 "Amtsgericht Musterstadt", "Richter am Landgericht a. D.",
                 "Freie Wohlfahrtspflege", "Vermessungstechnischer Verwaltungsdienst",
                 "Lehrkraft berufsbildende Schulen", "Sachverständige/r Grundstücke",
                 "Erzieher aus einer Kindertagesstätte", "Naturschutzbeauftragter",
                 "Verkehrsverein Musterstadt", "Stadtsportbund",
                 "Vertretung Erziehungsberechtigte"):
        assert PM.normalisiere_partei(wert) is None, wert


def test_waehlergemeinschaften_bleiben_erlaubt():
    """Eine Ortsliste ist keine Bundespartei, aber sehr wohl gemeint."""
    assert PM.normalisiere_partei("Wählergemeinschaft Bohmte") == "Wählergemeinschaft Bohmte"
    assert PM.normalisiere_partei("Freie Wähler") == "Freie Wähler"
    assert PM.normalisiere_partei("WGO") == "WGO"          # Kuerzel, wie UWG/BSW


def test_leere_werte():
    assert PM.normalisiere_partei("") is None
    assert PM.normalisiere_partei(None) is None


# --- am Adapter (Musterstaedter Kiosk-Seite) --------------------------------

def _kiosk(zeilen):
    trs = "".join(
        f"<tr><td>{g}</td><td>{rolle}</td><td>{h}</td><td>{bis}</td></tr>"
        for g, rolle, h, bis in zeilen)
    return f"""<html><body><table>
      <tr class="headers"><th>Gremium</th><th>Art der Mitarbeit</th>
      <th>Herkunft</th><th>bis</th></tr>{trs}</table></body></html>"""


def test_beirats_herkunft_wird_nicht_zur_partei():
    html = _kiosk([("Migrationsbeirat", "Mitglied", "Migrationsbeirat", ""),
                   ("Rat", "Mitglied", "Migrationsbeirat", "")])
    assert O.parse_kiosk_person(html, "http://x/")["partei"] is None


def test_gruppe_wird_nicht_zur_partei():
    html = _kiosk([("Rat", "Ratsmitglied", "Gruppe Grüne/SPD/Linke", ""),
                   ("Bauausschuss", "Mitglied", "Gruppe Grüne/SPD/Linke", "")])
    assert O.parse_kiosk_person(html, "http://x/")["partei"] is None


def test_partei_gewinnt_gegen_die_nicht_partei_daneben():
    """Auch wenn die Nicht-Partei haeufiger vorkommt — gezaehlt werden nur Parteien."""
    html = _kiosk([("Seniorenbeirat", "Mitglied", "Seniorenbeirat", ""),
                   ("Rat", "Ratsmitglied", "Seniorenbeirat", ""),
                   ("Bauausschuss", "Mitglied", "AfD", "")])
    assert O.parse_kiosk_person(html, "http://x/")["partei"] == "AfD"


def test_varianten_zaehlen_als_eine_partei():
    html = _kiosk([("Rat", "Ratsmitglied", "Bündnis90/Die Grünen", ""),
                   ("Bauausschuss", "Mitglied", "B` 90/Die Grünen", ""),
                   ("Sportausschuss", "Mitglied", "CDU", "")])
    assert O.parse_kiosk_person(html, "http://x/")["partei"] == "Bündnis 90/Die Grünen"

