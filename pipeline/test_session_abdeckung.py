"""SessionNet: was der Abdeckungs-Wächter am 2026-09-29 fand (docs/abdeckung-pruefen.md)."""
import os

import pytest

import adapter_session as a
import aemter
import scrape_stammdaten as ss

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _zeilen(name, gremium_art=None):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return a.parse_gremium_mitglieder(f.read(), "https://x/bi/",
                                          clean_name=ss.clean_person_name,
                                          gremium_art=gremium_art)


def _person(zeilen, teil):
    return next(z for z in zeilen if teil in z["name"])


# --- Bohmte: die Fraktion steht nur am Rat ---------------------------------

def test_die_fraktion_haengt_nicht_an_der_reihenfolge_der_gremien():
    # Bohmte nennt die Fraktion nur als Block-Überschrift im Rat, die Ausschüsse
    # gar keine. Wer zuerst gesehen wurde, bestimmte bisher die Fraktion: live
    # standen alle 31 Ratsmitglieder ohne Fraktion da.
    rat = _zeilen("session_bohmte_kp0040_rat.html")
    ausschuss = _zeilen("session_bohmte_kp0040_ausschuss_bauen.html")
    for folge in ([ausschuss, rat], [rat, ausschuss]):
        assert a.fraktion_je_person(folge)["342"] == "CDU"


def test_die_haeufigste_fraktion_gewinnt():
    # Wilhelmshaven: Burkhart ist „GfW“ im Rat und in den Ausschüssen, die
    # Gruppe „Gemeinsam BUNT“ nennt er nur in der Gruppe selbst.
    zeilen = [[{"source_id": "1", "fraktion": 'Gruppe "Gemeinsam BUNT"'}],
              [{"source_id": "1", "fraktion": "GfW"}], [{"source_id": "1", "fraktion": "GfW"}]]
    assert a.fraktion_je_person(zeilen)["1"] == "GfW"


# --- Sande: das Amt steht vor dem Namen ------------------------------------

def test_amt_und_funktion_vor_dem_namen_werden_zur_rolle():
    zeilen = _zeilen("session_sande_kp0040_gemeinderat.html", gremium_art="Rat")
    p = _person(zeilen, "Pöppelmeier")
    assert p["name"] == "Kirstin Pöppelmeier"
    assert "stellv. Bürgermeisterin" in p["rolle"]
    assert _person(zeilen, "Dumke")["name"] == "Nikolai Dumke"
    mohr = _person(zeilen, "Manuela Mohr")
    assert mohr["name"] == "Manuela Mohr"
    assert aemter.ist_vorsitz(mohr["rolle"], "Rat")


# --- Namen -----------------------------------------------------------------

def test_ein_nachgestellter_namensvorsatz_rueckt_vor_den_nachnamen():
    # Etwa „Merle Haak, von“.
    assert ss.clean_person_name("Merle Haak, von") == "Merle von Haak"


@pytest.mark.parametrize("name", ["Konrad Albers, jun.", "Petra Lenz, P.",
                                  "Jens Harms Chor, Theater, Musik e.V.", "Müller, Hans"])
def test_diese_kommas_bleiben(name):
    assert a._funktion_hinter_namen(name) == (name, None)


def test_der_stammdaten_lauf_nimmt_die_fraktion_ueber_alle_gremien():
    import inspect
    assert "adapter_session.fraktion_je_person(" in inspect.getsource(ss.scrape_gremien_session)


def test_der_ratsvorsitz_aus_dem_namen_gilt_nur_im_rat():
    # Der Name gilt in jedem Gremium der Person; der Ratsvorsitz nur im Rat.
    with open(os.path.join(FIX, "session_sande_kp0040_ausschuss_finanzen.html"),
              encoding="utf-8") as f:
        zeilen = a.parse_gremium_mitglieder(f.read(), "https://x/bi/",
                                            clean_name=ss.clean_person_name,
                                            gremium_art="Ausschuss")
    mohr = _person(zeilen, "Manuela Mohr")
    assert not aemter.ist_vorsitz(mohr["rolle"], "Ausschuss")


def test_die_laufende_fraktion_schlaegt_die_beendeten():
    # Wer zur Wahlperiode wechselt, steht mit der alten Fraktion öfter in
    # „Mitgliedschaft beendet“ als mit der neuen in den laufenden Zeilen.
    zeilen = [[{"source_id": "1", "fraktion": "Gruppe CDU/FDP", "beendet": True}] * 3,
              [{"source_id": "1", "fraktion": "CDU", "beendet": False}]]
    assert a.fraktion_je_person(zeilen)["1"] == "CDU"
    nur_alt = [[{"source_id": "2", "fraktion": "SPD", "beendet": True}]]
    assert a.fraktion_je_person(nur_alt)["2"] == "SPD"
