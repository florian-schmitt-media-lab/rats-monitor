"""Vorlagenarten eines Kreisportals.

ALLRIS classic unter `/pi/` (Masken ohne `_r`, ICS aus `si010_e`). Kein Netz.
"""

import adapter_allris as AL
import build_summaries as bs
import person_merge as pm
import scrape_incremental as SI
import summary_prompt as sp
from tests import portal_cfgs as PC
import pytest


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, AL)


def test_rohwerte_der_kreis_vorlagenarten():
    """Die Rohwerte eines Kreisportals; der Bericht des Landrats ist ein Bericht
    zur Kreistagssitzung ohne Beschlussvorschlag."""
    import adapter_session as A
    erwartet = {
        "Beschlussvorlage": "Beschlussvorlage",
        "Beschlussvorlage Förderstiftung": "Beschlussvorlage",
        "Mitteilung": "Mitteilungsvorlage",
        "Mitteilung AVO": "Mitteilungsvorlage",
        "Antrag": "Antrag",
        "Bericht des Landrats": "Bericht",
    }
    for roh, art in erwartet.items():
        assert A.normalize_art(roh) == art, roh
        # Der Bericht des Landrats hat im Open-Source-Stand keinen Prompt
        # (summary_prompt, Kommentar über PROMPTS).
        assert (sp.prompt_for({"vorlagenart": art}) is not None) == (art != "Bericht"), roh
