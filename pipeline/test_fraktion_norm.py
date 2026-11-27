"""Der Anzeigeschlüssel einer Fraktion (`fraktion_norm.schluessel`).

Die Mandatsträger-Seite filtert nach Fraktion. Roh stehen im Index 784
Schreibweisen (Stand 2026-10-07): „CDU", „CDU-Fraktion", „CDU Fraktion",
„Christlich Demokratische Union", „List, CDU" … Der Filter braucht EINEN
Schlüssel je Partei, sonst stehen sieben CDU-Pillen untereinander. Die Fälle
unten sind die häufigsten echten Werte aus `data/personen-index.json`.
"""
import pytest

import fraktion_norm as FN


@pytest.mark.parametrize("roh", [
    "CDU", "CDU-Fraktion", "CDU Fraktion", "CDU Birkenhain", "CDU-Stadtratsfraktion",
    "Christlich Demokratische Union", "Christlich Demokratische Union Deutschlands",
    "List, CDU", "Hörnum, CDU - Fraktion", "CDU-Fraktion der Gemeinde Haferkamp",
    "OR CDU-Fraktion", "CDU - Ortsrat",
])
def test_cdu_schreibweisen_ergeben_cdu(roh):
    assert FN.schluessel(roh) == "CDU"


@pytest.mark.parametrize("roh,erwartet", [
    ("SPD", "SPD"), ("SPD-Fraktion", "SPD"), ("Sozialdemokratische Partei Deutschlands", "SPD"),
    ("Fraktion SPD", "SPD"),
    ("FDP", "FDP"), ("FDP-Fraktion Fliederstedt", "FDP"), ("Freie Demokraten", "FDP"),
    ("AfD", "AfD"), ("AfD-Fraktion", "AfD"), ("Fraktion Alternative für Deutschland", "AfD"),
    ("SSW", "SSW"), ("SSW-Fraktion", "SSW"), ("SSW Beekdorf", "SSW"),
    ("DIE LINKE", "Linke"), ("Fraktion DIE LINKE.", "Linke"), ("Die Linke", "Linke"),
    ("Volt", "Volt"), ("BSW", "BSW"),
    ("FREIE WÄHLER", "Freie Wähler"), ("Freie Wähler Kalmus", "Freie Wähler"),
])
def test_parteien_in_kanonischer_schreibweise(roh, erwartet):
    assert FN.schluessel(roh) == erwartet


@pytest.mark.parametrize("roh", [
    "Bündnis 90/Die Grünen", "Bündnis 90 / Die Grünen", "GRÜNE", "Bündnis 90/DIE GRÜNEN",
    "Fraktion Bündnis 90/Die Grünen", "B90/Die Grünen", "B90/GRÜNE Birkenhain", "B90/GRÜNE",
    "Gruene-B90-Fraktion", "Fraktion BÜNDNIS 90/DIE GRÜNEN", "Bündnis90/Die Grünen",
    "Grünen-Fraktion", "Grüne Uetersen", "Fraktion Die Grünen Kerbelau", "DIE GRÜNEN",
    "Bündnis 90/Die Grünen - Stadtratsfraktion", "Wenningstedt-Braderup, Bündnis 90 / Die Grünen",
])
def test_alle_buendnis_90_varianten_sind_gruene(roh):
    assert FN.schluessel(roh) == "Grüne"


@pytest.mark.parametrize("roh", [
    "Fraktionslos", "fraktionslos", "Ohne Fraktionszuordnung", "ohne Fraktion",
    "weitere (fraktionslos)",
])
def test_fraktionslos_hat_einen_schluessel(roh):
    assert FN.schluessel(roh) == "fraktionslos"


