"""Test: die Anwesenheits-Heuristik der Fundstellen, Python-Seite.

Die Heuristik existiert zweimal — hier und in `frontend/lib/fundstellen.ts`.
Beide Seiten prüfen dieselbe Falldatei `tests/fixtures/fundstellen_faelle.json`;
sie ist der Wächter gegen ein stilles Auseinanderlaufen. Läuft ein Fall hier
grün und drüben rot (oder umgekehrt), klassifiziert der Abo-Dienst anders als
das Dossier — derselbe Treffer löste dann eine Mail aus, wäre auf der Seite aber
als bloße Anwesenheitsnennung eingeklappt.
"""
import json
import pathlib

import pytest

import fundstellen

FAELLE = json.loads(
    (pathlib.Path(__file__).parent / "tests" / "fixtures" / "fundstellen_faelle.json")
    .read_text(encoding="utf-8")
)


@pytest.mark.parametrize("fall", FAELLE, ids=lambda f: f["snippet"][:40])
def test_klassifiziere_fund_gleichstand(fall):
    """Jeder Fall der geteilten Falldatei muss so ausfallen wie beschrieben."""
    ist = fundstellen.klassifiziere_fund(fall["snippet"], fall["nachname"])
    assert ist == fall["erwartet"], (
        f"{fall['snippet']!r} (Nachname {fall['nachname']!r}) "
        f"→ erwartet {fall['erwartet']}, bekommen {ist}. Warum: {fall['warum']}"
    )


def test_teile_funde_trennt_und_haelt_die_reihenfolge():
    """Die Relevanz-Sortierung des Such-Service muss in beiden Listen stehen bleiben."""
    treffer = [
        {"id": 1, "snip": "Frau Probst berichtet über den Sachstand der Planung."},
        {"id": 2, "snip": "Anwesend: Meyer, Schulze, Probst, Kramer, Lange"},
        {"id": 3, "snip": "Die Vorsitzende Probst fragt nach dem Zeitplan."},
    ]
    inhalt, anwesenheit = fundstellen.teile_funde(treffer, "Probst")
    assert [t["id"] for t in inhalt] == [1, 3]
    assert [t["id"] for t in anwesenheit] == [2]


def test_teile_funde_vertraegt_leere_liste_und_fehlendes_snippet():
    """Der Such-Service liefert `snip` nicht garantiert — das darf nicht werfen."""
    assert fundstellen.teile_funde([], "Probst") == ([], [])
    inhalt, anwesenheit = fundstellen.teile_funde([{"id": 7}], "Probst")
    assert [t["id"] for t in inhalt] == [7]
    assert anwesenheit == []
