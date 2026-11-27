"""Landkreis Aurich.

Portale auf bekannten Familien (docs/kommunen.md):
- SessionNet: Stadt Norden (ohne `/bi/`), Stadt
  Norderney (itebo), Stadt Aurich, Landkreis Aurich (PHP-Build unter
  `/buergerinfo/`);
- more! rubin: Gemeinde Dornum.
Kein Netz.
"""
import re

import pytest

import adapter_gremieninfo as GI
import adapter_regisafe as RG
import adapter_session as A
import build_summaries as bs
import person_merge
import scrape_incremental as SI
import summary_prompt as sp
from tests import portal_cfgs as PC

PORTALE = {
    "norden": (A, "Stadt Norden", "https://buergerinfo.norden.de/"),
    "norderney": (A, "Stadt Norderney", "https://norderney.ris.itebo.de/bi/"),
    "aurich": (A, "Stadt Aurich", "https://sessionnet.aurich.de/bi/"),
    "lkaurich": (A, "Landkreis Aurich", "https://session.landkreis-aurich.de/buergerinfo/"),
    "dornum": (GI, "Gemeinde Dornum", "https://dornum.gremien.info/"),
}
AURICH = sorted(PORTALE)


@pytest.mark.parametrize("slug", sorted(PORTALE))
def test_registry_traegt_die_portale(slug):
    mod, stadt, base = PORTALE[slug]
    cfg = mod.CITIES[slug]
    assert (cfg["slug"], cfg["stadt"], cfg["base"]) == (slug, stadt, base)
    assert re.fullmatch(r"[a-z]+", slug)


def test_slugs_sind_ueber_alle_registries_eindeutig():
    import adapter_allris, adapter_allrisnet, adapter_oparl
    alle = (A, RG, GI, adapter_allris, adapter_allrisnet, adapter_oparl)
    for slug, (mod, _, _) in PORTALE.items():
        andere = [m for m in alle if m is not mod and slug in getattr(m, "CITIES", {})]
        assert not andere, slug


def test_landkreis_aurich_ist_der_php_build():
    assert A.maske(A.CITIES["lkaurich"], "do0040") == \
        "https://session.landkreis-aurich.de/buergerinfo/do0040.php"


def test_norden_und_portal_n_liegen_ohne_bi_unter_der_root():
    assert A.maske(A.CITIES["norden"], "do0040") == "https://buergerinfo.norden.de/do0040.asp"
    # Portal N ist ein Testportal aus tests/portal_cfgs.py ohne Registry-
    # Eintrag; die Masken-Logik gilt dort genauso.
    assert "sessionn" not in A.CITIES
    assert A.maske(PC.cfg("sessionn"), "si0040") == \
        "https://session-n.example.org/si0040.asp"


# ---------------------------------------------------------------------------
# Vorlagenarten, Zusammenfassungen, Personen, Stundenlauf
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("roh", [
    "Eilentscheidung",                   # Landkreis Aurich
    "Eilentscheidung öffentlich",        # Norden
    "Eilentscheidung öffentlich GB3",    # Norden
])
def test_eilentscheidung_bekommt_einen_prompt(roh):
    art = A.normalize_art(roh)
    assert art == "Mitteilungsvorlage"
    assert sp.prompt_for({"vorlagenart": art}) is not None


@pytest.mark.parametrize("slug", AURICH)
def test_zusammenfassungen_im_gebiet_landkreis_aurich(slug):
    assert sp.gebiet_fuer(slug) == "Niedersachsen (Landkreis Aurich)"


@pytest.mark.parametrize("slug", sorted(PORTALE))
def test_zusammenfassungen_erst_ab_einbau_minus_drei_monate(slug):
    """Die letzten drei Monate vor dem Einbau, danach laufend."""
    assert bs.ZUSAMMENFASSUNG_AB[slug] == "2026-07-15"
    alt = {"id": f"{slug}:1", "slug": slug, "freigabedatum": "2026-07-14",
           "vorlagenart": "Beschlussvorlage"}
    neu = {"id": f"{slug}:2", "slug": slug, "freigabedatum": "2026-07-15",
           "vorlagenart": "Beschlussvorlage"}
    assert bs.ab_stichtag([alt, neu]) == [neu]


@pytest.mark.parametrize("slug", sorted(set(AURICH) - {"lkaurich"}))
def test_die_kommunen_liegen_im_landkreis_aurich(slug):
    assert person_merge.LIEGT_IN[slug] == "lkaurich"


def test_aurich_verteilt_sich_auf_die_gruppen_seiner_familien():
    a = SI.gruppen_slugs("a")
    for slug in ("norden", "norderney", "aurich", "lkaurich", "dornum"):
        assert slug in a, slug
    assert "sessionn" not in a


# ---------------------------------------------------------------------------
# „Sitzungsvorlage" ist in Norden und Norderney die Beschlussvorlage (sie trägt
# dort einen Beschlussvorschlag). Dornums Sitzungsvorlagen sind Bekanntgaben und
# Belehrungen, sie bleiben, was sie sind.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("slug", ["norden", "norderney"])
def test_session_sitzungsvorlage_ist_dort_beschlussvorlage(slug):
    rec = A._vorlage_record(A.CITIES[slug], "1", "Kommunale Wärmeplanung", "",
                            "Sitzungsvorlage", "2026-09-01")
    assert rec["vorlagenart"] == "Beschlussvorlage"
    assert rec["_art_raw"] == "Sitzungsvorlage"


def test_session_karte_gilt_nur_wo_sie_steht():
    rec = A._vorlage_record(A.CITIES["aurich"], "1", "X", "", "Sitzungsvorlage", "2026-09-01")
    assert rec["vorlagenart"] == "Sitzungsvorlage"


def test_dornum_behaelt_die_sitzungsvorlage():
    assert "vorlagenart_karte" not in GI.CITIES["dornum"]


@pytest.mark.parametrize("roh, name", [
    # Manche Portale setzen das Amt vor den Namen.
    ("Samtgemeindebürgermeister Tjark Hinrichs", "Tjark Hinrichs"),
    ("Samtgemeindebürgermeisterin Anna Muster", "Anna Muster"),
    ("Oberbürgermeister Arne Kettler", "Arne Kettler"),
])
def test_samtgemeindebuergermeister_steht_nicht_im_namen(roh, name):
    import scrape_stammdaten as SS
    assert SS.clean_person_name(roh) == name


def test_komma_am_namensende_faellt_weg():
    """Aurich führt einen Elternvertreter als „Glen Manuel," (Gremienseite
    gr0040); das Komma ist kein Teil des Namens."""
    import scrape_stammdaten as SS
    assert SS.clean_person_name("Glen Manuel,") == "Glen Manuel"
    assert SS.clean_person_name("Meyer, Hans") == "Meyer, Hans"


# ---------------------------------------------------------------------------
# Abdeckung: Befunde, die an der Quelle so stehen
# ---------------------------------------------------------------------------
def test_lkaurich_gruene_haben_eine_doppelspitze():
    import abdeckung
    assert "Fraktion GRÜNE" in abdeckung.DOPPELSPITZEN["lkaurich"]


def test_anrede_im_dativ_faellt_weg():
    """Manche Gremienseiten setzen die Anrede im Dativ vor den Namen
    („Herrn Lukas Feldhaus"); sie gehört nicht zum Namen."""
    import scrape_stammdaten as SS
    assert SS._strip_anrede("Herrn Lukas Feldhaus") == "Lukas Feldhaus"
    assert SS._strip_anrede("Herr Arne Kettler") == "Arne Kettler"
    assert SS._strip_anrede("Herrmann Meyer") == "Herrmann Meyer"
