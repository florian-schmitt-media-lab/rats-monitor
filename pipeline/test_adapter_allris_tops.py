"""Tests für die ALLRIS-classic-Tagesordnung und den Kalender-Export (Paket B2).

Reine Funktionen gegen eingefrorene Fixtures (docs/b-recon-tops.md §2), kein Netz.
"""
import os
from datetime import date

import pytest

import adapter_allris as AL
import s3sitzungen

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BASE = "https://kis.lkos.de/bi/"

B1_FELDER = {"nummer", "betreff", "oeffentlich", "reihenfolge",
             "vorlage_source_id", "vorlagennummer", "beschlussart", "bemerkung"}


def _fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def tops():
    """Kreistag 29.06.2026 (SILFDNR 1540): 56 TOPs, davon 5 maskierte N-TOPs."""
    return AL.parse_tops_tagesordnung(_fx("allris_to010_kreistag_nichtoeff.html"))


def test_schema_und_reihenfolge(tops):
    assert len(tops) == 56
    for t in tops:
        assert B1_FELDER <= set(t)
    assert [t["reihenfolge"] for t in tops] == list(range(56))


def test_nummer_kommt_aus_dem_link_nicht_aus_der_zelle(tops):
    """`td.tonr` enthält zusätzlich einen Tooltip-Span „Auswählen" — die Nummer
    steht im `<a>`. Das Ö/N-Präfix ist Teil der Anzeige und bleibt stehen."""
    assert tops[0]["nummer"] == "Ö 1"
    assert tops[1]["nummer"] == "Ö 1.1"
    assert "Auswählen" not in " ".join(t["nummer"] or "" for t in tops)


def test_oeffentlichkeit_aus_dem_nummern_praefix(tops):
    """ALLRIS ist die einzige Familie, die nichtöffentliche TOPs überhaupt zeigt."""
    nach_nr = {t["nummer"]: t for t in tops}

    assert nach_nr["Ö 1"]["oeffentlich"] is True
    assert nach_nr["N 31"]["oeffentlich"] is False
    assert sum(1 for t in tops if t["oeffentlich"] is False) == 5


def test_maskierter_nichtoeffentlicher_top_bleibt_maskiert(tops):
    """Der Betreff ist in der Quelle wörtlich „(nichtöffentlich)". Nichts
    nachladen, nichts erfinden — die Maskierung ist die Wahrheit der Quelle."""
    top = next(t for t in tops if t["nummer"] == "N 31.2")

    assert top["betreff"] == "(nichtöffentlich)"
    assert top["vorlage_source_id"] is None


def test_vorlagen_kennung_und_nummer(tops):
    top = next(t for t in tops if t["nummer"] == "Ö 5")

    assert top["vorlage_source_id"] == "3974"
    assert top["vorlagennummer"] == "VO/2026/154"
    assert top["vorlage_id"] is None
    assert sum(1 for t in tops if t["vorlage_source_id"]) == 32


def test_beschlussart_und_bemerkung_bleiben_leer(tops):
    assert all(t["beschlussart"] is None and t["bemerkung"] is None for t in tops)


def test_rein_oeffentliche_sitzung():
    tops = AL.parse_tops_tagesordnung(_fx("allris_lkos_to010.html"))

    assert len(tops) == 11
    assert all(t["oeffentlich"] is True for t in tops)
    assert tops[0]["betreff"] == "Sitzungseröffnung"


def test_markerseite_ohne_tagesordnung_ist_leer():
    """„Keine Information verfügbar" kommt mit HTTP 200 — bei künftigen Sitzungen
    der Normalfall, solange die Tagesordnung nicht freigegeben ist."""
    assert AL.parse_tops_tagesordnung(_fx("allris_to010_kuenftig.html")) == []


def test_index_schema_uebernimmt_die_tops(tops):
    top = next(t for t in tops if t["nummer"] == "Ö 5")

    ir = s3sitzungen._top_for_index(top, top["reihenfolge"])

    assert set(ir) == set(s3sitzungen._TOP_FELDER)
    assert ir["vorlage_source_id"] == "3974"


# ---------------------------------------------------------------------------
# Kalender: vCalendar-Export (der EINZIGE Weg zu künftigen SILFDNRs)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def termine():
    with open(os.path.join(FIX, "allris_si010_export_kuenftig.ics"), "rb") as f:
        return AL.parse_kalender_ics(f.read(), BASE)


def test_export_liefert_alle_termine(termine):
    assert len(termine) == 65


def test_uid_ist_die_silfdnr(termine):
    """`UID:ALLRIS-Sitzung-<n>` — `<n>` ist der SILFDNR, mit dem to010_r arbeitet.
    Die si018-Übersicht trägt für künftige Sitzungen gar keinen Link."""
    erste = termine[0]

    assert erste["source_id"] == "1685"
    assert erste["detail_url"] == BASE + "to010_r.asp?SILFDNR=1685"
    assert erste["dokumente"] == []


def test_zeiten_werden_nach_berlin_gerechnet(termine):
    """DTSTART steht in UTC. 20260813T140000Z ist 16:00 MESZ — ohne Umrechnung
    kippt eine Abendsitzung nahe Mitternacht auf den Vortag."""
    assert termine[0]["sitzungsdatum"] == "2026-08-13"
    kreistag = [t for t in termine if "Kreistages" in (t["gremium"] or "")]
    assert [t["sitzungsdatum"] for t in kreistag] == [
        "2026-09-28", "2026-11-02", "2026-12-14"]


def test_umlaute_werden_repariert(termine):
    """Der Export mischt UTF-8- und latin-1-Bytes. Ungerichtet dekodiert stünde
    hier „OsnabrÃ¼ck" im Gremiumsnamen und damit auch im Index."""
    namen = [t["gremium"] for t in termine]

    assert any("Landkreises Osnabrück" in n for n in namen)
    assert not any("Ã" in n for n in namen)


def test_kalender_ohne_events_ist_leer():
    assert AL.parse_kalender_ics(b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", BASE) == []


def test_fensterformat_der_export_url():
    assert AL.kalender_export_url(BASE, date(2026, 8, 11), date(2026, 12, 31)) == (
        BASE + "si010_r.asp?kaldatvonbis=11.08.2026-31.12.2026"
        "&selfAction=Inhalte%20exportieren")


def test_export_liefert_uhrzeit_und_ort(termine):
    """LOCATION wurde schon immer gelesen, die Uhrzeit aus DTSTART bisher
    weggeworfen. Beides steht in UTC bzw. roh im Export — 20260813T140000Z ist
    16:00 MESZ, und ohne die Umrechnung stuende hier die falsche Anfangszeit."""
    assert termine[0]["uhrzeit"] == "16:00"
    assert all(t["uhrzeit"] is None or len(t["uhrzeit"]) == 5 for t in termine)
    # Nicht jede Sitzung hat einen gepflegten Ort — 42 der 65 Termine haben einen.
    mit_ort = [t for t in termine if t["ort"]]
    assert len(mit_ort) == 42
    assert mit_ort[0]["ort"] == "1048 - Besprechungsraum"
