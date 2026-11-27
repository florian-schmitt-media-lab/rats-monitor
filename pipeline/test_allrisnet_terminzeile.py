"""ALLRIS net: Terminzeile mit Öffentlichkeitsvermerk gehört zur Station.

Fliederstedt schreibt die Terminzeile der Beratungsfolge als „öffentliche Sitzung
des Hauptausschusses". `parse_beratungsfolge` erkannte nur „Sitzung des/der"
am Anfang und legte eine zweite, halbe Station an: eine Phantomstation und
eine Station ohne Termin. Derselbe Fehler war vorher schon in ALLRIS classic
behoben worden, der Geschwister-Parser blieb stehen.
"""
import pytest

from scrape_vorlagen import parse_beratungsfolge


def _tabelle(*zeilen):
    kopf = "<tr><th>Status</th><th>Datum</th><th>Gremium</th><th>Beschluss</th></tr>"
    rumpf = "".join(
        "<tr>" + "".join(f"<td>{z}</td>" for z in zeile) + "</tr>" for zeile in zeilen)
    return f"<html><body><table>{kopf}{rumpf}</table></body></html>"


@pytest.mark.parametrize("terminzeile", [
    "Sitzung des Hauptausschusses",
    "öffentliche Sitzung des Hauptausschusses",
    "nichtöffentliche Sitzung des Hauptausschusses",
    "öffentliche/nichtöffentliche Sitzung des Hauptausschusses",
])
def test_terminzeile_haengt_an_der_laufenden_station(terminzeile):
    html = _tabelle(
        ("Vorberatung", "", "Hauptausschuss", "Vorberatung"),
        ("", "08.10.2026", terminzeile, "ungeändert beschlossen"),
        ("Entscheidung", "", "Ratsversammlung der Stadt Fliederstedt", "Entscheidung"),
    )
    assert parse_beratungsfolge(html) == [
        {"gremium": "Hauptausschuss", "sitzungsdatum": "2026-10-08",
         "status": "Vorberatung", "beschluss": "ungeändert beschlossen"},
        {"gremium": "Ratsversammlung der Stadt Fliederstedt", "sitzungsdatum": None,
         "status": "Entscheidung", "beschluss": None},
    ]


def test_terminzeile_ohne_station_wird_eigene_station_ohne_vermerk():
    html = _tabelle(("", "08.10.2026", "öffentliche Sitzung des Hauptausschusses", ""))
    assert parse_beratungsfolge(html) == [
        {"gremium": "Hauptausschusses", "sitzungsdatum": "2026-10-08",
         "status": None, "beschluss": None},
    ]


def test_gremium_mit_oeffentlich_im_namen_bleibt_station():
    html = _tabelle(("Kenntnisnahme", "", "Öffentlichkeitsausschuss", "Kenntnisnahme"))
    assert parse_beratungsfolge(html)[0]["gremium"] == "Öffentlichkeitsausschuss"


# ---------------------------------------------------------------------------
# Bestands-Reparatur (repair_beratungsfolge, ALLRIS-net-Zweig)
# ---------------------------------------------------------------------------
def test_reparatur_liest_fliederstedts_detailseiten_neu(monkeypatch):
    import adapter_allrisnet as AN
    import repair_beratungsfolge as RB
    from tests import portal_cfgs as PC
    PC.einsetzen(monkeypatch, AN)

    seiten = []

    def seite(session, cfg, pfad):
        seiten.append(pfad)
        return _tabelle(
            ("Vorberatung", "", "Hauptausschuss", "Vorberatung"),
            ("", "08.10.2026", "öffentliche Sitzung des Hauptausschusses", ""),
        )

    monkeypatch.setattr(AN, "_seite", seite)
    recs = [{"slug": "allrisnetd", "source_id": "9178145"},
            {"slug": "allrisneth", "source_id": "1"}]
    out = RB._allrisnet_neu_lesen(None, recs, "allrisnetd")
    assert seiten == ["vo020?VOLFDNR=9178145"]
    assert out == {"allrisnetd:9178145": [
        {"gremium": "Hauptausschuss", "sitzungsdatum": "2026-10-08",
         "status": "Vorberatung", "beschluss": None}]}


def test_reparatur_schreibt_nur_die_beratungsfolge_per_cas():
    """Der Sidecar wurde am Laufanfang gelesen; schreibt ein Stundenlauf ihn
    danach (z.B. neue Anlage), darf die Reparatur das nicht zurückdrehen."""
    import json
    import repair_beratungsfolge as RB
    from fake_gcs import FakeBucket

    key = "allrisnetd/meta/1.json"
    bucket = FakeBucket({key: json.dumps({"id": "allrisnetd:1", "beratungen": [],
                                          "dokumente": ["alt", "neu"]})})
    neu = [{"gremium": "Hauptausschuss", "sitzungsdatum": "2026-10-08"}]
    RB.schreibe_beratungen(bucket, key, neu)
    stand = json.loads(bucket.get_blob(key).download_as_bytes())
    assert stand == {"id": "allrisnetd:1", "beratungen": neu, "dokumente": ["alt", "neu"]}