@pytest.mark.parametrize("roh,erwartet", [
    # Wählergemeinschaften behalten ihr Kürzel; nur das Wort „Fraktion" fällt.
    ("KWV", "KWV"), ("WGB", "WGB"), ("UWG", "UWG"), ("UWG-Fraktion", "UWG"),
    ("UWG-Melle", "UWG"), ("WGP-Fraktion", "WGP"), ("FWG Fraktion", "FWG"),
    ("Kommunale Wählergemeinschaft", "Kommunale Wählergemeinschaft"),
    ("Fraktion Bürger für Bürger - BfB -", "Bürger für Bürger - BfB -"),
    # Beiräte und sonstige Herkünfte bleiben roh.
    ("Seniorenbeirat", "Seniorenbeirat"), ("Jugendparlament", "Jugendparlament"),
    # „Grün" im Namen einer Wählergemeinschaft ist nicht die Partei.
    ("Offen und Grün Musterdorf", "Offen und Grün Musterdorf"),
])
def test_ohne_partei_bleibt_der_rohwert(roh, erwartet):
    assert FN.schluessel(roh) == erwartet


@pytest.mark.parametrize("roh", [
    # Gruppen und Bündnisse mehrerer Parteien sind keine Partei: lieber roh
    # als einer der Parteien zugeschlagen.
    "Gruppe CDU/FDP", "CDU/FDP", "Gruppe SPD/Volt", "Gruppenfraktion CDU/FDP/UWG",
    "SPD / Die Grünen", "BÜNDNIS 90/DIE GRÜNEN-DIE LINKE", "Grüne/UWG",
    "UWG-/FDP-Stadtratsfraktion", "Freie Demokraten/FREIE WÄHLER", "FDP/FW", "CDU/KWV",
    "BÜNDNIS90/DIE GRÜNEN/Valentin Norert",
])
def test_gruppen_und_buendnisse_bleiben_roh(roh):
    assert FN.schluessel(roh) == roh


def test_leer_ist_none():
    assert FN.schluessel(None) is None
    assert FN.schluessel("  ") is None


def test_liste_dedupliziert_in_reihenfolge():
    assert FN.liste(["CDU", "CDU-Fraktion", "Seniorenbeirat", "Christlich Demokratische Union"]) \
        == ["CDU", "Seniorenbeirat"]


@pytest.mark.parametrize("roh", ["Wir und die Grünen für Musterdorf", "WfX&CDU", "SPD + Unabhängige"])
def test_listenverbindung_mit_und_bleibt_roh(roh):
    assert FN.schluessel(roh) == roh


@pytest.mark.parametrize("roh,erwartet", [
    ("Gruppe SPD/Volt", ["SPD", "Volt"]),
    ("Gruppe CDU/UWG", ["CDU", "UWG"]),
    ("UWG-/FDP-Stadtratsfraktion", ["UWG", "FDP"]),
    ("Freie Demokraten/FREIE WÄHLER", ["FDP", "Freie Wähler"]),
    ("BÜNDNIS 90/DIE GRÜNEN-DIE LINKE", ["Grüne", "Linke"]),
    ("Gruppe CDU / Peter Lange", ["CDU"]),
    ("CDU-Fraktion", ["CDU"]),
    ("WGO", []),
    (None, []),
])
def test_parteien_in_nennt_die_parteien_einer_gruppe_in_ihrer_reihenfolge(roh, erwartet):
    # Die Ratsansicht färbt eine Gruppe nach den Parteien, die sie im Namen trägt.
    assert FN.parteien_in(roh) == erwartet


@pytest.mark.parametrize("roh,erwartet", [
    ("Gruppe SPD/Volt", True),
    ("UWG-/FDP-Stadtratsfraktion", True),
    ("BÜNDNIS 90/DIE GRÜNEN-DIE LINKE", True),
    ("GRÜNE/FDP/CDW-Gruppe", False),
    ("FDP / WBG +", False),
    ("Gruppe CDU / Peter Lange", False),
])
def test_nur_parteien_erkennt_gruppen_mit_einer_waehlerliste(roh, erwartet):
    # Nur eine Gruppe aus lauter Parteien erlaubt den Schluss auf die fehlende.
    assert FN.nur_parteien(roh) is erwartet
