"""Die reinen Regeln des Storyalarm-Abos (`abo_storyalarm`).

Ein Abo je Adresse: Gebiete (GebietKeys), Kategorien, „nur starke Funde"
und ein Takt (sofort ab 7 Uhr oder einmal pro Woche zu Tag und Stunde in
Europe/Berlin). Geprüft wird, was die Redakteurin merkt: welche Eingaben
abgewiesen werden, wann eine Mail fällig ist und welche Funde darin stehen.
"""
import datetime
import pathlib
import re

import pytest

import abo_storyalarm as sa
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _storyalarm_abdeckung(monkeypatch):
    """Ab Werk deckt der Storyalarm keine Kommune ab; die Tests nutzen die
    Test-Abdeckung aus tests/portal_cfgs.py."""
    PC.storyalarm_abdeckung(monkeypatch)

UTC = datetime.timezone.utc


def utc(*teile):
    return datetime.datetime(*teile, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Eingaben
# ---------------------------------------------------------------------------
def test_vollstaendige_eingabe_wird_normiert():
    normiert, fehler = sa.pruefe_eingaben({
        "gebiete": ["osnabrueck", "emsland", "osnabrueck"],
        "kategorien": ["geld", "personen"], "nur_stark": True,
        "takt": {"art": "woche", "wochentag": 1, "stunde": 8}})
    assert fehler == ""
    assert normiert == {"gebiete": ["osnabrueck", "emsland"],
                        "kategorien": ["geld", "personen"], "nur_stark": True,
                        "takt": {"art": "woche", "wochentag": 1, "stunde": 8}}


def test_ohne_kategorien_und_takt_gelten_alle_kategorien_und_sofort():
    normiert, fehler = sa.pruefe_eingaben({"gebiete": ["osnabrueck"]})
    assert fehler == ""
    assert normiert["kategorien"] == ["geld", "aufsicht", "vorhaben", "abstimmungen",
                                      "personen"]
    assert normiert["takt"] == {"art": "sofort"} and normiert["nur_stark"] is False


@pytest.mark.parametrize("daten, teil", [
    ({}, "Gebiet"),
    ({"gebiete": []}, "Gebiet"),
    ({"gebiete": ["atlantis"]}, "Gebiet"),
    ({"gebiete": "osnabrueck"}, "Gebiet"),
    ({"gebiete": ["osnabrueck"], "kategorien": []}, "Kategorie"),
    ({"gebiete": ["osnabrueck"], "kategorien": ["klatsch"]}, "Kategorie"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "taeglich"}}, "sofort"),
    ({"gebiete": ["osnabrueck"], "takt": "sofort"}, "sofort"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": 0, "stunde": 8}},
     "Wochentag"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": 8, "stunde": 8}},
     "Wochentag"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": 1, "stunde": 5}},
     "6 und 20"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": 1, "stunde": 21}},
     "6 und 20"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": True, "stunde": 8}},
     "Wochentag"),
    ({"gebiete": ["osnabrueck"], "takt": {"art": "woche", "wochentag": 1, "stunde": "8"}},
     "6 und 20"),
    ({"gebiete": ["osnabrueck"], "nur_stark": "ja"}, "starke"),
])
def test_ungueltige_eingaben_mit_lesbarer_meldung(daten, teil):
    normiert, fehler = sa.pruefe_eingaben(daten)
    assert normiert is None
    assert teil in fehler
    assert "—" not in fehler and " – " not in fehler


def test_teilaenderung_prueft_nur_was_kommt():
    normiert, fehler = sa.pruefe_eingaben({"nur_stark": True}, teil=True)
    assert (normiert, fehler) == ({"nur_stark": True}, "")
    normiert, fehler = sa.pruefe_eingaben({"kategorien": []}, teil=True)
    assert normiert is None and "Kategorie" in fehler


def test_gebiet_ohne_abdeckung_ist_erlaubt():
    """Ein Gebiet ohne Storyalarm darf im Abo stehen und liefert, sobald
    `ABDECKUNG` es aufnimmt."""
    normiert, fehler = sa.pruefe_eingaben({"gebiete": ["pinneberg"]})
    assert fehler == "" and normiert["gebiete"] == ["pinneberg"]


def test_gebiete_folgen_dem_frontend():
    """Zwilling von `GEBIETE` und `GEBIETS_LABEL` in frontend/lib/regionen.ts."""
    ts = (pathlib.Path(__file__).resolve().parent.parent / "frontend" / "lib" / "regionen.ts").read_text(
        encoding="utf-8")
    block = re.search(r"export const GEBIETE[^=]*=\s*\[(.*?)\];", ts, re.S).group(1)
    assert tuple(re.findall(r'"([a-z]+)"', block)) == sa.GEBIET_KEYS
    labels = re.search(r"export const GEBIETS_LABEL[^=]*=\s*\{(.*?)\};", ts, re.S).group(1)
    assert dict(re.findall(r'(\w+):\s*"([^"]+)"', labels)) == sa.GEBIET_LABEL


