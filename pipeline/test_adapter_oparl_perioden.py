"""OParl-Perioden derselben Rolle werden zu EINER Mitgliedschaft zusammengefasst.

Die Tabelle `mitgliedschaften` haelt je (Person, Gremium, Rolle) genau eine Zeile.
OParl liefert dagegen je Amtsperiode ein Objekt: wer 2016 gewaehlt und 2021
wiedergewaehlt wurde, hat zwei "Ratsmitglied"-Perioden. Ungefaltet entschied die
Reihenfolge der API, welches Datum in der Zeile landete. Der Mapper faltet deshalb
selbst: frueheste `von`, und `bis` nur, wenn KEINE Periode mehr laeuft.
"""
import adapter_oparl as O

ORGBASE = "https://oparl-a.example.org/oparl/organizations/"
ORGMAP = {ORGBASE + "gr/1000001": "Rat der Stadt Musterstadt"}


def _person(perioden):
    return {"id": ORGBASE.replace("organizations/", "persons/") + "9108849",
            "web": "https://oparl-a.example.org/public/KP020?KPLFDNR=9108849",
            "name": "Anna Beispiel", "membership": perioden}


def _periode(von, bis=None, role="Ratsmitglied"):
    m = {"organization": ORGBASE + "gr/1000001", "role": role, "startDate": von}
    if bis:
        m["endDate"] = bis
    return m


def test_laufende_periode_schlaegt_beendete():
    rec = O.person_to_records(
        _person([_periode("2016-11-01", "2021-10-31"), _periode("2021-11-01")]), ORGMAP)
    mits = rec["mitgliedschaften"]
    assert len(mits) == 1
    assert mits[0]["von"] == "2016-11-01" and mits[0]["bis"] is None


def test_reihenfolge_der_api_aendert_nichts():
    rec = O.person_to_records(
        _person([_periode("2021-11-01"), _periode("2016-11-01", "2021-10-31")]), ORGMAP)
    assert rec["mitgliedschaften"][0]["bis"] is None


def test_komplett_beendete_rolle_behaelt_das_juengste_ende():
    rec = O.person_to_records(
        _person([_periode("2011-11-01", "2016-10-31"), _periode("2016-11-01", "2021-10-31")]),
        ORGMAP)
    mits = rec["mitgliedschaften"]
    assert len(mits) == 1
    assert mits[0]["von"] == "2011-11-01" and mits[0]["bis"] == "2021-10-31"


def test_verschiedene_rollen_bleiben_getrennt():
    rec = O.person_to_records(
        _person([_periode("2021-11-01"), _periode("2021-11-02", role="Ratsvorsitzender")]),
        ORGMAP)
    assert sorted(m["rolle"] for m in rec["mitgliedschaften"]) == \
        ["Ratsmitglied", "Ratsvorsitzender"]


# --- Fraktion: Wahlperiodenende in der Zukunft, Fraktion ohne das Wort --------
# Ein RIM-Portal setzt an „Fraktionsmitglied" als endDate das Ende der
# Wahlperiode, also ein Datum in der Zukunft. Die Regel „nur bis leer" nahm
# dort fast allen Mandatsträgern die Fraktion. Und eine Grünen-Fraktion ist
# `organizationType: Fraktion`, trägt das Wort aber nicht im Namen.
from datetime import date, timedelta

import scrape_stammdaten as S
import store
from tests import portal_cfgs as PC
import pytest


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)

GRUENE = ORGBASE + "fr/23"
CDU = ORGBASE + "fr/11"
ORGMAP2 = {**ORGMAP, GRUENE: "Bündnis 90 / Die Grünen", CDU: "CDU-Fraktion"}


def _in_tagen(n):
    return (date.today() + timedelta(days=n)).isoformat()


def test_ein_angekuendigtes_ende_laesst_die_fraktion_stehen():
    rec = O.person_to_records(_person([
        {"organization": CDU, "role": "Fraktionsmitglied", "startDate": "2021-11-01",
         "endDate": _in_tagen(30)}]), ORGMAP2)
    assert rec["person"]["fraktion"] == "CDU-Fraktion"


def test_eine_beendete_fraktion_zaehlt_nicht():
    rec = O.person_to_records(_person([
        {"organization": CDU, "role": "Fraktionsmitglied", "startDate": "2016-11-01",
         "endDate": _in_tagen(-30)}]), ORGMAP2)
    assert rec["person"]["fraktion"] is None


def test_der_organisationstyp_macht_die_fraktion():
    rec = O.person_to_records(_person([
        {"organization": GRUENE, "role": "Fraktionsmitglied", "startDate": "2021-11-01"}]),
        ORGMAP2, fraktionen={GRUENE})
    assert rec["person"]["fraktion"] == "Bündnis 90 / Die Grünen"

    conn = store.connect(":memory:")
    store.init_db(conn)
    S.persist_oparl_stammdaten(conn, [rec], ORGMAP2, "2026-04-01",
                               cfg=PC.cfg("oparlb"), fraktionen={GRUENE})
    art = conn.execute("SELECT art FROM gremien WHERE name = ?",
                       ("Bündnis 90 / Die Grünen",)).fetchone()[0]
    assert art == "Fraktion/Gruppe"
