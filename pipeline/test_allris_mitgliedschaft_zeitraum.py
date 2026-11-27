"""ALLRIS classic: Lindenfeld führt an der Person die GANZE Historie.

Ohne Auswertung der Zeiträume stünden Leute als Mandatsträger da, die gar
nicht mehr im Rat sitzen, und Personen mit wechselhafter Karriere bekämen
einen Fraktionsvorsitz zugesprochen, den sie nicht mehr haben.

Ursache: kp020_r in Lindenfeld listet jede je gehaltene Mitgliedschaft mit
„von - bis" in EINER Spalte (Abschnitt „nicht mehr aktiv" inklusive). Der Parser
las nur das erste Datum als `von` und setzte `bis` immer auf None; damit lief
jede Rolle unbefristet, auch der Fraktionsvorsitz einer längst aufgelösten
Fraktion. Andere Portale zeigen dagegen nur Laufendes („seit …").
"""
import os

import adapter_allris as AL
import store
from tests import portal_cfgs as PC

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BASE = PC.cfg("allrisa")["base"]
STICHTAG = "2026-09-28"


def _txt(name) -> str:
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def test_zeitraum_liest_von_und_bis():
    assert AL._zeitraum("01.11.2006 - 14.11.2011") == ("2006-11-01", "2011-11-14")
    assert AL._zeitraum("seit 01.11.2016") == ("2016-11-01", None)
    assert AL._zeitraum("bis 31.10.2021") == (None, "2021-10-31")
    assert AL._zeitraum("") == (None, None)


def test_fraktion_kommt_aus_einer_laufenden_mitgliedschaft():
    html = """<html><body><h1 class="title">Erika Muster</h1>
    <table class="mgTable"><tbody>
    <tr><td class="gruppe" colspan="3"><div>nicht mehr aktiv</div></td></tr>
    <tr><td><a href="fr020_r.asp?FRLFDNR=9">Die Unabhängigen</a></td>
        <td>Fraktionsvorsitz</td><td>19.10.2007 - 31.10.2011</td></tr>
    <tr><td><a href="fr020_r.asp?FRLFDNR=3">SPD-Fraktion</a></td>
        <td>Fraktionsmitglied</td><td>01.11.2021 - 31.10.2026</td></tr>
    </tbody></table></body></html>"""
    d = AL.parse_person_detail(html, BASE, stichtag=STICHTAG)
    assert d["fraktion"] == "SPD-Fraktion"


def test_ohne_laufende_fraktion_keine_fraktion():
    html = """<html><body><h1 class="title">Erika Muster</h1>
    <table class="mgTable"><tbody>
    <tr><td><a href="fr020_r.asp?FRLFDNR=9">Die Unabhängigen</a></td>
        <td>Fraktionsvorsitz</td><td>19.10.2007 - 31.10.2011</td></tr>
    </tbody></table></body></html>"""
    d = AL.parse_person_detail(html, BASE, stichtag=STICHTAG)
    assert d["fraktion"] is None


def test_lkos_seit_bleibt_laufend():
    """Regressionsschutz: lkos kennt nur „seit", dort ändert sich nichts."""
    d = AL.parse_person_detail(_txt("allris_lkos_kp020.html"), AL.CITIES["lkos"]["base"],
                               stichtag=STICHTAG)
    assert d["mitgliedschaften"]
    assert all(m["bis"] is None for m in d["mitgliedschaften"])


def test_erstgewaehlte_behaelt_ihr_kuenftiges_mandat():
    """Erstgewählte, die ein Portal schon mit „seit 01.11.2026" führt, behalten
    das Mandat: es ist die Quelle, und `store.laufend_am` hält es bis zum Beginn
    aus jeder Ansicht. Bis zum 2026-10-02 fiel es weg, und die Person wurde gar
    nicht angelegt (`nur_kuenftig`)."""
    html = """<html><body><h1 class="title">Erika Muster</h1>
    <table class="mgTable"><tbody>
    <tr><td><a href="pa020_r.asp?PALFDNR=1">Rat der Stadt Lindenfeld</a></td>
        <td>Ratsmitglied</td><td>seit 01.11.2026</td></tr>
    </tbody></table></body></html>"""
    d = AL.parse_person_detail(html, BASE, stichtag=STICHTAG)
    assert [(m["von"], m["bis"]) for m in d["mitgliedschaften"]] == [("2026-11-01", None)]
    assert not store.laufend_am(None, STICHTAG, von="2026-11-01")
    assert "nur_kuenftig" not in d
