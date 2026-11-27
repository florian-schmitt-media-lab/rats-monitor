"""Tests für die Session-Beratungsfolge (adapter_session.parse_beratungen_html).

Gegen ein echtes vo0053-Fixture (Bohmte + Georgsmarienhütte zusammengesetzt):
Die beiden Schreibweisen der Session-RIS unterscheiden sich — mal steht dort
'öffentlich - zur Vorberatung', mal nur 'öffentlich - Vorberatung'. Der Parser
muss beide vollständig übernehmen (der alte Ein-Wort-Regex lieferte für die
erste Variante nur das Füllwort 'zur'). Kein Netz.
"""
import os
import adapter_session as A

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _parsed():
    html = open(os.path.join(FIX, "session_vo0053.html"), encoding="utf-8").read()
    return A.parse_beratungen_html(html)


def test_status_mit_zur_wird_vollstaendig_uebernommen():
    b = next(x for x in _parsed() if x["gremium"] == "Ausschuss für Bildung")
    assert b["status"] == "zur Vorberatung"


def test_status_ohne_zur_bleibt_unveraendert():
    # Georgsmarienhütte schreibt den Status ohne Präposition — darf nicht anders
    # geparst werden als vorher (Bestandsverhalten der Mehrheit der Kommunen).
    b = next(x for x in _parsed() if x["gremium"] == "Rat")
    assert b["status"] == "Entscheidung"


def test_dok_zaehler_landet_nicht_im_status():
    # 'DD.MM.YYYY Rat Gemeinde Bohmte TOP 8 öffentlich - zur Beschlussfassung 1 Dok.'
    b = next(x for x in _parsed() if x["gremium"] == "Rat Gemeinde Bohmte")
    assert b["status"] == "zur Beschlussfassung"
    assert b["sitzungsdatum"] == "2026-06-25"
    assert b["oeffentlich"] == 1


def test_nicht_oeffentliche_beratung_behaelt_gremium_und_status():
    b = next(x for x in _parsed() if x["oeffentlich"] == 0)
    assert b["gremium"] == "Verwaltungsausschuss (nichtöffentlich)"
    assert b["status"] == "Vorberatung"


def test_station_ohne_termin_bleibt_in_der_folge():
    """SessionNet zeigt eine noch nicht terminierte Station als `smc-card-empty`
    ohne Datum (Melle, VO 15546: Verwaltungsausschuss und Rat). Fiel sie weg,
    fehlte in 30 SessionNet-Kommunen jede Station ohne Termin, und ein
    Nachlesen hielte die Station für gestrichen."""
    html = open(os.path.join(FIX, "session_vo0053_ohne_termin.html"), encoding="utf-8").read()
    folge = A.parse_beratungen_html(html)

    assert [(b["gremium"], b["sitzungsdatum"], b["status"], b["oeffentlich"]) for b in folge] == [
        ("Ausschuss für Planen und Stadtentwicklung", "2026-09-24", "Vorberatung", 1),
        ("Ortsrat Melle-Mitte", "2026-10-07", "Vorberatung", 1),
        ("Verwaltungsausschuss", None, "Vorberatung", 0),
        ("Rat der Stadt Melle", None, "Entscheidung", 1)]
