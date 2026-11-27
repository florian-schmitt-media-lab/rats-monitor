"""Geplanter Sitzungsbeginn aus der EINLADUNG.

Nach der Sitzung zeigen alle RIS nur noch den tatsächlichen Beginn aus dem
Protokoll. Die Einladung ist dann die einzige Quelle für den Plan. Die Texte
unten bilden Einladungs-Sidecars nach, je RIS-Familie eine Form.
"""
import sitzungszeiten as SZ


def test_oparl_einladung_nennt_die_zeit_hinter_dem_datum():
    """Nach der Sitzung nennt das RIS den tatsächlichen Beginn, die Einladung
    den geplanten."""
    text = ("Gemeinde Musterstadt Einladung zur Sitzung des Bauausschusses "
            "Termin und Ort: Dienstag, 10.02.2026, 18:30 Uhr Bürgerhaus, großer Saal")
    assert SZ.uhrzeit_aus_einladung(text, "2026-02-10") == "18:30"


def test_ausgeschriebener_monat_und_punkt_als_trenner():
    assert SZ.uhrzeit_aus_einladung(
        "Die nächste Sitzung findet am Montag, dem 21. September 2026, ab 19:00 Uhr "
        "Saal am Kliff statt", "2026-09-21") == "19:00"
    assert SZ.uhrzeit_aus_einladung(
        "Einladung zur öffentlichen Sitzung des Ortsrates Eielstädt am Montag, "
        "24.08.2026, 19.00 Uhr im Feuerwehrgerätehaus", "2026-08-24") == "19:00"
    assert SZ.uhrzeit_aus_einladung(
        "Am Dienstag, 6. März 2026,\n18:30 Uhr, findet", "2026-03-06") == "18:30"


def test_zeitspanne_nennt_den_beginn():
    """Bürgerforen und Ortstermine: „von 17:00 bis 19:00 Uhr" — Beginn ist 17:00."""
    for text in ("am 29.04.2026 von 17:00 bis 19:00 Uhr",
                 "am 29.04.2026, 17.00 - 19.30 Uhr",
                 "am 29.04.2026, 17:00–ca. 19:00 Uhr"):
        assert SZ.uhrzeit_aus_einladung(text, "2026-04-29") == "17:00", text


def test_zweistelliges_jahr():
    assert SZ.uhrzeit_aus_einladung(
        "zur 27. Sitzung am Dienstag, dem 15.09.26, um 19:30 Uhr", "2026-09-15") == "19:30"


def test_zeit_vor_dem_sitzungsdatum_zaehlt_nicht():
    """Manche Portale drucken die Öffnungszeiten des Rathauses in den Briefkopf; ein
    Briefdatum oder ein älterer Sitzungsverweis steht ebenfalls davor."""
    text = ("Öffnungszeiten: Mo. 8:00 - 12:30 Uhr 14:00 - 17:30 Uhr "
            "Genehmigung der Niederschrift vom 12.03.2026, 18:00 Uhr "
            "Einladung zur Sitzung am Donnerstag, 26.03.2026, um 19:30 Uhr")
    assert SZ.uhrzeit_aus_einladung(text, "2026-03-26") == "19:30"


def test_ohne_datum_oder_zu_weit_weg_keine_zeit():
    assert SZ.uhrzeit_aus_einladung("Beginn: 19:00 Uhr", "2026-03-26") is None
    weit = "am 26.03.2026 " + "x" * 200 + " 19:00 Uhr"
    assert SZ.uhrzeit_aus_einladung(weit, "2026-03-26") is None
    assert SZ.uhrzeit_aus_einladung("", "2026-03-26") is None
    assert SZ.uhrzeit_aus_einladung("am 26.03.2026, 19:00 Uhr", None) is None


def test_ein_beschrifteter_beginn_darf_hinter_ort_und_tagesordnung_stehen():
    """Die Zeit steht weit hinter dem Datum, aber ausdrücklich als „Beginn".
    Ohne diese Stufe blieben solche Sitzungen ohne Uhrzeit, obwohl die
    Einladung im Bucket liegt."""
    text = ("Der Ortsrat Nord tritt am Donnerstag, 12.03.2026, zu seiner "
            "nächsten Sitzung zusammen. Ort: Dorfgemeinschaftshaus, Saal im "
            "Obergeschoss. Die Tagesordnung folgt unten. (Beginn: 19:30 Uhr) "
            "1 Begrüßung 2 Protokoll")
    assert SZ.uhrzeit_aus_einladung(text, "2026-03-12") == "19:30"



