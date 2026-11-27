"""Anzeige-Regeln eines Themen-Treffers (abo_treffer.py).

Mail, Trefferkarte, Startseite und Protokoll zeigen denselben Treffer. Was der
Redakteur dort liest (Titel, Dokumentart, Zitat), entsteht deshalb einmal an
der Quelle. Die Fälle stammen aus echten Themen-Mails vom 2026-09-25.
"""
import abo_treffer as T


# --- entzitiert: das Zitat kommt ohne eigene Anführungszeichen --------------

def test_doppelt_gesetzte_deutsche_anfuehrungszeichen_fallen_weg():
    assert T.entzitiert("„„Punkt Ö 9. Sanierung des Freibades““") == \
        "Punkt Ö 9. Sanierung des Freibades"


def test_gemischte_aeussere_zeichen_fallen_weg_innere_bleiben():
    roh = "„\"46. Änderung 'Windenergie' ... erneuter Einleitungsbeschluss\"“"
    assert T.entzitiert(roh) == "46. Änderung 'Windenergie' ... erneuter Einleitungsbeschluss"


def test_zitat_im_satz_bleibt_stehen():
    assert T.entzitiert("Er sagte „ja“ dazu") == "Er sagte „ja“ dazu"


def test_einseitiges_zeichen_und_leerraum_fallen_weg():
    assert T.entzitiert("  „Ab dem Schuljahr 2026/2027 besteht …  ") == \
        "Ab dem Schuljahr 2026/2027 besteht …"
    assert T.entzitiert(None) == ""


def test_randzeichen_eines_inneren_zitats_bleiben():
    """Zwilling von frontend/lib/abo-treffer.test.ts: dieselben Fälle."""
    for roh in ("„Ja“ sagte die Verwaltung", "Die Verwaltung sagte „ja“",
                "„Ja“ sagte sie, „nein“", "Antrag von Klaus’", "Antrag von Klaus'"):
        assert T.entzitiert(roh) == roh
    assert T.entzitiert("abgeschnittenes Zitat“") == "abgeschnittenes Zitat"
    assert T.entzitiert("  „ Text mit Rand “  ") == "Text mit Rand"
    assert T.entzitiert("„“") == ""


def test_entzitieren_ist_idempotent():
    einmal = T.entzitiert("»Zuschuss Sportplatz Am Kirchweg -Bau«")
    assert einmal == "Zuschuss Sportplatz Am Kirchweg -Bau"
    assert T.entzitiert(einmal) == einmal


# --- titel / doktyp_label: der Redakteur sieht, welche Sitzung es war ------

PROTOKOLL = {"id": "bramsche:8262#protokoll", "typ": "sitzung", "doktyp": "protokoll",
             "betreff": "Protokoll öffentlich", "gremium": "Ortsrat Kalkriese",
             "datum": "2026-08-03", "sitzungsdatum": "2026-07-14"}


def test_sitzungsdokument_heisst_nach_art_gremium_und_sitzungstag():
    assert T.titel(PROTOKOLL) == "Protokoll: Ortsrat Kalkriese, 14.07.2026"


def test_sitzungsdokument_ohne_gremium_nennt_den_tag():
    k = {**PROTOKOLL, "doktyp": "beschlussuebersicht", "gremium": None}
    assert T.titel(k) == "Beschlussübersicht: 14.07.2026"


def test_sitzungsdokument_ohne_gremium_und_tag_behaelt_den_betreff():
    k = {**PROTOKOLL, "gremium": "", "datum": None, "sitzungsdatum": None}
    assert T.titel(k) == "Protokoll öffentlich"


def test_vorlage_behaelt_ihren_betreff_und_zeigt_ihre_art():
    v = {"id": "oparla:9170083", "doktyp": "vorlage", "vorlagenart": "Mitteilungsvorlage",
         "betreff": "Kombi-Ticket für das Freibad", "gremium": "Rat"}
    assert T.titel(v) == "Kombi-Ticket für das Freibad"
    assert T.doktyp_label(v) == "Mitteilungsvorlage"
    assert T.doktyp_label({**v, "vorlagenart": None}) == "Vorlage"


def test_aufbereitet_ergaenzt_und_ueberschreibt_nichts_gefuelltes():
    treffer = {"id": PROTOKOLL["id"], "betreff": "Protokoll öffentlich",
               "titel": "schon gesetzt", "fundstelle": "„„der aktuelle Stand““"}

    T.aufbereitet(PROTOKOLL, treffer)

    assert treffer["titel"] == "schon gesetzt"
    assert treffer["doktyp_label"] == "Protokoll"
    assert treffer["sitzungsdatum"] == "2026-07-14"
    assert treffer["fundstelle"] == "der aktuelle Stand"
    assert treffer["betreff"] == "Protokoll öffentlich"



# --- zusammengefuehrt: ein neuer Fund löscht keinen bezahlten Auszug --------

AUSZUG = {"version": 1, "stellen": [{"top": "", "zusammenfassung": "x", "zitat": "y"}]}


def test_neuer_fund_behaelt_auszug_und_nimmt_frische_felder():
    alt = {"id": "a", "betreff": "Alt", "inhalt": AUSZUG, "fundstelle": "f",
           "fundstelle_geprueft": True}
    neu = {"id": "a", "betreff": "Neu", "inhalt": None, "fundstelle": "f"}

    z = T.zusammengefuehrt(alt, neu)

    assert z["betreff"] == "Neu" and z["inhalt"] == AUSZUG
    assert z["fundstelle_geprueft"] is True


def test_geaenderte_fundstelle_verliert_die_alte_pruefung():
    alt = {"id": "a", "fundstelle": "alt", "fundstelle_geprueft": False}

    z = T.zusammengefuehrt(alt, {"id": "a", "fundstelle": "neu"})

    assert z["fundstelle"] == "neu" and "fundstelle_geprueft" not in z
