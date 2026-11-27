"""regisafe-Portale e und f: Kommune je Gremium, Vorlagenart, Beratungsfolge.

Zwei regisafe-Testportale (eine Einzelgemeinde, eine Samtgemeinde); ihre
Parser-Tests laufen über die Test-cfgs `regisafee` und `regisafef` aus
tests/portal_cfgs.py. Gremien, Orte, Daten und Koordinaten sind erfunden.
Kein Netz.
"""
import pytest

import adapter_regisafe as RG
from tests import portal_cfgs as PC


@pytest.mark.parametrize("gremium, kommune", [
    # regisafef schreibt die Mitgliedsgemeinde in Klammern hinter das Gremium.
    ("Gemeinderat (Gemeinde Lerchenfeld)", "Gemeinde Lerchenfeld"),
    ("Gemeinderat (Flecken Kranichsee)", "Flecken Kranichsee"),
    ("Schul-, Sport- und Kulturausschuss (Gemeinde Wiesengrund)", "Gemeinde Wiesengrund"),
    ("Ausschuss für Feuerwehr und Ordnung (Samtgemeinde Musterbrunn)",
     "Samtgemeinde Musterbrunn"),
    ("Samtgemeinderat", "Samtgemeinde Musterbrunn"),
    ("Betriebsausschuss Abwasser", "Samtgemeinde Musterbrunn"),
])
def test_regisafef_gremium_findet_seine_mitgliedsgemeinde(gremium, kommune):
    assert RG.kommune_fuer_gremium(PC.cfg("regisafef"), gremium) == kommune


def test_regisafee_ist_eine_einzelne_gemeinde():
    assert RG.kommune_fuer_gremium(PC.cfg("regisafee"), "Gemeinderat") == \
        "Gemeinde Musterwald"


# ---------------------------------------------------------------------------
# „Sitzungsvorlage" ist dort die Beschlussvorlage (Registry-Karte
# `vorlagenart_karte`).
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("slug", ["regisafee", "regisafef"])
def test_regisafe_sitzungsvorlage_ist_dort_beschlussvorlage(slug):
    assert RG.vorlagenart(PC.cfg(slug), "Sitzungsvorlage") == "Beschlussvorlage"
    assert RG.vorlagenart(PC.cfg(slug), "Änderungsantrag") == "Änderungsantrag"


def test_regisafe_karte_gilt_nur_wo_sie_steht():
    assert RG.vorlagenart(PC.cfg("regisafea"), "Sitzungsvorlage") == "Sitzungsvorlage"


# ---------------------------------------------------------------------------
# regisafe: zwei weitere Layouts der Beratungsfolge auf Seite 1 des PDFs
# (Zeilen in der Form, wie `_pdf_zeilen` sie liefert)
# ---------------------------------------------------------------------------
_REGISAFEE = [
    [(72.0, "Beratungsfolge:")],
    [(78.5, "Nr."), (98.4, "Sitzungskennung"), (236.1, "Datum"), (318.9, "Status"),
     (402.2, "Beratungszweck"), (512.7, "TOP")],
    [(78.5, "1"), (98.4, "JKS 03.03.2026"), (236.1, "03.03.2026"), (318.9, "öffentlich"),
     (402.2, "Vorberatung"), (512.7, "5")],
    [(78.5, "2"), (98.4, "VA 17.03.2026"), (236.1, "17.03.2026"), (318.9, "nicht öffentlich"),
     (402.2, "Vorberatung"), (512.7, "3")],
    [(78.5, "3"), (98.4, "GR 31.03.2026"), (236.1, "31.03.2026"), (318.9, "öffentlich"),
     (402.2, "Beschlussfassung"), (512.7, "7")],
    [(72.0, "Sachverhalt:")],
]

_REGISAFEF = [
    [(64.2, "Beratungsfolge"), (298.7, "Status"), (405.3, "Sitzungstermin")],
    [(64.2, "Ausschuss für Feuerwehr und Ordnung"), (298.7, "öffentlich"), (405.3, "09.04.2026")],
    [(64.2, "Samtgemeindeausschuss"), (298.7, "nicht öffentlich"), (405.3, "28.04.2026")],
    [(64.2, "Samtgemeinderat"), (298.7, "öffentlich"), (405.3, "14.05.2026")],
    [(60.1, "Beschlussvorschlag:")],
]


def test_regisafee_kuerzel_werden_zum_gremium():
    b = RG._beratungsfolge_aus_zeilen(_REGISAFEE, PC.cfg("regisafee")["gremium_kuerzel"])
    assert [(s["gremium"], s["sitzungsdatum"], s["status"], s["oeffentlich"]) for s in b] == [
        ("Ausschuss für Jugend, Kultur und Sport", "2026-03-03", "Vorberatung", 1),
        ("Verwaltungsausschuss", "2026-03-17", "Vorberatung", 0),
        ("Gemeinderat", "2026-03-31", "Beschlussfassung", 1),
    ]


def test_unbekanntes_kuerzel_bleibt_stehen_statt_geraten():
    b = RG._beratungsfolge_aus_zeilen(_REGISAFEE, {"GR": "Gemeinderat"})
    assert [s["gremium"] for s in b] == ["JKS", "VA", "Gemeinderat"]


def test_regisafef_layout_ohne_beratungszweck():
    b = RG._beratungsfolge_aus_zeilen(_REGISAFEF)
    assert [(s["gremium"], s["sitzungsdatum"], s["status"], s["oeffentlich"]) for s in b] == [
        ("Ausschuss für Feuerwehr und Ordnung", "2026-04-09", None, 1),
        ("Samtgemeindeausschuss", "2026-04-28", None, 0),
        ("Samtgemeinderat", "2026-05-14", None, 1),
    ]


def test_reparatur_liest_die_pdf_beratungsfolge_auch_fuer_regisafee_und_regisafef(monkeypatch):
    import repair_beratungsfolge as RB
    PC.einsetzen(monkeypatch, RG)

    class Blob:
        def download_as_bytes(self):
            return b"%PDF"

    class Bucket:
        def get_blob(self, key):
            return Blob()

    gesehen = []
    orig = RG.parse_beratungsfolge_pdf
    try:
        RG.parse_beratungsfolge_pdf = lambda pdf, kuerzel=None: gesehen.append(kuerzel) or [{"gremium": "GR"}]
        recs = [{"slug": "regisafee", "source_id": "1"}, {"slug": "regisafef", "source_id": "2"},
                {"slug": "aurich", "source_id": "3"}]
        out = RB._regisafe_neu_lesen(Bucket(), recs)
    finally:
        RG.parse_beratungsfolge_pdf = orig
    assert set(out) == {"regisafee:1", "regisafef:2"}
    assert PC.cfg("regisafee")["gremium_kuerzel"] in gesehen
