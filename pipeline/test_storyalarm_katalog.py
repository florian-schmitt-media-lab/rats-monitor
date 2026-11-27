"""Katalog des Storyalarms: Kategorien, Signale, Abdeckung.

Der Katalog ist die eine Quelle für Wörter und Zuordnungen; das Frontend liest
die erzeugte Kopie frontend/lib/storyalarm-katalog.json.
"""
import json
import pathlib

import storyalarm_katalog as k
import pytest
from tests import portal_cfgs as PC


JSON_PFAD = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "lib" / "storyalarm-katalog.json"


def test_fuenf_kategorien_in_fester_reihenfolge():
    assert list(k.KATEGORIEN) == ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"]
    assert k.KATEGORIEN["geld"] == "Geld und Bauprojekte"


def test_jedes_signal_hat_label_kategorie_und_frage():
    for name, s in k.SIGNALE.items():
        assert s["label"], name
        assert s["kategorie"] in k.KATEGORIEN, name
        assert s["frage"].endswith("?"), name


def test_signale_des_testlaufs_sind_alle_bekannt():
    testlauf = {"kostensprung", "kontrolle_abgegeben", "eilentscheidung", "aufsichts_konflikt",
                "vorhaben_aufgegeben", "langlaeufer", "knappe_mehrheit",
                "verwaltungsspitze_unterlegen", "koalitionsbruch", "positionswechsel",
                "abweichler", "intransparenz", "fraktionswechsel", "doppelrolle",
                "wiederholte_anfrage", "personenweg"}
    assert testlauf <= set(k.SIGNALE)


def test_kategorie_folgt_dem_ersten_bekannten_signal():
    assert k.kategorie(["kostensprung", "abweichler"]) == "geld"
    assert k.kategorie(["unbekannt", "abweichler"]) == "abstimmungen"
    assert k.kategorie([]) is None


def test_ab_werk_ohne_abdeckung():
    assert k.ABDECKUNG == {}
    assert k.slugs_fuer_gebiete(["osnabrueck", "emsland"]) == []


def test_slugs_fuer_gebiete_folgen_der_abdeckung(monkeypatch):
    PC.storyalarm_abdeckung(monkeypatch, {"osnabrueck": ["melle", "bramsche"],
                                          "aurich": ["melle", "norden"]})
    assert k.slugs_fuer_gebiete(["osnabrueck", "aurich"]) == ["melle", "bramsche", "norden"]
    assert k.slugs_fuer_gebiete(["emsland"]) == []


def test_keine_gedankenstriche_in_texten():
    texte = list(k.KATEGORIEN.values())
    for s in k.SIGNALE.values():
        texte += [s["label"], s["frage"]]
    assert not [t for t in texte if "—" in t or " – " in t]


def test_frontend_kopie_ist_aktuell():
    """Schlägt fehl, wenn frontend/lib/storyalarm-katalog.json veraltet ist.

    Neu erzeugen: python3 storyalarm_katalog.py
    """
    assert json.loads(JSON_PFAD.read_text(encoding="utf-8")) == k.als_json()
