"""Tests für den OParl-Personen-Mapper (Musterstadt): reine Funktion gegen synthetische
Personen (bodies/1000001/persons). OParl liefert die strukturierte Mitgliedschafts-
Historie (startDate/endDate/role/votingRight) + gender/status; Foto/Kontakt kommen
NICHT aus OParl (die stehen auf der SOMACOS-HTML-Seite). Kein Netz.
"""
import adapter_oparl as O
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


ORGBASE = "https://oparl-a.example.org/oparl/organizations/"


def test_paper_urheber_person_antrag():
    urh = O.paper_urheber({"name": "Antrag des Ratsherrn Müller zur Verkehrssicherheit"})
    titel = next(u for u in urh if u["quelle"] == "titel")
    assert titel["urheber_typ"] == "person"
    assert "Ratsherrn Müller" in titel["roh_text"]


def test_paper_urheber_none_when_no_signal():
    assert O.paper_urheber({"name": "Sachstandsbericht Schulbau"}) == []


def test_fraktion_derived_only_from_current_membership():
    # Aktuelle (bis leer) Fraktions-Mitgliedschaft -> fraktion gesetzt.
    person = {
        "id": "https://x/oparl/persons/999", "name": "Max Muster",
        "givenName": "Max", "familyName": "Muster", "gender": "male",
        "web": "https://x/publickiosk/KP020?KPLFDNR=999",
        "membership": [
            {"role": "Fraktionsvorsitz", "votingRight": True, "startDate": "2021-11-01",
             "organization": ORGBASE + "gr/2000"},
        ],
    }
    rec = O.person_to_records(person, {ORGBASE + "gr/2000": "CDU-Fraktion"})
    assert rec["person"]["fraktion"] == "CDU-Fraktion"
    assert rec["mitgliedschaften"][0]["stimmrecht"] == 1
    assert rec["mitgliedschaften"][0]["bis"] is None   # laufend
