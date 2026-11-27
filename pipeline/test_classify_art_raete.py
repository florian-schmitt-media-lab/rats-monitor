"""Wie heißt der Rat? Gefunden vom Abdeckungs-Wächter am 2026-09-29.

Ohne Gremium der Art „Rat“ fehlt einer Kommune jedes Amt, das
`amt_zu_gremium` an den Rat hängt, und die Fraktionsquote ist nicht messbar.
Und umgekehrt: was „fraktion“ oder „gruppe“ nur im Wort trägt, ist noch
keine Fraktion.
"""
import pytest

from scrape_stammdaten import classify_art


@pytest.mark.parametrize("name", [
    "Stadtverordneten-Kollegium",
    "Stadtverordnetenkollegium der Stadt Musterhafen",
    "Rat Gemeinde Bohmte",                             # Bohmte (SessionNet)
    "Hörnum, Gemeindevertretung",                      # Amt Sylt (rubin)
    "Kampen Gemeindevertretung",
])
def test_das_ist_der_rat(name):
    assert classify_art(name) == "Rat"


@pytest.mark.parametrize("name, art", [
    ("Hauptausschuss der Stadtverordnetenkollegiums", "Ausschuss"),
    ("Ratsversammlung der Stadt Fliederstedt", "Rat"),
    ("Rathausausschuss", "Ausschuss"),
    ("Hauptausschuss Gemeindevertretung Kampen", "Ausschuss"),
])
def test_nachbarn_des_rats_bleiben_was_sie_sind(name, art):
    assert classify_art(name) == art


@pytest.mark.parametrize("name", [
    "Interfraktionelle Sitzung der Kreistagsmitglieder",       # ein Kreistag
    "Wenningstedt-Braderup übergreifende Fraktionssitzung",    # Amt Sylt
    "Arbeitsgruppe Feuerwehrhaus",
    "Lenkungsgruppe für die Bildung und Begleitung eines insularen Amtes",  # Sylt
    "Steuerungsgruppe Klimaschutz",
    "Projektgruppe Ortskern",
])
def test_das_ist_keine_fraktion(name):
    assert classify_art(name) != "Fraktion/Gruppe"


@pytest.mark.parametrize("name", [
    "CDU-Fraktion", "Die PARTEIFRAKTION", "Stadtratsgruppe", "Bürgergruppe CDU-FWG",
    "Wählergruppe", "Gruppe SPD/GRÜNE/FDP/LINKE", "GRÜNE/FDP/UWG-Gruppe",
])
def test_fraktionen_und_gruppen_bleiben(name):
    assert classify_art(name) == "Fraktion/Gruppe"


def test_umlaufverfahren_ist_kein_zweiter_rat():
    """Manche RIS führen den Umlaufbeschluss als eigenes Gremium („Umlauf
    Stadtrat", „Umlauf Samtgemeinderat"). Das ist ein Verfahren
    desselben Rates, keine zweite Volksvertretung: die Räte-Liste der
    Mandatsträger-Seite zeigte sonst je Kommune zwei Räte."""
    from scrape_stammdaten import classify_art
    assert classify_art("Umlauf Stadtrat") == "Sonstige"
    assert classify_art("Umlauf Samtgemeinderat") == "Sonstige"
    assert classify_art("Stadtrat") == "Rat"
    assert classify_art("Samtgemeinderat") == "Rat"


def test_gemeinderat_mitten_im_namen_ist_kein_rat():
    """„Partnerschaft - Jugend Gemeinderat" ist ein Arbeitskreis, kein Rat. Der Rat steht vorn im Namen."""
    from scrape_stammdaten import classify_art
    assert classify_art("Partnerschaft - Jugend Gemeinderat") == "Sonstige"
    assert classify_art("Gemeinderat Hilter") == "Rat"


@pytest.mark.parametrize("name", [
    "Gemeindeversammlung",
    "Gemeindeversammlung Quendelau",
    "Gemeindeversammlung der Gemeinde Heidebüll",
    "Kleinmoor Gemeindeversammlung",
])
def test_gemeindeversammlung_ist_der_rat(name):
    """In Gemeinden Schleswig-Holsteins bis 70 Einwohner tritt die
    Gemeindeversammlung an die Stelle der Gemeindevertretung (§ 54 GO SH):
    sie IST das Hauptorgan. Als „Sonstige" fehlten diese Gemeinden in der
    Räte-Liste der Mandatsträger-Seite, und ihr Bürgermeister hing an keinem
    Rat."""
    assert classify_art(name) == "Rat"


@pytest.mark.parametrize("name", [
    "Einwohnerversammlung", "Gesellschafterversammlung Marketing Musterstadt GmbH",
    "Zweckverbandsversammlung Sparkasse Musterstadt", "Hauptausschuss der Gemeindeversammlung",
])
def test_andere_versammlungen_sind_kein_rat(name):
    assert classify_art(name) != "Rat"
