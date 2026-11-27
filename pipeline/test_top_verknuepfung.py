import top_verknuepfung as TV
from tests import portal_cfgs as PC

VORLAGEN = [
    {"id": "oparla:9167860", "slug": "oparla", "source_id": "9167860",
     "vorlagennummer": "VO/2026/8491", "betreff": "Zukunftsinvestitionsplanung"},
    {"id": "oparla:9167861", "slug": "oparla", "source_id": "9167861",
     "vorlagennummer": "VO/2026/8514", "betreff": "Bebauungsplan Nr. 12"},
    # Dieselbe Vorlagennummer UND derselbe Betreff in einer anderen Kommune.
    {"id": "melle:VO/2026/8491", "slug": "melle", "source_id": "9001",
     "vorlagennummer": "VO/2026/8491", "betreff": "Bebauungsplan Nr. 12"},
]
INDEX = TV.baue_index(VORLAGEN)


def _top(**over):
    top = {"nummer": "1.", "betreff": None, "vorlage_source_id": None,
           "vorlagennummer": None, "vorlage_id": None}
    top.update(over)
    return top


def test_quell_kennung_gewinnt():
    tops = TV.verknuepfe_tops([_top(vorlage_source_id="9167860",
                                    vorlagennummer="VO/2026/8514")],
                              "oparla", INDEX)
    assert tops[0]["vorlage_id"] == "oparla:9167860"


def test_vorlagennummer_als_rueckfall():
    tops = TV.verknuepfe_tops([_top(vorlagennummer="VO/2026/8514")], "oparla", INDEX)
    assert tops[0]["vorlage_id"] == "oparla:9167861"


def test_vorlagennummer_matcht_nur_in_derselben_kommune():
    # "VO/2026/8491" gibt es in Musterstadt UND in Melle. Ein Match über die
    # Kommunengrenze wäre ein plausibel aussehender Link auf ein fremdes
    # Dokument.
    tops = TV.verknuepfe_tops([_top(vorlagennummer="VO/2026/8491")], "melle", INDEX)
    assert tops[0]["vorlage_id"] == "melle:VO/2026/8491"


def test_unbekannte_kommune_findet_nichts():
    tops = TV.verknuepfe_tops([_top(vorlagennummer="VO/2026/8491")], "bramsche", INDEX)
    assert tops[0]["vorlage_id"] is None


def test_mehrdeutige_vorlagennummer_bleibt_ohne_match():
    doppelt = TV.baue_index(VORLAGEN + [
        {"id": "oparla:9169024", "slug": "oparla", "source_id": "9169024",
         "vorlagennummer": "VO/2026/8491", "betreff": "Zweitfassung"},
    ])
    tops = TV.verknuepfe_tops([_top(vorlagennummer="VO/2026/8491")], "oparla", doppelt)
    # Lieber der Link ins RIS als der falsche Link in den Ratsmonitor.
    assert tops[0]["vorlage_id"] is None


def test_betreff_nur_wenn_ausdruecklich_freigeschaltet():
    top = _top(betreff="Zukunftsinvestitionsplanung")
    assert TV.verknuepfe_tops([top], "oparla", INDEX)[0]["vorlage_id"] is None
    mit = TV.verknuepfe_tops([top], "oparla", INDEX, mit_betreff=True)
    assert mit[0]["vorlage_id"] == "oparla:9167860"


def test_betreff_vergleicht_unscharf_bei_leerzeichen_und_gross_klein():
    top = _top(betreff="  zukunftsINVESTITIONSplanung  ")
    mit = TV.verknuepfe_tops([top], "oparla", INDEX, mit_betreff=True)
    assert mit[0]["vorlage_id"] == "oparla:9167860"


def test_mehrdeutiger_betreff_bleibt_ohne_match():
    # "Bebauungsplan Nr. 12" gibt es in Musterstadt und in Melle — innerhalb von
    # Musterstadt ist er aber eindeutig, also matcht er dort.
    doppelt = TV.baue_index(VORLAGEN + [
        {"id": "oparla:9169025", "slug": "oparla", "source_id": "9169025",
         "vorlagennummer": "VO/2026/8537", "betreff": "Bebauungsplan Nr. 12"},
    ])
    top = _top(betreff="Bebauungsplan Nr. 12")
    assert TV.verknuepfe_tops([top], "oparla", doppelt, mit_betreff=True)[0]["vorlage_id"] is None
    assert TV.verknuepfe_tops([top], "melle", doppelt, mit_betreff=True)[0]["vorlage_id"] == "melle:VO/2026/8491"


