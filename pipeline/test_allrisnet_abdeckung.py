"""ALLRIS net: Personen- und Fraktionsangaben (docs/abdeckung-pruefen.md).

- Manche Portale schreiben einen Kennbuchstaben an gleiche Nachnamen
  („Zora Jortrup, Z."); `person_merge._swap_comma` machte daraus „U. Zora Jortrup".
- Manche Portale führen an den Gremien keine Spalte „Herkunft"; die Fraktion
  steht nur als eigenes Fraktionsgremium an der Person.
"""

import adapter_allrisnet as an


def test_ein_komma_ohne_kennbuchstaben_bleibt():
    assert an._ohne_kennbuchstabe("Melner, Gerda") == "Melner, Gerda"
    assert an._ohne_kennbuchstabe("Zora Jortrup, X.") == "Zora Jortrup, X."


def test_die_vertretung_einer_fraktion_im_ausschuss_ist_keine_fraktion():
    gremien = [{"gremium": "Bauausschuss", "rolle": "2. Vertretung der SPD-Fraktion",
                "fraktion": None, "von": None, "bis": None}]
    assert an._fraktion_aus_gremien(gremien, "2026-09-29") is None


def test_ein_angekuendigtes_ende_ist_kein_ende():
    # Ende der Wahlperiode schon eingetragen: die Mitgliedschaft läuft noch.
    gremien = [{"gremium": "Rat", "rolle": "Mitglied", "fraktion": "CDU",
                "von": "2023-06-01", "bis": "2028-05-31"}]
    assert an._fraktion_aus_gremien(gremien, "2026-09-29") == "CDU"


# --- Die Personenseite läuft über Takt und Sperr-Prüfung des Adapters ---


def test_die_personenseite_laeuft_ueber_den_adapter():
    # Sonst gilt der Takt des Portals (`min_abstand`) für die Personenseiten
    # nicht, und eine Sperrseite wird still zu einem leeren Detail.
    import inspect
    import scrape_stammdaten
    quelle = inspect.getsource(scrape_stammdaten.scrape_gremien_allrisnet)
    assert "adapter_allrisnet.lade_person_detail(" in quelle
    assert "except adapter_allrisnet.PortalGesperrt" in quelle.split("def detail")[1]
