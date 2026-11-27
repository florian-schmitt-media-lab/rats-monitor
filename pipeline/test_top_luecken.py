"""Der Wächter über die Fälle, die bei der Abnahme kein Original hatten.

Die TOP-Abnahme vom 11.08.2026 konnte einige Dinge nur am eingefrorenen Fixture
belegen, weil es in keiner Kommune ein echtes Beispiel gab:

  1. nichtöffentliche TOP-Zeilen der Session-Familie,
  2. Tagesordnungen von regisafe und ALLRIS classic (Landkreis).

Statt darauf zu warten, dass jemand zufällig darüber stolpert, meldet dieser
Wächter den ERSTEN echten Fall per Mail — mit Kommune, Gremium und Sitzung, so
dass die Nachprüfung eine Viertelstunde dauert statt eines Suchtags. Er läuft im
Sitzungskalender-Job mit; ein eigener Job wäre für drei Zeilen Vergleich zu viel
Infrastruktur.
"""

import adapter_regisafe
import top_luecken as TL
from tests import portal_cfgs as PC


def _sitzung(slug="melle", tops=None, **kw):
    return dict({
        "slug": slug,
        "source_id": "8188",
        "stadt": "Melle",
        "gremium": "Ortsrat Melle-Mitte",
        "sitzungsdatum": "2026-08-13",
        "detail_url": "https://session.melle.info/si0057.php?__ksinr=8188",
        "tops": tops if tops is not None else [],
    }, **kw)


def _top(nummer="Ö 1", oeffentlich=True):
    return {"nummer": nummer, "betreff": "Bauleitplanung",
            "oeffentlich": oeffentlich, "reihenfolge": 0}


# --- Erkennung -----------------------------------------------------------

def test_findet_nichtoeffentlichen_top_der_session_familie():
    s = _sitzung(tops=[_top(), _top("N 2", oeffentlich=False)])

    faelle = TL.offene_faelle([s])

    assert faelle["nichtoeffentlich_session"]["gremium"] == "Ortsrat Melle-Mitte"


def test_meldet_die_erste_regisafe_tagesordnung_ueberhaupt(monkeypatch):
    # Bei regisafe fehlt nicht die Nichtöffentlichkeit, sondern JEDE
    # Tagesordnung: der Parser lief bisher nur gegen Fixtures.
    PC.einsetzen(monkeypatch, adapter_regisafe)
    s = _sitzung(slug="regisafea", stadt="Musterstadt", tops=[_top()])

    assert TL.offene_faelle([s])["erste_regisafe_tagesordnung"]["slug"] == "regisafea"


def test_meldet_die_erste_allris_tagesordnung_ueberhaupt():
    s = _sitzung(slug="lkos", stadt="Landkreis Osnabrück", tops=[_top()])

    assert TL.offene_faelle([s])["erste_allris_tagesordnung"]["slug"] == "lkos"


def test_ohne_tops_ist_nichts_offen():
    assert all(v is None for v in TL.offene_faelle([_sitzung()]).values())


def test_oeffentliche_tops_loesen_keinen_fall_aus():
    faelle = TL.offene_faelle([_sitzung(tops=[_top(), _top("Ö 2")])])

    assert faelle["nichtoeffentlich_session"] is None


def test_unbekannter_slug_wird_ignoriert_statt_zu_werfen():
    assert all(v is None for v in TL.offene_faelle(
        [_sitzung(slug="gibtsnicht", tops=[_top(oeffentlich=False)])]).values())


def test_fehlendes_oeffentlich_feld_gilt_nicht_als_nichtoeffentlich():
    # `None` heißt „steht nicht in der Quelle", nicht „nichtöffentlich".
    # Andersherum meldete der Wächter beim ersten Adapter ohne dieses Feld.
    s = _sitzung(tops=[{"nummer": "1", "betreff": "X", "oeffentlich": None}])

    assert TL.offene_faelle([s])["nichtoeffentlich_session"] is None


# --- Nur einmal melden ---------------------------------------------------

def test_schon_gemeldete_faelle_kommen_nicht_wieder():
    s = _sitzung(tops=[_top("N 2", oeffentlich=False)])
    gefunden = TL.offene_faelle([s])

    assert TL.neue_faelle(gefunden, {}) == {"nichtoeffentlich_session"}
    assert TL.neue_faelle(gefunden, {"nichtoeffentlich_session": "2026-08-11"}) == set()


def test_gemeldet_vermerken_haelt_alte_eintraege():
    stand = TL.merke_gemeldet({"erste_regisafe_tagesordnung": "2026-01-01"},
                              {"nichtoeffentlich_session"}, "2026-08-11")

    assert stand == {"erste_regisafe_tagesordnung": "2026-01-01",
                     "nichtoeffentlich_session": "2026-08-11"}


# --- Bericht -------------------------------------------------------------

def test_bericht_nennt_kommune_gremium_und_quelle():
    s = _sitzung(tops=[_top("N 2", oeffentlich=False)])
    betreff, text = TL.bericht(TL.offene_faelle([s]), {"nichtoeffentlich_session"})

    assert "nichtöffentlich" in betreff.lower()
    assert "Ortsrat Melle-Mitte" in text
    assert "https://session.melle.info/si0057.php?__ksinr=8188" in text
    assert "2026-08-13" in text
