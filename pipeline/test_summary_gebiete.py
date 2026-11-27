"""Regionalisierung des Rollentextes: {GEBIET} je Kommune.

Der Prompt sagte bis v7 an drei Stellen fest „Stadt und Landkreis Osnabrück".
Für Kommunen außerhalb davon (etwa auf Sylt) war die Rollenbeschreibung schlicht
falsch. Seitdem trägt jeder Prompt den Platzhalter {GEBIET}, den `mit_gebiet`
aus dem Slug füllt.

Der Kopplungstest unten ist der eigentliche Wächter: er bindet die
Gebiets-Karte an die Adapter-Registries. Eine neue Kommune ist damit kein
stiller Fehler mehr, sondern ein roter Test.
"""
import summary_prompt as sp


def test_gebiet_fuer_osnabrueck_kommune():
    assert sp.gebiet_fuer("melle") == "Stadt und Landkreis Osnabrück"
    assert sp.gebiet_fuer("lkos") == "Stadt und Landkreis Osnabrück"


def test_gebiet_fuer_nordfriesland_kommune():
    assert sp.gebiet_fuer("amtsylt") == "Nordfriesland"


def test_gebiet_fuer_unbekannten_slug_bleibt_neutral():
    # Lieber schweigen als raten: ein unbekannter Slug bekommt NICHT
    # Osnabrück untergeschoben, sondern eine Formulierung, die nie falsch ist.
    assert sp.gebiet_fuer("gibtsnicht") == sp.GEBIET_UNBEKANNT
    assert sp.gebiet_fuer(None) == sp.GEBIET_UNBEKANNT
    assert sp.gebiet_fuer("") == sp.GEBIET_UNBEKANNT


def test_mit_gebiet_ersetzt_jedes_vorkommen():
    assert sp.mit_gebiet("Rolle in {GEBIET}, Ort in {GEBIET}.", "amtsylt") == \
        "Rolle in Nordfriesland, Ort in Nordfriesland."


def test_mit_gebiet_ist_idempotent_ohne_platzhalter():
    # Ein Prompt ohne Platzhalter (Alt-Artefakt, fremder Text) geht unverändert
    # durch — die Ersetzung darf nie zur Vorbedingung werden.
    assert sp.mit_gebiet("Kein Platzhalter hier.", "amtsylt") == "Kein Platzhalter hier."


def test_jeder_registrierte_prompt_traegt_den_platzhalter():
    # Ein Prompt ohne {GEBIET} fiele still auf die alte, feste Rolle zurück.
    for name, prompt in [e for reg in sp.REGISTRIES for e in reg.items()]:
        assert sp.GEBIET_PLATZHALTER in prompt, f"{name} ohne {{GEBIET}}"


def test_kein_registrierter_prompt_nennt_osnabrueck_noch_fest():
    # Gegenprobe zum Platzhalter: die feste Ortsangabe muss raus sein, sonst
    # steht sie doppelt und widersprüchlich im Text.
    for name, prompt in [e for reg in sp.REGISTRIES for e in reg.items()]:
        assert "Landkreis Osnabrück" not in prompt, f"{name} nennt Osnabrück fest"


def test_gebiete_karte_deckt_genau_die_registrierten_kommunen():
    """Kopplungstest: die Gebiets-Karte gegen die Adapter-Registries.

    Ohne ihn bekäme eine neu angeschlossene Kommune still den
    Unbekannt-Text — der Lauf liefe fehlerfrei weiter und niemand sähe es.
    Fällt dieser Test rot, gehört der neue Slug in `summary_prompt.GEBIETE`.
    """
    import adapter_allris, adapter_allrisnet, adapter_gremieninfo
    import adapter_oparl, adapter_regisafe, adapter_session
    registriert = set()
    for mod in (adapter_allris, adapter_allrisnet, adapter_gremieninfo,
                adapter_oparl, adapter_regisafe, adapter_session):
        registriert |= set(getattr(mod, "CITIES", {}))
    # Jede eingetragene Kommune braucht ein Gebiet.
    assert registriert <= set(sp.GEBIETE)


def test_build_input_setzt_das_gebiet_ein():
    # `build_input` ist der gemeinsame Flaschenhals beider Prompt-Wege
    # (Vorlagen-Prompt und Protokoll-Prompt) -> hier wird der Platzhalter
    # gefuellt, nicht in prompt_for.
    out = sp.build_input("VOLLTEXT", prompt="Rolle in {GEBIET}.", slug="amtsylt")
    assert out.startswith("Rolle in Nordfriesland.")
    assert "{GEBIET}" not in out


def test_build_input_ohne_slug_bleibt_neutral():
    out = sp.build_input("VOLLTEXT", prompt="Rolle in {GEBIET}.")
    assert out.startswith(f"Rolle in {sp.GEBIET_UNBEKANNT}.")


def test_build_input_fuellt_auch_den_default_prompt():
    # prompt=None faellt auf SUMMARY_PROMPT zurueck — auch der traegt {GEBIET}.
    out = sp.build_input("VOLLTEXT", slug="melle")
    assert "{GEBIET}" not in out
    assert "Stadt und Landkreis Osnabrück" in out


def test_gebiet_mit_raum_in_klammern_liest_sich_nach_in():
    """Der Rollentext sagt „Lokaljournalist in {GEBIET}" und „einer Kommune in
    {GEBIET}". „in Emsland" oder „in Kreis Pinneberg" wäre falsches Deutsch
    (beide brauchen einen Artikel), deshalb das Land mit dem Raum in Klammern."""
    assert sp.gebiet_fuer("papenburg") == "Niedersachsen (Emsland)"
    assert sp.gebiet_fuer("uetersen") == "Schleswig-Holstein (Kreis Pinneberg)"
