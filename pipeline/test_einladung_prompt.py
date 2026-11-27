"""Der Modell-Input der Sitzungsvorschau (build_einladung_input).

Eine Einladung ist keine Vorlage: sie trägt keine `vorlagenart`, hängt an
`sitzungen.json` und beschreibt eine künftige Sitzung. Deshalb ein eigener
Input-Rahmen: der Vorlagen-Rahmen behauptet wörtlich "GENAU EINER
Ratsvorlage", und das wäre hier falsch.

Dieser Stand liefert keinen Einladungs-Prompt mit (EINLADUNG_PROMPT ist None).
Die Rahmen-Tests laufen deshalb mit einem Test-Rollentext.
"""
import pytest

import summary_prompt as sp

TEST_ROLLE = "Testrolle: Lokaljournalist in {GEBIET}."


@pytest.fixture(autouse=True)
def _test_rolle(monkeypatch):
    monkeypatch.setattr(sp, "EINLADUNG_PROMPT", TEST_ROLLE)


def test_ohne_einladungs_prompt_gibt_es_keinen_input(monkeypatch):
    monkeypatch.setattr(sp, "EINLADUNG_PROMPT", None)
    with pytest.raises(ValueError):
        sp.build_einladung_input([("Einladung", "Text")], kommune="Musterhafen")


def test_einladungs_prompt_steht_nicht_in_der_vorlagen_registry():
    assert sp.EINLADUNG_PROMPT not in sp.PROMPTS.values()


def test_eigener_prompt_geht_dem_hinterlegten_vor():
    out = sp.build_einladung_input([("Einladung", "Text")], prompt="EIGENE ROLLE")
    assert out.startswith("EIGENE ROLLE")


def test_build_einladung_input_nennt_gremium_kommune_und_datum():
    out = sp.build_einladung_input(
        [("Bekanntmachung", "Tagesordnung 1. Baugebiet")],
        kommune="Gemeinde Weidenhof", gremium="Wirtschaftsausschuss",
        sitzungsdatum="2026-10-08", slug="heidekamp")
    kopf = out.split(sp.EINLADUNG_PREFIX)[0]
    assert "Wirtschaftsausschuss" in kopf
    assert "Gemeinde Weidenhof" in kopf
    # Datum ausgeschrieben — der Prompt verbietet rein numerische Daten, also
    # steht es schon im Input richtig da (Muster _datum_lang).
    assert "8. Oktober 2026" in kopf
    assert "2026-10-08" not in out


def test_build_einladung_input_setzt_das_gebiet_ein():
    out = sp.build_einladung_input([("Einladung", "Text")], kommune="Musterhafen",
                                   gremium="Rat", sitzungsdatum="2026-10-08",
                                   slug="amtsylt")
    assert "Lokaljournalist in Nordfriesland" in out
    assert sp.GEBIET_PLATZHALTER not in out


def test_build_einladung_input_nutzt_nicht_den_vorlagen_rahmen():
    out = sp.build_einladung_input([("Einladung", "Text")], kommune="Musterhafen",
                                   gremium="Rat", sitzungsdatum="2026-10-08",
                                   slug="amtsylt")
    assert "Ratsvorlage" not in out


def test_build_einladung_input_haelt_mehrere_dokumente_getrennt():
    out = sp.build_einladung_input(
        [("Bekanntmachung", "ERSTER TEXT"), ("Nachtrag", "ZWEITER TEXT")],
        kommune="Musterhafen", gremium="Rat", sitzungsdatum="2026-10-08", slug="amtsylt")
    assert out.index("ERSTER TEXT") < out.index("ZWEITER TEXT")
    assert "Bekanntmachung" in out and "Nachtrag" in out
    # Getrennte, benannte Bloecke — sonst liest das Modell den Nachtrag als
    # Fortsetzung der ersten Tagesordnung.
    assert out.count(sp.EINLADUNG_PREFIX) == 1
    assert out.count(" START ===") == 2


def test_build_einladung_input_deckelt_die_dokumentmenge():
    texte = [(f"Dok {i}", f"TEXT{i}") for i in range(sp.MAX_EINLADUNGEN + 3)]
    out = sp.build_einladung_input(texte, kommune="Musterhafen", gremium="Rat",
                                   sitzungsdatum="2026-10-08", slug="amtsylt")
    assert out.count(" START ===") == sp.MAX_EINLADUNGEN


def test_build_einladung_input_ohne_datum():
    # Eine Sitzung ohne Termin hat keine Vorschau-Kopfzeile — geraten wird nicht.
    out = sp.build_einladung_input([("Einladung", "Text")], kommune="Musterhafen",
                                   gremium="Rat", sitzungsdatum=None, slug="amtsylt")
    assert "None" not in out