def test_eine_unbeschriftete_zeit_weit_hinter_dem_datum_bleibt_aussen_vor():
    """Die zweite Stufe gilt nur für das Wort „Beginn": weiter hinten stehen
    Tagesordnungspunkte mit eigenen Uhrzeiten."""
    text = "am 26.03.2026 " + "x" * 200 + " TOP 4 Ortstermin 16:30 Uhr"
    assert SZ.uhrzeit_aus_einladung(text, "2026-03-26") is None


def test_mitternacht_ist_keine_plan_zeit():
    assert SZ.uhrzeit_aus_einladung("am 26.03.2026, 00:00 Uhr", "2026-03-26") is None


def test_widersprechende_einladungen_schweigen():
    a = "am 26.03.2026, 19:00 Uhr"
    b = "am 26.03.2026, 19:30 Uhr"
    assert SZ.plan_zeit([a, "", a], "2026-03-26") == "19:00"
    assert SZ.plan_zeit([a, b], "2026-03-26") is None
    assert SZ.plan_zeit(["kein Treffer"], "2026-03-26") is None


# --- der Pass über den Index ------------------------------------------------
from datetime import date

import pytest

import s3sitzungen
from fake_gcs import FakeBucket

HEUTE = date(2026, 9, 23)


def _sitzung(sid, datum, uhrzeit=None, einladung=True):
    docs = [{"doktyp": "einladung", "label": "Bekanntmachung",
             "s3_key": f"oparla/sitzungen/{sid}/einladung_{sid}1.pdf"}] \
        if einladung else []
    rec = {"slug": "oparla", "stadt": "Musterstadt", "source_id": sid,
           "gremium": "Schul- und Sportausschuss", "sitzungsdatum": datum,
           "dokumente": docs}
    if uhrzeit:
        rec["uhrzeit"] = uhrzeit
    return rec


def _texte(**je_sid):
    """Sidecar-Key -> Text, gebaut über dieselbe Ableitung wie der Pass."""
    return {f"oparla/text/sitzung__{sid}__einladung_{sid}1.txt": t
            for sid, t in je_sid.items()}