def test_top_ohne_jeden_hinweis_bleibt_ohne_match():
    tops = TV.verknuepfe_tops([_top(betreff="Einwohnerfragestunde")], "oparla",
                              INDEX, mit_betreff=True)
    assert tops[0]["vorlage_id"] is None


def test_eingabe_bleibt_unveraendert():
    top = _top(vorlage_source_id="9167860")
    TV.verknuepfe_tops([top], "oparla", INDEX)
    assert top["vorlage_id"] is None


def test_index_vertraegt_luecken():
    idx = TV.baue_index([
        {"id": None, "slug": "melle", "source_id": "1"},
        {"id": "melle:2", "slug": None, "source_id": "2"},
        {"id": "melle:3", "slug": "melle", "source_id": None, "vorlagennummer": None},
    ])
    assert TV.verknuepfe_tops([_top(vorlage_source_id="1")], "melle", idx)[0]["vorlage_id"] is None


# ---------------------------------------------------------------------------
# Die Form von data/explorer.json: KEIN source_id-Feld, nur die id
# ---------------------------------------------------------------------------
def test_quell_kennung_greift_auch_ohne_source_id_feld():
    # explorer.json trägt kein `source_id` (s3index.to_index_record), nur
    # `id` = `<slug>:<source_id>`. Der Kalender-Job baut seinen Index genau
    # daraus — ohne Ableitung aus der id blieb die Quell-Kennung dort wirkungslos
    # (Sylt und weitere Portale: jeder Punkt ohne Vorlage-Link).
    idx = TV.baue_index([{"id": "amtsylt:4711", "slug": "amtsylt",
                          "vorlagennummer": None, "betreff": "Hafen"}])
    tops = TV.verknuepfe_tops([_top(vorlage_source_id="4711")], "amtsylt", idx)
    assert tops[0]["vorlage_id"] == "amtsylt:4711"


# ---------------------------------------------------------------------------
# Betreff-Brücke mit Sitzungsdatum: wiederkehrende Titel
# ---------------------------------------------------------------------------
def _os(sid, betreff, freigabe):
    return {"id": f"oparla:{sid}", "slug": "oparla", "source_id": sid,
            "vorlagennummer": f"VO/{sid}", "betreff": betreff,
            "freigabedatum": freigabe}


WIEDERKEHREND = TV.baue_index([
    _os("9165486", "Wirtschaftsplan des Eigenbetriebs Bauhof", "2026-02-12"),
    _os("9171375", "Wirtschaftsplan des Eigenbetriebs Bauhof", "2026-08-20"),
    _os("9164238", "Wirtschaftsplan des Eigenbetriebs Bauhof", "2025-04-10"),
    _os("9160460", "Besetzung von Gremien", "2021-11-04"),
])


def _betreff_top(betreff, sitzungsdatum):
    return TV.verknuepfe_tops([_top(betreff=betreff)], "oparla", WIEDERKEHREND,
                              mit_betreff=True, sitzungsdatum=sitzungsdatum)[0]["vorlage_id"]


def test_wiederkehrender_betreff_nimmt_die_juengste_vorlage_vor_der_sitzung():
    # Eine Ratssitzung: drei gleichlautende Vorlagen im Bestand. Gemeint ist
    # die jüngste, die es zur Sitzung schon gab — ohne Datum blieb der Punkt
    # ganz ohne Link und ohne Zusammenfassung.
    assert _betreff_top("Wirtschaftsplan des Eigenbetriebs Bauhof",
                        "2026-09-29") == "oparla:9171375"
    assert _betreff_top("Wirtschaftsplan des Eigenbetriebs Bauhof",
                        "2026-03-03") == "oparla:9165486"


def test_vorlage_kurz_nach_der_sitzung_zaehlt_nur_ohne_fruehere():
    # cc-eGov datiert eine Vorlage teils NACH Stationen ihrer Beratungsfolge.
    # Gibt es keine gleichnamige davor, trägt die frühste im Nachlauf.
    assert _betreff_top("Wirtschaftsplan des Eigenbetriebs Bauhof",
                        "2025-04-09") == "oparla:9164238"
    # Weit danach nicht mehr: das wäre eine Vorlage für eine spätere Sitzung.
    assert _betreff_top("Wirtschaftsplan des Eigenbetriebs Bauhof",
                        "2024-11-01") is None


def test_uralte_vorlage_mit_gleichem_titel_ist_kein_treffer():
    # „Besetzung von Gremien" steht in fast jeder Ratssitzung; die einzige
    # Vorlage dieses Namens ist von 2021. Ein Link dorthin wäre plausibel
    # aussehend und falsch.
    assert _betreff_top("Besetzung von Gremien", "2026-09-29") is None


