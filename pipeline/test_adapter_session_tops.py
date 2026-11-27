"""Tests für die TOP-/Kalender-Erfassung des SOMACOS-Session-Adapters (Paket B2).

Alle Parser sind reine Funktionen gegen eingefrorene HTML-Fixtures aus
session.melle.info (s. docs/b-recon-tops.md §4) — kein Netz. Die Netz-Shells
(`list_tops`, `list_sitzungen_kuenftig`) bleiben ungetestet, Repo-Konvention.
"""
import os

import pytest

import adapter_session as SE
import s3sitzungen

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BASE = "https://session.melle.info/bi/"


def _fix(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def tops():
    return SE.parse_tagesordnung_session(_fix("session_si0057_tagesordnung.html"), BASE)


# ---------------------------------------------------------------------------
# Tagesordnung (si0057)
# ---------------------------------------------------------------------------
def test_schema_und_reihenfolge(tops):
    """11 TOPs der Melle-Sitzung 27.08.2026; reihenfolge 0-basiert, lückenlos."""
    assert len(tops) == 11
    for t in tops:
        assert set(s3sitzungen._TOP_FELDER) <= set(t)
    assert [t["reihenfolge"] for t in tops] == list(range(11))


def test_nummern_behalten_das_praefix(tops):
    """Die Nummer kommt aus dem Badge — inkl. 'Ö'-Präfix (B1: nicht normalisieren).

    parse_beratungen_html wirft die TOP-Nummer per Regex weg; hier bleibt sie."""
    assert [t["nummer"] for t in tops] == [f"Ö {i}" for i in range(1, 12)]


def test_betreff_mit_umlauten_und_hier_zusatz(tops):
    """Der 'hier: ...'-Zusatz steht hinter einem <br/> und gehört zum Betreff."""
    assert tops[0]["betreff"] == (
        "Eröffnung der Sitzung und Feststellung der ordnungsgemäßen Ladung "
        "und Beschlussfähigkeit")
    assert tops[7]["betreff"] == (
        'Bebauungsplan "Tennissportanlage Hörstenweg", Melle-Gesmold; '
        "hier: Beschluss über die Abwägung und Satzungsbeschluss")


def test_top_mit_vorlagen_link(tops):
    """`__kvonr` = Quell-Kennung, der Link-Text = angezeigte Vorlagennummer."""
    top = tops[5]

    assert top["nummer"] == "Ö 6"
    assert top["vorlage_source_id"] == "15493"
    assert top["vorlagennummer"] == "01/2026/0209"
    assert top["vorlage_id"] is None       # setzt erst der Verknüpfer


def test_top_ohne_vorlagen_link(tops):
    """TOPs ohne vo0050-Link bleiben in der Liste (nur ohne Vorlagen-Kennung)."""
    ohne = [t for t in tops if t["vorlage_source_id"] is None]

    assert [t["nummer"] for t in ohne] == ["Ö 1", "Ö 2", "Ö 3", "Ö 4", "Ö 5", "Ö 11"]
    assert all(t["vorlagennummer"] is None for t in ohne)


def test_oeffentlich_aus_badge_und_abschnitt(tops):
    assert all(t["oeffentlich"] is True for t in tops)


def test_nichtoeffentlicher_teil_und_unterpunkte():
    """Synthetisch: Melle zeigt keinen N-Teil (Recon §4b), andere Portale evtl. doch.

    Geprüft werden Abschnittswechsel, 'N'-Badge und mehrstufige Nummern."""
    html_text = """<table>
      <tr class="smc-t-r-l"><td class="totrenn" colspan="4">
        <h2>Öffentlicher Teil:</h2></td></tr>
      <tr class="smc-t-r-l">
        <td class="tofnum"><span class="badge">Ö 3.1</span></td>
        <td class="tolink"><div>Straßenausbau Hüttenweg</div></td>
        <td class="toxx"></td><td class="sidocs"></td></tr>
      <tr class="smc-t-r-l"><td class="totrenn" colspan="4">
        <h2>Nichtöffentlicher Teil:</h2></td></tr>
      <tr class="smc-t-r-l">
        <td class="tofnum"><span class="badge">N 1</span></td>
        <td class="tolink"><div>Grundstücksangelegenheit</div></td>
        <td class="tovo"><a href="vo0050.asp?__kvonr=99">02/2026/0001</a></td>
        <td class="sidocs"></td></tr>
      <tr class="smc-t-r-l">
        <td class="tofnum"><span class="badge">2</span></td>
        <td class="tolink"><div>Personalangelegenheit</div></td>
        <td class="toxx"></td><td class="sidocs"></td></tr>
    </table>"""

    out = SE.parse_tagesordnung_session(html_text, BASE)

    assert [t["nummer"] for t in out] == ["Ö 3.1", "N 1", "2"]
    # Badge-Präfix schlägt den Abschnitt, ohne Präfix gilt der Abschnitt.
    assert [t["oeffentlich"] for t in out] == [True, False, False]
    assert out[1]["vorlage_source_id"] == "99"
    assert out[1]["vorlagennummer"] == "02/2026/0001"


def test_sitzung_ohne_tagesordnung_ist_leer():
    """Fehlercode-1104-Seite (HTTP 200) = 'noch keine TO' -> leere Liste, kein Wurf."""
    assert SE.parse_tagesordnung_session(
        _fix("session_si0057_kuenftig_ohne_to.html"), BASE) == []


def test_index_schema_uebernimmt_die_tops(tops):
    ir = s3sitzungen._top_for_index(tops[5], 5)

    assert set(ir) == set(s3sitzungen._TOP_FELDER)
    assert ir["vorlage_source_id"] == "15493"


# ---------------------------------------------------------------------------
# Kalender (si0040)
# ---------------------------------------------------------------------------
def test_kalender_kuenftig_ohne_tagesordnung():
    """Künftige Termine haben KEINEN si0057-Link — die ksinr steckt im
    yvcs.asp?key=-Exportlink derselben Zeile (Recon §4a)."""
    out = SE.parse_kalender_session(
        _fix("session_si0040_kalender_kuenftig.html"), BASE, 2026, 9)

    erste = out[0]
    assert erste["source_id"] == "7154"
    assert erste["gremium"] == "Verwaltungsausschuss"
    assert erste["sitzungsdatum"] == "2026-09-01"
    assert erste["detail_url"] == BASE + "si0057.asp?__ksinr=7154"
    assert erste["dokumente"] == []
    # 6 der 15 Kalenderzeilen tragen eine ksinr; die anderen sind blosse
    # Terminvorschauen ohne Sitzungssatz (kein Export-Link).
    assert [s["source_id"] for s in out] == ["7154", "7155", "9383", "9431", "8204", "7162"]


def test_kalender_vergangener_monat_nutzt_den_si0057_link():
    """Im laufenden Monat mischen sich Zeilen mit und ohne Export-Link."""
    out = SE.parse_kalender_session(
        _fix("session_si0040_kalender.html"), BASE, 2026, 8)
    nach_id = {s["source_id"]: s for s in out}

    assert nach_id["8188"]["sitzungsdatum"] == "2026-08-13"
    assert nach_id["8188"]["gremium"] == "Ortsrat Melle-Mitte"
    assert nach_id["7153"]["gremium"] == "Ausschuss für Planen und Stadtentwicklung"
    assert nach_id["7153"]["sitzungsdatum"] == "2026-08-27"


def test_kalender_ohne_termine_ist_leer():
    """Leere Monate sind der Normalfall (kurzer Vorlauf-Horizont, Recon §4a)."""
    assert SE.parse_kalender_session("<table></table>", BASE, 2026, 10) == []


def test_monatsfenster():
    from datetime import date

    assert SE._monate(date(2026, 11, 20), date(2027, 2, 3)) == [
        (2026, 11), (2026, 12), (2027, 1), (2027, 2)]
    assert SE._monate(date(2026, 8, 11), date(2026, 8, 31)) == [(2026, 8)]


def test_itebo_mandanten_nennen_die_betreff_zelle_anders():
    """Die auf itebo gehosteten Session-Portale nennen die Betreff-Zelle
    `tobetr` statt `tolink` (Bersenbrück, Glandorf, Fürstenau, Belm).

    Ohne den zweiten Zellennamen sieht die Tagesordnung vollständig aus —
    Nummern, Reihenfolge und Vorlagen stimmen — und ist trotzdem unlesbar,
    weil JEDER Betreff None ist. Genau so ist es in der B6-Abnahme
    aufgefallen (31 leere Betreffs über 4 Kommunen)."""
    tops = SE.parse_tagesordnung_session(
        _fix("session_si0057_itebo_tobetr.html"), "https://ris.bersenbrueck.de/bi/")

    assert [t["nummer"] for t in tops] == [f"Ö {i}" for i in range(1, 7)]
    assert all(t["betreff"] for t in tops)
    assert tops[0]["betreff"].startswith("Eröffnung, Begrüßung und Feststellung")
    assert tops[2]["vorlage_source_id"] == "6389"
    assert tops[2]["vorlagennummer"] == "5058/2026"


def test_kalender_liest_uhrzeit_und_ort_aus_der_zeile():
    """Beides steht in der `ul.smc-detail-list` der Kalenderzeile — nicht erst auf
    der Detailseite. Das ist wichtig: die si0057-Seite einer Sitzung ohne
    freigegebene Tagesordnung leitet auf `error.asp` um und gibt gar nichts her."""
    nach_id = {s["source_id"]: s
               for s in SE.parse_kalender_session(
                   _fix("session_si0040_kalender_kuenftig.html"), BASE, 2026, 9)}

    assert nach_id["7154"]["uhrzeit"] == "18:00 Uhr"
    assert nach_id["7154"]["ort"] == "Sitzungssaal des Stadthauses, Schürenkamp 16, 49324 Melle"
    assert nach_id["8204"]["ort"] == 'Restaurant "Hellas", Dissener Str. 7, 49326 Melle'


def test_kalender_findet_vergangene_sitzungen_ueber_den_detail_link():
    """Der yvcs-Exportlink verschwindet, sobald der Termin vorbei ist — dieselbe
    Zeile trägt dann NUR noch den si0057-Link. Ohne diesen zweiten Weg sieht die
    Einmal-Reparatur (repair_sitzungstermine.py) im Rückblick fast nichts: im
    Melle-Kalender vom August 2026 trug genau EINE Zeile noch einen Export-Link
    (die einzige noch künftige), sechs nur den Detail-Link."""
    nach_id = {s["source_id"]: s
               for s in SE.parse_kalender_session(
                   _fix("session_si0040_kalender_vergangen.html"), BASE, 2026, 8)}

    assert len(nach_id) == 6
    s = nach_id["9404"]
    assert s["sitzungsdatum"] == "2026-08-20"
    assert s["uhrzeit"] == "16:30 Uhr"
    assert s["ort"].startswith("Gemeindehaus der katholischen Kirchengemeinde")
    # Vergangene Sitzungen nennen zusätzlich das Ende — die Härtung im Index
    # liest daraus den Beginn.
    assert nach_id["8188"]["uhrzeit"] == "19:00-21:37 Uhr"


# ---------------------------------------------------------------------------
# Ergebnis am TOP (si0057 NACH der Sitzung)
# ---------------------------------------------------------------------------
# Nachbereitete Sitzungen tragen unter dem TOP-Titel das Ergebnis
# („Beschluss: einstimmig empfohlen") und teils die Abstimmung. Melle, Ortsrat
# Buer, 26.05.2026 — live abgerufen am 2026-09-23.
def test_liest_das_ergebnis_des_tops():
    tops = SE.parse_tagesordnung_session(_fix("session_si0057_mit_ergebnis.html"), BASE)
    grundschule = next(t for t in tops if t["vorlage_source_id"] == "15314")
    assert grundschule["beschlussart"] == "einstimmig empfohlen"


def test_ergebnis_und_abstimmung_stehen_nicht_im_betreff():
    tops = SE.parse_tagesordnung_session(_fix("session_si0057_mit_ergebnis.html"), BASE)
    grundschule = next(t for t in tops if t["vorlage_source_id"] == "15314")
    assert grundschule["betreff"] == "Erweiterung Grundschule Buer - Planungsauftakt"


def test_top_ohne_ergebnis_bleibt_leer(tops):
    """Die Tagesordnung VOR der Sitzung trägt kein Ergebnis — None, nicht ''."""
    assert all(t["beschlussart"] is None for t in tops)
