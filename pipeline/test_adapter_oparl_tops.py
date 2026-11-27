"""Tests für die TOP-Erfassung des OParl-Adapters (Paket B2).

Beide OParl-Dialekte tragen `agendaItem` eingebettet im Meeting-JSON — der
Parser ist deshalb netzfrei und läuft gegen synthetische Meeting-Daten
(s. docs/b-recon-tops.md §3):

- cc-eGov (Musterstadt): `public` je TOP, aber NIE `consultation` -> keine
  Vorlagen-Kennung am TOP.
- RIM (Beispielhausen): kein `public`, dafür Abschnitts-TOPs ("I. Öffentliche
  Sitzung") und `consultation` als URL-Referenz.
"""

import pytest

import adapter_oparl as OP
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


# ---------------------------------------------------------------------------
# RIM (Beispielhausen)
# ---------------------------------------------------------------------------


def test_oparlb_nichtoeffentliche_sektion():
    """Ein nichtöffentlicher Abschnitt kippt alle folgenden TOPs (synthetisch).

    Reale Portale listen N-Teile oft gar nicht; der Parser muss sie trotzdem
    beherrschen, falls ein Mandant sie doch listet."""
    meeting = {"agendaItem": [
        {"number": "I.", "name": "Öffentliche Sitzung", "order": 1},
        {"number": "1.", "name": "Begrüßung", "order": 2},
        {"number": "II.", "name": "Nichtöffentliche Sitzung", "order": 3},
        {"number": "2.", "name": "Grundstücksangelegenheit", "order": 4},
    ]}

    tops = OP.list_tops(meeting)

    assert [t["oeffentlich"] for t in tops] == [True, True, False, False]


# ---------------------------------------------------------------------------
# Sitzung ohne Tagesordnung (Normalfall bei künftigen Terminen)
# ---------------------------------------------------------------------------


def test_geloeschte_tops_fallen_raus():
    meeting = {"agendaItem": [
        {"number": "1", "name": "Bleibt", "order": 1, "public": True},
        {"number": "2", "name": "Weg", "order": 2, "deleted": True},
    ]}

    assert [t["nummer"] for t in OP.list_tops(meeting)] == ["1"]


def test_order_bestimmt_die_reihenfolge():
    """Unsortierte Listen werden über `order` geordnet, reihenfolge bleibt 0-basiert."""
    meeting = {"agendaItem": [
        {"number": "2", "name": "Zweitens", "order": 100002},
        {"number": "1", "name": "Erstens", "order": 100001},
    ]}

    tops = OP.list_tops(meeting)

    assert [t["nummer"] for t in tops] == ["1", "2"]
    assert [t["reihenfolge"] for t in tops] == [0, 1]


def test_ohne_order_zaehlt_die_listenposition():
    meeting = {"agendaItem": [{"name": "A"}, {"name": "B"}]}

    assert [t["reihenfolge"] for t in OP.list_tops(meeting)] == [0, 1]


# ---------------------------------------------------------------------------
# Kalenderfenster (reine Filterlogik der Netz-Shell)
# ---------------------------------------------------------------------------
def test_fenster_filtert_vergangenes_und_zu_fernes():
    sitzungen = [
        {"sitzungsdatum": "2026-08-01"},   # vergangen
        {"sitzungsdatum": "2026-08-11"},   # heute
        {"sitzungsdatum": "2026-10-01"},   # im Fenster
        {"sitzungsdatum": "2027-01-05"},   # hinter bis_datum
        {"sitzungsdatum": None},           # undatiert
    ]

    out = OP._im_fenster(sitzungen, "2026-08-11", "2026-12-31")

    assert [s["sitzungsdatum"] for s in out] == ["2026-08-11", "2026-10-01"]
