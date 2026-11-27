"""Vorlagenart-Rohwerte, die erst auf ihre kanonische Art abgebildet werden müssen.

`summary_prompt.prompt_for` schlägt die Art EXAKT nach: ein Rohwert ohne
Mapping bekäme nie eine Zusammenfassung, ohne Fehler und ohne Log. Ob eine
kanonische Art einen Prompt hat, entscheidet allein `summary_prompt.PROMPTS`.
"""
import pytest

from adapter_session import normalize_art
from summary_prompt import PROMPTS, prompt_for


@pytest.mark.parametrize("roh, art", [
    # Kurzform „Mitteilung".
    ("Mitteilung", "Mitteilungsvorlage"),
    # Papenburg: die Entscheidungsvorlage.
    ("Beratungsvorlage", "Sitzungsvorlage"),
    # Vorlage einer Ausschusssitzung.
    ("Ausschussvorlage", "Sitzungsvorlage"),
    # Eigenbetrieb-Varianten der Hausarten.
    ("Sitzungsvorlage Stadtwerke", "Sitzungsvorlage"),
    ("Mitteilungsvorlage Stadtwerke", "Mitteilungsvorlage"),
    # Berichte Dritter.
    ("Externer Bericht", "Bericht"),
    # Sammelart für Berichte.
    ("Berichtswesen", "Bericht"),
])
def test_neuer_rohwert_landet_auf_seiner_kanonischen_art(roh, art):
    assert normalize_art(roh) == art
    assert (prompt_for({"vorlagenart": art}) is not None) == (art in PROMPTS)


def test_bestehende_arten_bleiben_wie_sie_sind():
    for roh in ("Sitzungsvorlage", "Vorlage", "Beschlussvorlage", "Mitteilungsvorlage",
                "Anträge", "Tischvorlage", "Berichtsvorlage"):
        assert normalize_art(roh) == normalize_art(roh.strip())
    assert normalize_art("Sitzungsvorlage") == "Sitzungsvorlage"
    assert normalize_art("Vorlage") == "Vorlage"
    assert normalize_art("Berichtsvorlage") == "Berichtsvorlage"


def test_archiv_bleibt_ohne_prompt():
    """„ARCHIV" ist ein Ablageschlüssel, keine Vorlagenart. Lieber
    keine Zusammenfassung als eine unter falscher Art."""
    assert prompt_for({"vorlagenart": normalize_art("ARCHIV")}) is None
