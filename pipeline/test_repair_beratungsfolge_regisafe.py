"""Beratungsfolge der regisafe-AEMTER aus ihrer Sitzung ableiten.

Musterstadt traegt den Block im Vorlagen-PDF, die drei Aemter drucken ihn
nicht: keine ihrer Vorlagen hatte eine Beratungsfolge. Belegt ist die Station trotzdem — die Vorlage haengt an genau
einer Sitzung, und deren Gremium und Datum stehen in `sitzungen.json`.
"""
import repair_beratungsfolge as R


SITZUNG = {
    "slug": "regisafec", "source_id": "197232",
    "gremium": "01 - Haupt- und Finanzausschuss des Amtes",
    "sitzungsdatum": "2026-11-23", "oeffentlich": 1,
}


def _vorlage(**kw):
    r = {"slug": "regisafec", "source_id": "9158951", "beratungen": [],
         "detail_url": "https://regisafe-c.example.org/web/"
                       "ratsinformation/sitzungen?sitzungId=197232"}
    r.update(kw)
    return r


# ---------------------------------------------------------------------------
# 1) Die Sitzungs-Id steckt in der detail_url
# ---------------------------------------------------------------------------
def test_sitzungs_id_aus_der_detail_url():
    assert R.sitzungs_id(_vorlage()["detail_url"]) == "197232"
    assert R.sitzungs_id("https://x/web/ratsinformation/sitzungen") is None
    assert R.sitzungs_id(None) is None


# ---------------------------------------------------------------------------
# 2) Die abgeleitete Station traegt NUR, was belegt ist
# ---------------------------------------------------------------------------
def test_station_traegt_gremium_und_datum_der_sitzung():
    (st,) = R.station_aus_sitzung(SITZUNG)
    assert st["gremium"] == "01 - Haupt- und Finanzausschuss des Amtes"
    assert st["sitzungsdatum"] == "2026-11-23"
    # Weder Behandlungsabsicht noch Ergebnis sind bekannt — und ein erfundenes
    # Ergebnis waere genau die falsche Tatsachenbehauptung, die der
    # Beschluss-Status vermeidet.
    assert st["status"] is None and st["beschluss"] is None


def test_ohne_gremium_oder_datum_entsteht_keine_station():
    assert R.station_aus_sitzung({**SITZUNG, "gremium": None}) == []
    assert R.station_aus_sitzung({**SITZUNG, "sitzungsdatum": None}) == []


# ---------------------------------------------------------------------------
# 3) Der Join ueber den Bestand
# ---------------------------------------------------------------------------
def test_join_findet_die_sitzung_der_vorlage():
    fix = R.beratungen_aus_sitzungen([_vorlage()], [SITZUNG])
    assert fix == {"regisafec:9158951": R.station_aus_sitzung(SITZUNG)}


def test_eine_gefuellte_beratungsfolge_wird_nie_ersetzt():
    """Musterstadt liest seine Stationen aus dem PDF — die sind vollstaendig,
    die abgeleitete waere mit EINER Station aermer."""
    voll = _vorlage(beratungen=[{"gremium": "Rat", "sitzungsdatum": "2026-01-01"}])
    assert R.beratungen_aus_sitzungen([voll], [SITZUNG]) == {}


def test_ohne_passende_sitzung_kein_treffer():
    fremd = {**SITZUNG, "source_id": "999999"}
    assert R.beratungen_aus_sitzungen([_vorlage()], [fremd]) == {}


def test_die_sitzung_muss_zur_selben_kommune_gehoeren():
    """Die sitzungId ist nur INNERHALB eines Portals eindeutig."""
    andere = {**SITZUNG, "slug": "regisafeb"}
    assert R.beratungen_aus_sitzungen([_vorlage()], [andere]) == {}
