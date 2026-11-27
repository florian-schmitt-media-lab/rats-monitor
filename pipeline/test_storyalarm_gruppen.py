"""Gruppen-Registry des Storyalarms: Fraktionsnamen, Gruppen mit Gültigkeit."""
import storyalarm_gruppen as sg


def test_fraktionsnamen_varianten_landen_auf_derselben_fraktion():
    # Umbenennungen und Schreibweisen, wie sie in Belegen eines Rats vorkommen.
    for text in ("Fraktion Liste Ahorn", "Liste Ahorn", "Fraktionen Liste Ahorn"):
        assert sg.fraktionen("musterstadt", text) == {"ahorn"}, text
    for text in ("Fraktion Liste Föhre", "Fraktion Liste Foehre", "Liste Fohre",
                 "Fraktionen Liste Föhre"):
        assert sg.fraktionen("musterstadt", text) == {"foehre"}, text
    assert sg.fraktionen("musterstadt", "Bürgerunion Musterstadt") == {"bu"}
    assert sg.fraktionen("musterstadt", "BU-Fraktion") == {"bu"}
    assert sg.fraktionen("musterstadt", "Gruppe Ahorn/Birke") == {"ahorn", "birke"}
    assert sg.fraktionen("musterstadt", "Gruppe Ahorn/Birke/Föhre") == {"ahorn", "birke", "foehre"}
    assert sg.fraktionen("musterstadt", "Ausschussmitglieder der Fraktion Liste Linde") == {"linde"}
    assert sg.fraktionen("musterstadt", "Fraktion Stadtliste") == set()


def test_unbekannte_kommune_hat_keine_registry():
    assert sg.fraktionen("melle", "CDU-Fraktion") == set()
    assert sg.gruppen_am("melle", "2025-01-01") == ([], "keine Gruppen-Registry für melle")


def test_mehrheitsgruppe_gilt_in_der_wahlperiode():
    gruppen, grund = sg.gruppen_am("musterstadt", "2024-05-14")
    assert grund is None
    (g,) = gruppen
    assert g["name"] == "Ahorn/Birke/Föhre/BU"
    assert g["einheiten"] == [{"ahorn", "birke"}, {"foehre"}, {"bu"}]


def test_vor_der_wahlperiode_ist_a1_aus_und_sagt_warum():
    gruppen, grund = sg.gruppen_am("musterstadt", "2021-04-20")
    assert gruppen == []
    assert "2021-11-01" in grund


def test_nach_gueltig_bis_ist_a1_aus_und_sagt_warum():
    # Neue Wahlperiode ab November 2026: die Gruppen sind unbekannt, die
    # Registry hört auf zu raten.
    gruppen, grund = sg.gruppen_am("musterstadt", "2026-11-15")
    assert gruppen == []
    assert "2026-10-31" in grund and "pflegen" in grund


def test_gremien_mit_akteursnennung():
    assert sg.nennt_akteure("musterstadt", "Rat der Stadt Musterstadt")
    assert sg.nennt_akteure("musterstadt", "Ausschuss für Planung und Bauen")
    assert not sg.nennt_akteure("musterstadt", "Schul- und Sportausschuss")
    assert not sg.nennt_akteure("melle", "Rat der Stadt Melle")


def test_nummernformat_findet_vorlagennummern_mit_suffix():
    text = "gemäß DS/2023/0377-02 und mit der DS/2025/0617 wurden"
    assert sg.vorlagennummern("musterstadt", text) == ["DS/2023/0377-02", "DS/2025/0617"]
    assert sg.vorlagennummern("melle", text) == []


def test_land_und_formularfeld():
    assert sg.land("musterstadt") == "NI"
    assert sg.alternativen_feld("musterstadt") is not None
    assert sg.alternativen_feld("melle") is None