# ---------------------------------------------------------------------------
# Neues Abo
# ---------------------------------------------------------------------------
def test_neues_abo_traegt_den_vertrag():
    normiert, _ = sa.pruefe_eingaben({"gebiete": ["osnabrueck"]})
    abo = sa.neues_abo(normiert, "l.test@redaktion.example", utc(2026, 10, 12, 9, 0))
    assert abo["typ"] == "storyalarm" and abo["titel"] == "Storyalarm"
    assert abo["email"] == "l.test@redaktion.example" and abo["aktiv"] is True
    assert abo["erstellt"] == "2026-10-12T09:00:00+00:00"
    assert abo["gebiete"] == ["osnabrueck"] and abo["takt"] == {"art": "sofort"}
    assert abo["zustellung"] == {"geliefert": {}, "letzte_zustellung": None}
    assert re.fullmatch(r"[0-9a-f]{12}", abo["id"])
    assert sa.ist_storyalarm_abo(abo)
    assert not sa.ist_storyalarm_abo({"typ": "gremium"}) and not sa.ist_storyalarm_abo({})


# ---------------------------------------------------------------------------
# Fälligkeit (Europe/Berlin)
# ---------------------------------------------------------------------------
SOFORT = {"aktiv": True, "takt": {"art": "sofort"}}
MONTAG_8 = {"aktiv": True, "takt": {"art": "woche", "wochentag": 1, "stunde": 8}}


@pytest.mark.parametrize("jetzt, erwartet", [
    # Winterzeit (MEZ, UTC+1): 7 Uhr Berlin ist 6 Uhr UTC.
    (utc(2026, 1, 5, 5, 59), False),
    (utc(2026, 1, 5, 6, 0), True),
    # Sommerzeit (MESZ, UTC+2): 7 Uhr Berlin ist 5 Uhr UTC.
    (utc(2026, 7, 6, 4, 59), False),
    (utc(2026, 7, 6, 5, 0), True),
    # Tag der Umstellung auf Sommerzeit (29.03.2026): 7 Uhr ist schon MESZ.
    (utc(2026, 3, 29, 5, 0), True),
    (utc(2026, 3, 29, 4, 30), False),
])
def test_sofort_geht_ab_sieben_uhr_berliner_zeit(jetzt, erwartet):
    assert sa.faellig(SOFORT, jetzt, None) is erwartet


def test_pausiertes_abo_ist_nie_faellig():
    assert sa.faellig(dict(SOFORT, aktiv=False), utc(2026, 7, 6, 10, 0), None) is False


@pytest.mark.parametrize("jetzt, letzte, erwartet", [
    # Montag, 05.01.2026 (MEZ): 8 Uhr Berlin = 7 Uhr UTC.
    (utc(2026, 1, 5, 6, 59), None, False),
    (utc(2026, 1, 5, 7, 0), None, True),
    (utc(2026, 1, 5, 15, 0), None, True),
    # Dienstag: nicht der gewählte Tag, auch wenn Montag nichts ging.
    (utc(2026, 1, 6, 9, 0), None, False),
    # Schon in diesem Slot zugestellt.
    (utc(2026, 1, 5, 9, 0), "2026-01-05T07:00:10+00:00", False),
    # Zuletzt in der Vorwoche zugestellt.
    (utc(2026, 1, 5, 7, 0), "2025-12-29T07:00:10+00:00", True),
    # Sommerzeit: Montag, 06.07.2026, 8 Uhr Berlin = 6 Uhr UTC.
    (utc(2026, 7, 6, 5, 59), None, False),
    (utc(2026, 7, 6, 6, 0), None, True),
    (utc(2026, 7, 6, 6, 5), "2026-07-06T06:00:30+00:00", False),
    # Montag nach der Umstellung auf Winterzeit (26.10.2026).
    (utc(2026, 10, 26, 7, 0), "2026-10-19T06:00:30+00:00", True),
])
def test_woche_geht_am_gewaehlten_tag_ab_der_gewaehlten_stunde(jetzt, letzte, erwartet):
    assert sa.faellig(MONTAG_8, jetzt, letzte) is erwartet


# ---------------------------------------------------------------------------
# Neue Funde
# ---------------------------------------------------------------------------
def fund(fid, **kw):
    f = {"id": fid, "slug": "melle", "gebiet": "osnabrueck", "kategorie": "geld",
         "signale": ["kostensprung"], "staerke": "stark", "titel": f"Titel {fid}",
         "kurz": "kurz", "ereignis_am": "2026-10-01", "gefunden_am": "2026-10-12",
         "bestand": False}
    f.update(kw)
    return f


def abo(**kw):
    a = {"id": "a1", "typ": "storyalarm", "email": "l.test@redaktion.example", "aktiv": True,
         "erstellt": "2026-10-10T15:00:00+00:00", "gebiete": ["osnabrueck"],
         "kategorien": list(sa.KATEGORIEN), "nur_stark": False,
         "takt": {"art": "sofort"},
         "zustellung": {"geliefert": {}, "letzte_zustellung": None}}
    a.update(kw)
    return a