@pytest.fixture
def index(monkeypatch):
    """Bestand, wie ihn der alte Lauf hinterließ: Ist-Zeiten an vergangenen Sitzungen."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2020, 1, 1))
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [
        _sitzung("1", "2026-08-19", "17:08"),                  # Ist-Zeit, Einladung da
        _sitzung("2", "2026-08-25"),                           # Lücke, Einladung da
        _sitzung("3", "2026-09-01", "17:04", einladung=False),  # Ist-Zeit, keine Einladung
        _sitzung("4", "2026-09-02", "18:30", einladung=False),  # Viertelstunde, unentscheidbar
        _sitzung("5", "2026-10-01", "17:00"),                  # künftig: Listing gilt
    ])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: HEUTE)
    return fake


def test_plan_aus_dem_listing_schlaegt_die_einladung(index):
    """Liegt der Bestand auf der Viertelstunde, kam er vor der Sitzung aus dem
    Listing und ist der jüngere Plan (Verlegung nach Versand der Einladung)."""
    texte = _texte(**{"1": "am Mittwoch, 19.08.2026, 17:00 Uhr"})
    s3sitzungen.patch_planzeit(index, {"oparla:1": "18:00"})

    stats = SZ.run(index, heute=HEUTE, lese_text=texte.get)

    assert _idx(index)["oparla:1"] == "18:00"
    assert stats["gesetzt"] == 0


def test_sitzung_vor_dem_rueckblick_bleibt_unangetastet(index):
    texte = _texte(**{"1": "am Mittwoch, 19.08.2026, 17:00 Uhr"})

    SZ.run(index, heute=HEUTE, lese_text=texte.get, rueckblick_tage=7,
           entfernen_ist_zeiten=True)

    assert _idx(index)["oparla:1"] == "17:08"


def _idx(fake):
    return {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}


def test_nachtlauf_ersetzt_ist_zeit_und_fuellt_luecken(index):
    texte = _texte(**{"1": "am Mittwoch, 19.08.2026, 17:00 Uhr",
                      "2": "am Dienstag, 25.08.2026, 17:20 Uhr",
                      "5": "am Donnerstag, 01.10.2026, 16:00 Uhr"})

    stats = SZ.run(index, heute=HEUTE, lese_text=texte.get)

    assert _idx(index) == {"oparla:1": "17:00", "oparla:2": "17:20",
                           "oparla:3": "17:04", "oparla:4": "18:30",
                           "oparla:5": "17:00"}
    assert stats["gesetzt"] == 2 and stats["entfernt"] == {}


def test_reparatur_entfernt_unbelegte_ist_zeit_nur_mit_flag(index):
    stats = SZ.run(index, heute=HEUTE, lese_text=_texte().get,
                   entfernen_ist_zeiten=True)

    uhr = _idx(index)
    # Sitzung 1 hat eine Einladung, deren Text aber (noch) fehlt: die Ist-Zeit
    # geht trotzdem, der Nachtlauf trägt die Plan-Zeit nach, sobald er ihn hat.
    assert stats["entfernt"] == {"oparla:1": "17:08", "oparla:3": "17:04"}
    assert uhr["oparla:1"] is None and uhr["oparla:3"] is None
    assert uhr["oparla:4"] == "18:30"      # Viertelstunde: unentscheidbar, bleibt
    assert uhr["oparla:5"] == "17:00"


def test_leeres_sidecar_und_trockenlauf_schreiben_nicht(index):
    vorher = index.objects[s3sitzungen.INDEX_KEY]
    texte = _texte(**{"1": "", "2": "am Dienstag, 25.08.2026, 17:20 Uhr"})

    stats = SZ.run(index, heute=HEUTE, lese_text=texte.get, dry_run=True,
                   entfernen_ist_zeiten=True)
    assert index.objects[s3sitzungen.INDEX_KEY] is vorher
    assert stats["geplant_setzen"] == 1 and stats["geplant_entfernen"] == 2

    SZ.run(index, heute=HEUTE, lese_text=_texte(**{"1": ""}).get)
    assert index.objects[s3sitzungen.INDEX_KEY] is vorher


def test_kalender_zwischen_lesen_und_schreiben_gewinnt(index, monkeypatch):
    """Der Pass liest den Index, dann die Sidecars — dazwischen kann der
    Kalender die Lücke schon gefüllt haben. Dessen Wert bleibt."""
    gelesen = s3sitzungen.load_index(index)
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2020, 1, 1))
    s3sitzungen.merge_new(index, [_sitzung("2", "2026-08-25", "18:00")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: HEUTE)
    texte = _texte(**{"2": "am Dienstag, 25.08.2026, 17:20 Uhr"})

    SZ.run(index, sitzungen=gelesen, heute=HEUTE, lese_text=texte.get)

    assert _idx(index)["oparla:2"] == "18:00"


def test_ohne_einladung_traegt_die_tagesordnung_den_termin(monkeypatch):
    """Kirschfeld (ALLRIS classic) hängt statt einer Einladung eine
    „Tagesordnung" an die Sitzung, die inhaltlich die Bekanntmachung ist:
    „Sitzungstermin: Donnerstag, 24.09.2026, 19:00 Uhr" (2026-09-25). Ohne
    Rückfall blieben alle 57 vergangenen Sitzungen ohne Uhrzeit. Liegt eine
    Einladung vor, gilt nur sie."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2020, 1, 1))
    fake = FakeBucket()
    nur_to = _sitzung("6", "2026-08-27", einladung=False)
    nur_to["dokumente"] = [{"doktyp": "tagesordnung", "label": "Tagesordnung",
                            "s3_key": "oparla/sitzungen/6/tagesordnung_61.pdf"}]
    beides = _sitzung("7", "2026-08-28")
    beides["dokumente"].append({"doktyp": "tagesordnung", "label": "Tagesordnung",
                                "s3_key": "oparla/sitzungen/7/tagesordnung_71.pdf"})
    s3sitzungen.merge_new(fake, [nur_to, beides])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: HEUTE)
    texte = {
        "oparla/text/sitzung__6__tagesordnung_61.txt":
            "Bekanntmachung Sitzungstermin: Donnerstag, 27.08.2026, 19:00 Uhr Ort",
        "oparla/text/sitzung__7__einladung_71.txt": "am Freitag, 28.08.2026, 17:00 Uhr",
        "oparla/text/sitzung__7__tagesordnung_71.txt": "am Freitag, 28.08.2026, 18:00 Uhr",
    }
    SZ.run(fake, heute=HEUTE, lese_text=texte.get)
    assert _idx(fake) == {"oparla:6": "19:00", "oparla:7": "17:00"}
