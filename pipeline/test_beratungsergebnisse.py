"""Tests für das additive Nachtragen der Sitzungsergebnisse.

Kein Netz, kein GCS: reine Arbeit auf einem Sidecar-Record.
"""

import beratungsergebnisse as BE

C = "https://oparl-a.example.org/oparl/consultations/"


def _rec(*beratungen):
    return {"slug": "oparla", "source_id": "4711",
            "beratungen": [dict(b) for b in beratungen]}


def _st(nr, beschluss=None, datum="2025-10-14"):
    return {"gremium": "Ausschuss", "sitzungsdatum": datum, "status": "Entscheidung",
            "beschluss": beschluss, "oeffentlich": None,
            "_consultation": f"{C}{nr}", "_meeting": None}


class TestFuelleErgebnisse:
    def test_traegt_das_ergebnis_an_der_passenden_station_nach(self):
        rec = _rec(_st("5517"))
        assert BE.fuelle_ergebnisse(rec, {f"{C}5517": "ungeändert beschlossen"}) == 1
        assert rec["beratungen"][0]["beschluss"] == "ungeändert beschlossen"

    def test_ersetzt_ein_vorhandenes_label_nicht(self):
        # „Additiv, nie ersetzend": was schon dasteht, stammt entweder aus dem
        # HTML-Scraper oder aus einem früheren Lauf. Eine spätere Korrektur der
        # Quelle wird bewusst nicht durchgereicht — ein ersetzender Lauf macht
        # still Bestand kaputt.
        rec = _rec(_st("5517", beschluss="vertagt"))
        assert BE.fuelle_ergebnisse(rec, {f"{C}5517": "ungeändert beschlossen"}) == 0
        assert rec["beratungen"][0]["beschluss"] == "vertagt"

    def test_ein_leerer_kartenwert_setzt_nichts(self):
        rec = _rec(_st("5517"))
        assert BE.fuelle_ergebnisse(rec, {f"{C}5517": ""}) == 0
        assert rec["beratungen"][0]["beschluss"] is None

    def test_station_ohne_join_schluessel_bleibt_unberuehrt(self):
        # Alt-Scraper-Sidecars und alle HTML-Quellen tragen kein `_consultation`
        # und ihr Label ohnehin schon.
        rec = _rec({"gremium": "Rat", "sitzungsdatum": "2025-10-14",
                    "status": None, "beschluss": None, "oeffentlich": None})
        assert BE.fuelle_ergebnisse(rec, {f"{C}5517": "vertagt"}) == 0
        assert rec["beratungen"][0]["beschluss"] is None

    def test_zaehlt_nur_die_wirklich_gefuellten_stationen(self):
        rec = _rec(_st("5517"), _st("5402"), _st("9999", beschluss="vertagt"))
        n = BE.fuelle_ergebnisse(rec, {f"{C}5517": "vertagt",
                                       f"{C}9999": "abgelehnt"})
        assert n == 1

    def test_leerer_record_wirft_nicht(self):
        assert BE.fuelle_ergebnisse({}, {f"{C}1": "vertagt"}) == 0
        assert BE.fuelle_ergebnisse(_rec(_st("1")), {}) == 0


GK = "ausschuss für bauen, planen und umwelt"


def _vorlage(*beratungen):
    return {"id": "oparla:4711", **_rec(*beratungen)}


def _bauausschuss(nr, datum, beschluss=None):
    return {**_st(nr, beschluss=beschluss, datum=datum),
            "gremium": "Ausschuss für Bauen, Planen und Umwelt"}


class TestFuelleUeberTopNamen:
    """Zweiter Weg: TOPs ohne consultation-Referenz, aufgelöst über den Namen
    (beratungstermine.ergebnisse_aus_meetings). Beispiel: eine Vorlage, im
    Bauausschuss am 09.09.2025 vertagt, am 14.10.2025 ungeändert beschlossen."""

    def test_traegt_das_ergebnis_ueber_gremium_und_termin_nach(self):
        rec = _vorlage(_bauausschuss("5402", "2025-09-09"), _bauausschuss("5517", "2025-10-14"))
        n = BE.fuelle_ergebnisse(
            rec, {f"{C}5517": "ungeändert beschlossen"},
            {("oparla:4711", GK, "2025-09-09"): "vertagt"})
        assert n == 2
        assert [b["beschluss"] for b in rec["beratungen"]] == [
            "vertagt", "ungeändert beschlossen"]

    def test_consultation_schlaegt_top_namen(self):
        rec = _vorlage(_bauausschuss("5517", "2025-10-14"))
        BE.fuelle_ergebnisse(rec, {f"{C}5517": "ungeändert beschlossen"},
                             {("oparla:4711", GK, "2025-10-14"): "vertagt"})
        assert rec["beratungen"][0]["beschluss"] == "ungeändert beschlossen"

    def test_station_ohne_termin_bekommt_nichts(self):
        rec = _vorlage(_bauausschuss("5402", None))
        assert BE.fuelle_ergebnisse(
            rec, {}, {("oparla:4711", GK, "2025-09-09"): "vertagt"}) == 0

    def test_zwei_stationen_desselben_gremiums_am_selben_tag_bekommen_nichts(self):
        rec = _vorlage(_bauausschuss("1", "2025-09-09"), _bauausschuss("2", "2025-09-09"))
        assert BE.fuelle_ergebnisse(
            rec, {}, {("oparla:4711", GK, "2025-09-09"): "vertagt"}) == 0

    def test_ersetzt_ein_vorhandenes_label_nicht(self):
        rec = _vorlage(_bauausschuss("1", "2025-09-09", beschluss="abgelehnt"))
        assert BE.fuelle_ergebnisse(
            rec, {}, {("oparla:4711", GK, "2025-09-09"): "vertagt"}) == 0
        assert rec["beratungen"][0]["beschluss"] == "abgelehnt"