def ids(funde):
    return [f["id"] for f in funde]


def test_bestand_wird_nie_gemailt():
    funde = [fund("f-1"), fund("f-2", bestand=True), fund("f-3", bestand=None)]
    assert ids(sa.neue_funde(abo(), funde)) == ["f-1"]


def test_gebiete_kategorien_und_staerke_filtern():
    funde = [fund("f-1"), fund("f-2", slug="bramsche"), fund("f-3", kategorie="personen"),
             fund("f-4", staerke="mittel")]
    a = abo(kategorien=["geld"], nur_stark=True)
    assert ids(sa.neue_funde(a, funde)) == ["f-1"]
    assert ids(sa.neue_funde(abo(gebiete=["emsland"]), funde)) == []


def test_gelieferte_und_funde_von_vor_dem_abo_kommen_nicht():
    funde = [fund("f-1"), fund("f-2", gefunden_am="2026-10-09"), fund("f-3")]
    a = abo(zustellung={"geliefert": {"f-3": "2026-10-12T05:00:00+00:00"},
                        "letzte_zustellung": None})
    assert ids(sa.neue_funde(a, funde)) == ["f-1"]


def test_starke_funde_zuerst_dann_die_neueren():
    funde = [fund("f-1", staerke="mittel", gefunden_am="2026-10-12"),
             fund("f-2", gefunden_am="2026-10-11"),
             fund("f-3", gefunden_am="2026-10-12")]
    assert ids(sa.neue_funde(abo(), funde)) == ["f-3", "f-2", "f-1"]


def test_merke_geliefert_ergaenzt_und_ersetzt_nichts():
    a = abo(zustellung={"geliefert": {"f-0": "alt"}, "letzte_zustellung": "alt"})
    neu = sa.merke_geliefert(a, ["f-1", "f-2"], utc(2026, 10, 12, 5, 0))
    assert neu["zustellung"]["geliefert"] == {
        "f-0": "alt", "f-1": "2026-10-12T05:00:00+00:00",
        "f-2": "2026-10-12T05:00:00+00:00"}
    assert neu["zustellung"]["letzte_zustellung"] == "2026-10-12T05:00:00+00:00"
    assert a["zustellung"]["geliefert"] == {"f-0": "alt"}


def test_abo_grund_in_worten():
    assert sa.abo_grund(abo()) == "sofort, alle fünf Kategorien, Landkreis Osnabrück"
    a = abo(gebiete=["osnabrueck", "pinneberg"], kategorien=["geld", "aufsicht"],
            nur_stark=True, takt={"art": "woche", "wochentag": 1, "stunde": 8})
    assert sa.abo_grund(a) == ("montags um 8 Uhr, Geld und Bauprojekte sowie Aufsicht, "
                               "Prüfung und Recht, nur starke Funde, Landkreis Osnabrück und "
                               "Kreis Pinneberg")


# ---------------------------------------------------------------------------
# Weiten und Wiederaufnahme: kein Rückschau-Schwall
# ---------------------------------------------------------------------------
JETZT_OKT = utc(2026, 10, 20, 9, 0)


@pytest.mark.parametrize("alt, aenderung", [
    ({"nur_stark": True}, {"nur_stark": False}),
    ({"kategorien": ["geld"]}, {"kategorien": ["geld", "aufsicht"]}),
    ({"gebiete": ["emsland"]}, {"gebiete": ["emsland", "osnabrueck"]}),
    ({"aktiv": False}, {"aktiv": True}),
])
def test_weiten_oder_wiederaufnehmen_setzt_den_starttag(alt, aenderung):
    """Wer nach drei Monaten „nur stark" ausschaltet oder wieder abonniert,
    bekommt nicht alles Gefundene der drei Monate auf einmal."""
    vorher = abo(**alt)
    nachher = sa.mit_starttag(vorher, {**vorher, **aenderung}, JETZT_OKT)
    assert nachher["zustellung"]["ab"] == "2026-10-20"
    funde = [fund("f-alt", gefunden_am="2026-10-15", kategorie="aufsicht", staerke="mittel"),
             fund("f-neu", gefunden_am="2026-10-20", kategorie="aufsicht", staerke="mittel")]
    assert ids(sa.neue_funde(nachher, funde)) == ["f-neu"]


@pytest.mark.parametrize("aenderung", [
    {"nur_stark": True}, {"kategorien": ["geld"]},
    {"takt": {"art": "woche", "wochentag": 1, "stunde": 8}},
])
def test_engen_oder_takt_aendert_den_starttag_nicht(aenderung):
    vorher = abo()
    nachher = sa.mit_starttag(vorher, {**vorher, **aenderung}, JETZT_OKT)
    assert "ab" not in nachher["zustellung"]
