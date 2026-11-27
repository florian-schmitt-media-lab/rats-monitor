"""Tests für den OParl-Adapter (Dialekt cc-eGov): reine Mapper gegen synthetische
JSON-Daten des Testportals Musterstadt. Wichtig: die Identität bleibt kompatibel
(source_id = VOLFDNR aus dem web-Feld, Sitzung = SILFDNR) -> bestehende GCS-/
Explorer-Daten dedupen weiter. Kein Netz.
"""
import adapter_oparl as O
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


# ---- paper_to_record --------------------------------------------------------


# ---- termin_map: Sitzungstermine fuer die Beratungsfolge --------------------


def test_termin_map_ueberspringt_geloeschte_und_undatierte():
    karte = O.termin_map([
        {"id": "m/1", "start": "2026-05-05T17:03:00+02:00", "deleted": True,
         "agendaItem": [{"consultation": "c/1"}]},
        {"id": "m/2", "agendaItem": [{"consultation": "c/2"}]},          # kein start
        {"id": "m/3", "start": "2026-05-06", "agendaItem": [{"consultation": "c/3"}]},
    ])
    assert karte == {"m/3": "2026-05-06", "c/3": "2026-05-06"}


def test_termin_map_nimmt_bei_zwei_sitzungen_die_spaetere():
    """Nennen zwei Sitzungen dieselbe consultation (vertagt, dann entschieden),
    gilt die spaetere, unabhaengig von der Reihenfolge der API-Antwort. Seit die
    Karte ein abgeleitetes Datum korrigieren darf, wuerde eine vom Zufall
    abhaengige Wahl die Station jede Nacht hin- und herschieben."""
    frueh = {"id": "m/1", "start": "2026-05-07", "agendaItem": [{"consultation": "c/1"}]}
    spaet = {"id": "m/2", "start": "2026-06-11", "agendaItem": [{"consultation": "c/1"}]}
    assert O.termin_map([spaet, frueh])["c/1"] == "2026-06-11"
    assert O.termin_map([frueh, spaet])["c/1"] == "2026-06-11"


# ---- ergebnis_map: Sitzungsergebnisse fuer die Beratungsfolge ---------------


def test_ergebnis_map_nimmt_die_meeting_url_nicht_als_schluessel():
    """Eine Sitzung hat viele Tagesordnungspunkte mit verschiedenen Ergebnissen.
    Die Meeting-URL als Schluessel wuerde eines davon willkuerlich auf alle
    Stationen der Sitzung uebertragen — anders als beim Termin, der fuer die
    ganze Sitzung gilt."""
    karte = O.ergebnis_map([
        {"id": "m/1", "start": "2026-05-06",
         "agendaItem": [{"consultation": "c/1", "result": "vertagt"}]},
    ])
    assert karte == {"c/1": "vertagt"}


def test_ergebnis_map_nimmt_bei_zwei_sitzungen_das_spaetere_ergebnis():
    """Dieselbe Regel wie beim Termin: Ergebnis und Termin einer Station kommen
    aus derselben, der spaeteren Sitzung."""
    frueh = {"id": "m/1", "start": "2026-05-07",
             "agendaItem": [{"consultation": "c/1", "result": "vertagt"}]}
    spaet = {"id": "m/2", "start": "2026-06-11",
             "agendaItem": [{"consultation": "c/1", "result": "ungeänderte Empfehlung"}]}
    assert O.ergebnis_map([spaet, frueh])["c/1"] == "ungeänderte Empfehlung"
    assert O.ergebnis_map([frueh, spaet])["c/1"] == "ungeänderte Empfehlung"


def test_ergebnis_map_ueberspringt_geloeschtes_und_leeres():
    karte = O.ergebnis_map([
        {"id": "m/1", "deleted": True,
         "agendaItem": [{"consultation": "c/1", "result": "vertagt"}]},
        {"id": "m/2", "agendaItem": [
            {"consultation": "c/2", "result": "vertagt", "deleted": True},
            {"consultation": "c/3", "result": "   "},
            {"consultation": "c/4"},
            {"result": "vertagt"},
            {"consultation": {"id": "c/5"}, "result": "abgelehnt"},
        ]},
    ])
    assert karte == {"c/5": "abgelehnt"}


def test_ergebnis_map_streift_den_doppelpunkt_des_rim_dialekts():
    """RIM haengt an sein Ergebnis einen Doppelpunkt, hinter dem im RIS der
    Beschlusstext folgt. Der Doppelpunkt gehoert nicht ins Label."""
    karte = O.ergebnis_map([
        {"id": "m/1", "agendaItem": [
            {"consultation": "c/1", "result": "abgelehnt:"},
            {"consultation": "c/2", "result": "mehrheitlich,  bei 2\n Gegenstimmen gefasst:"},
        ]},
    ])
    assert karte["c/1"] == "abgelehnt"
    assert karte["c/2"] == "mehrheitlich, bei 2 Gegenstimmen gefasst"


# ---- meeting_to_sitzung -----------------------------------------------------


def test_meeting_ohne_ort_behauptet_keinen():
    """Musterstadts Meeting-LISTE trägt `location` gar nicht (nur die Detailseite
    tut es) — dort darf nichts zusammengereimt werden."""
    s = O.meeting_to_sitzung({"id": "m/1", "start": "2026-10-28T19:30:00+01:00"})

    assert s["uhrzeit"] == "2026-10-28T19:30:00+01:00"
    assert s["ort"] is None


# ---- Protokollauszüge je Tagesordnungspunkt (agendaItem.resolutionFile) ----


def test_meeting_ohne_agendaitems_hat_keine_auszuege():
    s = O.meeting_to_sitzung({"id": "m/1", "start": "2026-10-28T19:30:00+01:00"})
    assert not [d for d in s["dokumente"] if d["doktyp"] == "protokollauszug"]


def test_ergebnis_map_schweigt_wenn_die_spaetere_sitzung_noch_kein_ergebnis_hat():
    """Nennt die spaetere Sitzung die consultation noch ohne Ergebnis, gehoert
    das "vertagt" der frueheren nicht an ihren Termin. Lieber kein Label."""
    frueh = {"id": "m/1", "start": "2026-05-07",
             "agendaItem": [{"consultation": "c/1", "result": "vertagt"}]}
    spaet = {"id": "m/2", "start": "2026-06-11",
             "agendaItem": [{"consultation": "c/1", "result": ""}]}
    assert "c/1" not in O.ergebnis_map([frueh, spaet])
    assert "c/1" not in O.ergebnis_map([spaet, frueh])
