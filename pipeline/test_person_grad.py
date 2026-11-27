"""Akademische Grade gehoeren ins Feld `titel`, nicht in den Namen.

Gemeldet: "Dipl.Ing. (FH) Claudia Fuchs" (SG Fuerstenau) steht so in Liste und
Dossier. Der Fix vom 2026-08-12 (`_EHRENTITEL`) faengt nur die Dr./Prof.-Familie
samt "e. h."/"h. c."; Diplom- und Ingenieur-Grade blieben im Namen haengen.

`grad_aus_name` zieht den Grad heraus, `display_name` laesst ihn weg, und
`normalize_name` faellt damit mit der grad-losen Schreibweise derselben Person
zusammen. Die Schutzregel des Vorgaenger-Fixes gilt weiter: echte Initialen
duerfen nicht zerschnitten werden.
"""
import person_merge as PM


def test_diplom_grad_wird_aus_dem_namen_gezogen():
    assert PM.grad_aus_name("Dipl.Ing. (FH) Claudia Fuchs") == "Dipl.Ing. (FH)"
    assert PM.display_name("Dipl.Ing. (FH) Claudia Fuchs") == "Claudia Fuchs"


def test_weitere_diplom_und_ingenieur_formen():
    for roh, grad, name in [
        ("Dipl.-Ing. Peter Klein", "Dipl.-Ing.", "Peter Klein"),
        ("Dipl.-Kfm. Anne Groß", "Dipl.-Kfm.", "Anne Groß"),
        ("Dipl.Päd. Hedwig Eger", "Dipl.Päd.", "Hedwig Eger"),
        ("Dr.-Ing. Jan Meyer", "Dr.-Ing.", "Jan Meyer"),
    ]:
        assert PM.grad_aus_name(roh) == grad, roh
        assert PM.display_name(roh) == name, roh


def test_ohne_grad_gibt_es_keinen_titel():
    assert PM.grad_aus_name("Claudia Fuchs") is None
    assert PM.grad_aus_name("") is None


def test_initialen_bleiben_unangetastet():
    # Weder "E. H." noch "W." sind Grade — sie gehoeren zum Namen.
    assert PM.grad_aus_name("E. H. Meyer") is None
    assert PM.display_name("E. H. Meyer") == "E. H. Meyer"
    assert PM.grad_aus_name("Felix W. Wendt") is None
    assert PM.display_name("Felix W. Wendt") == "Felix W. Wendt"


def test_geburtsname_in_klammern_bleibt_stehen():
    # "(geb. Beispiel)" ist kein Hochschul-Zusatz.
    assert PM.grad_aus_name("Erika Musterfrau (geb. Beispiel)") is None
    assert PM.display_name("Erika Musterfrau (geb. Beispiel)") == \
        "Erika Musterfrau (geb. Beispiel)"


def test_ehrentitel_liefert_weiterhin_seinen_titel():
    assert PM.grad_aus_name("Prof. Dr. h. c. mult. Ilse Kranich") == "Prof. Dr. h. c. mult."
    assert PM.display_name("Prof. Dr. h. c. mult. Ilse Kranich") == "Ilse Kranich"


def test_grad_faellt_aus_dem_match_schluessel():
    assert PM.normalize_name("Dipl.Ing. (FH) Claudia Fuchs") == \
        PM.normalize_name("Claudia Fuchs")
