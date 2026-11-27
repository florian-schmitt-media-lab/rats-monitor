"""Akademische Grade und Ehrentitel: vollständig anzeigen, sauber abtrennen.

Ein mehrteiliger Ehrentitel darf nicht halb im Namen hängen bleiben: würde
`display_name` nur das Token "Dr." als Anrede verwerfen, stünde "h. c." vor dem
Vornamen. Der Titel steht in OParl strukturiert (`title: ["Dr. h. c."]`) und
gehört ins Feld `titel`, nicht in den Namen; das Profil rendert ihn davor.
"""
import adapter_oparl as O
import person_merge
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, O)
    PC.oparl_ohne_cfg_wie(monkeypatch)


def _person(name, titel=None):
    p = {"id": "https://oparl-a.example.org/oparl/persons/52417",
         "web": "https://oparl-a.example.org/public/KP020?KPLFDNR=52417",
         "name": name}
    if titel:
        p["title"] = titel
    return p


def test_titel_kommt_strukturiert_aus_oparl():
    rec = O.person_to_records(_person("Dr. h. c. Marlene Quast", ["Dr. h. c."]))
    assert rec["person"]["titel"] == "Dr. h. c."


def test_ohne_titel_bleibt_das_feld_leer():
    assert O.person_to_records(_person("Marlene Quast"))["person"]["titel"] is None


def test_ehrentitel_bleibt_nicht_im_anzeigenamen_haengen():
    assert person_merge.display_name("Dr. h. c. Marlene Quast") == "Marlene Quast"
    assert person_merge.display_name("Prof. Dr. h. c. mult. Hans Meyer") == "Hans Meyer"


def test_initialen_ohne_grad_bleiben_erhalten():
    # "E. H." ist hier kein Titel, sondern zwei Vornamens-Initialen.
    assert person_merge.display_name("E. H. Meyer") == "E. H. Meyer"


def test_ehrentitel_faellt_auch_aus_dem_match_schluessel():
    assert person_merge.normalize_name("Dr. h. c. Marlene Quast") == \
        person_merge.normalize_name("Marlene Quast")