def test_gleich_alte_kandidaten_bleiben_mehrdeutig():
    idx = TV.baue_index([_os("1", "Sponsoring", "2026-09-01"),
                         _os("2", "Sponsoring", "2026-09-01")])
    tops = TV.verknuepfe_tops([_top(betreff="Sponsoring")], "oparla", idx,
                              mit_betreff=True, sitzungsdatum="2026-09-29")
    assert tops[0]["vorlage_id"] is None


def test_datum_zaehlt_nur_beim_betreff():
    # Quell-Kennung und Vorlagennummer sind exakt; das Datum filtert dort nichts.
    tops = TV.verknuepfe_tops([_top(vorlage_source_id="9160460")], "oparla",
                              WIEDERKEHREND, mit_betreff=True, sitzungsdatum="2026-09-29")
    assert tops[0]["vorlage_id"] == "oparla:9160460"


# ---------------------------------------------------------------------------
# Bestand nachverknüpfen
# ---------------------------------------------------------------------------
def _sitzung(slug, datum, tops):
    return {"id": f"{slug}:s1", "slug": slug, "sitzungsdatum": datum, "tops": tops}


def test_bestand_fuellt_nachtraeglich_erschienene_vorlage(monkeypatch):
    PC.betreff_bruecke_wie(monkeypatch, "oparla")
    # Der Kalender verknüpft nur, solange die Sitzung vor ihm liegt. Erscheint
    # die Vorlage erst danach im Index, holt der Bestandslauf den Link nach.
    s = _sitzung("oparla", "2026-09-29",
                 [_top(betreff="Wirtschaftsplan des Eigenbetriebs Bauhof")])
    n = TV.verknuepfe_bestand([s], WIEDERKEHREND)
    assert n == 1
    assert s["tops"][0]["vorlage_id"] == "oparla:9171375"


def test_bestand_nimmt_falschen_betreff_link_zurueck(monkeypatch):
    PC.betreff_bruecke_wie(monkeypatch, "oparla")
    s = _sitzung("oparla", "2026-09-29",
                 [_top(betreff="Besetzung von Gremien", vorlage_id="oparla:9160460")])
    assert TV.verknuepfe_bestand([s], WIEDERKEHREND) == 1
    assert s["tops"][0]["vorlage_id"] is None


def test_bestand_loescht_keinen_link_aus_der_quelle():
    # Ein Link, den der Index nicht (mehr) nachbilden kann, bleibt stehen, wenn
    # er nicht allein am Betreff hing — etwa aus der OParl-Karte des Adapters.
    s = _sitzung("melle", "2026-09-29",
                 [_top(vorlage_source_id="99", vorlage_id="melle:99")])
    assert TV.verknuepfe_bestand([s], INDEX) == 0
    assert s["tops"][0]["vorlage_id"] == "melle:99"


def test_bestand_ohne_aenderung_zaehlt_null():
    s = _sitzung("oparla", "2026-09-29",
                 [_top(vorlage_source_id="9167860", vorlage_id="oparla:9167860")])
    assert TV.verknuepfe_bestand([s, {"id": "x", "slug": "melle"}], INDEX) == 0


def test_bestand_behaelt_betreff_link_im_horizont():
    # Zwei gleich alte Kandidaten: die Regel wählt keinen, aber der bestehende
    # Link zeigt auf einen davon und bleibt stehen.
    idx = TV.baue_index([_os("1", "Sponsoring", "2026-09-01"),
                         _os("2", "Sponsoring", "2026-09-01")])
    s = _sitzung("oparla", "2026-09-29",
                 [_top(betreff="Sponsoring", vorlage_id="oparla:2")])
    assert TV.verknuepfe_bestand([s], idx) == 0
    assert s["tops"][0]["vorlage_id"] == "oparla:2"


def test_bestand_mit_leerem_index_aendert_nichts():
    # Ein leerer Index heißt „nicht geladen", nicht „keine Vorlagen". Sonst
    # nähme der Bestandslauf jeden Musterstädter Betreff-Link zurück.
    s = _sitzung("oparla", "2026-09-29",
                 [_top(betreff="Wirtschaftsplan", vorlage_id="oparla:9171375")])
    assert TV.verknuepfe_bestand([s], TV.baue_index([])) == 0
    assert s["tops"][0]["vorlage_id"] == "oparla:9171375"


def test_bestand_behaelt_link_auf_vorlage_die_der_index_nicht_kennt():
    s = _sitzung("oparla", "2026-09-29",
                 [_top(betreff="Unbekannt", vorlage_id="oparla:777")])
    assert TV.verknuepfe_bestand([s], WIEDERKEHREND) == 0
    assert s["tops"][0]["vorlage_id"] == "oparla:777"
