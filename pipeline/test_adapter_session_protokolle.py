"""Tests für die Session-Sitzungsdokument-Erfassung (adapter_session).

Gegen ein echtes do0040-Fixture (aus Melle + Bersenbrück zusammengesetzt):
Der Parser muss aus den 'Sitzung'-Zeilen die Protokolle/Beschlussübersichten
extrahieren (die der alte Vorlagen-Parser bewusst wegwirft), inkl. der
Mitglieds-Gemeinde-Zeilen OHNE si0057-Detaillink. Kein Netz.
"""
import os
import adapter_session as A

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BASE = "https://session.melle.info/bi/"


def _parsed():
    html = open(os.path.join(FIX, "session_do0040.html"), encoding="utf-8").read()
    return A.parse_sitzungsdokumente(html, BASE)


def test_nur_sitzungszeilen_mit_relevanten_dokumenten():
    sitzungen = _parsed()
    # 2 Sitzungszeilen mit Protokoll/BÜ; die Beschlussvorlage-Zeile wird ignoriert
    assert len(sitzungen) == 2
    gremien = {s["gremium"] for s in sitzungen}
    assert "Ausschuss für Finanzen und Beteiligungen" in gremien
    assert "Ausschuss für Jugend, Sport und Soziales" in gremien


def test_sitzung_mit_si0057_traegt_ksinr_und_klassifizierte_dokumente():
    s = next(x for x in _parsed() if x["gremium"] == "Ausschuss für Finanzen und Beteiligungen")
    assert s["source_id"] == "7144"          # __ksinr
    assert s["sitzungsdatum"] == "2026-06-09"
    assert s["detail_url"] == BASE + "si0057.asp?__ksinr=7144"
    doktypen = {d["doktyp"] for d in s["dokumente"]}
    # BÜ + PR werden erfasst, dazu seit 2026-09-24 die Amtliche Bekanntmachung
    # (Marker BM) als Einladung: sie ist die Ladung mit Uhrzeit und
    # Tagesordnung. Die Präsentation (Anlage) bleibt draußen.
    assert doktypen == {"beschlussuebersicht", "protokoll", "einladung"}
    pr = next(d for d in s["dokumente"] if d["doktyp"] == "protokoll")
    assert pr["quelle_doc_id"] == "141879"
    assert pr["pdf_url"] == BASE + "getfile.asp?id=141879&type=do"
    # Freigabe des Protokolls liegt NACH dem Sitzungstermin (Kernproblem!)
    assert pr["freigabedatum"] == "2026-06-25"
    assert pr["oeffentlich"] == 1


def test_mitgliedsgemeinde_ohne_si0057_bekommt_synthetische_id():
    s = next(x for x in _parsed() if x["gremium"] == "Ausschuss für Jugend, Sport und Soziales")
    # keine ksinr -> synthetische, stabile Sitzung-ID aus Datum + Gremium
    assert not s["source_id"].isdigit()
    assert s["sitzungsdatum"] in s["source_id"]
    doktypen = {d["doktyp"] for d in s["dokumente"]}
    # PRO-Marker erkannt, BM als Einladung; der Auszug daneben s. eigener Test unten
    assert doktypen == {"protokoll", "protokollauszug", "einladung"}
    pr = next(d for d in s["dokumente"] if d["doktyp"] == "protokoll")
    assert pr["quelle_doc_id"] == "73929"


def test_protokollauszug_neben_dem_vollprotokoll():
    # Bersenbrück veröffentlicht neben der Niederschrift Auszüge einzelner TOPs
    # — mit demselben Marker 'PRO'. Sie müssen erfasst werden (sie erscheinen
    # Wochen vor der Niederschrift), aber als eigener Doktyp: ein Auszug über
    # EINEN Punkt ist kein Vollprotokoll der Sitzung.
    s = next(x for x in _parsed() if x["gremium"] == "Ausschuss für Jugend, Sport und Soziales")
    typen = sorted(d["doktyp"] for d in s["dokumente"])
    assert typen == ["einladung", "protokoll", "protokollauszug"]
    az = next(d for d in s["dokumente"] if d["doktyp"] == "protokollauszug")
    assert az["label"] == "Auszug Protokoll TOP 4"
    assert az["quelle_doc_id"] == "74015"
    assert az["freigabedatum"] == "2026-06-05"
