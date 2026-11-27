"""Amtsportale am SOMACOS-SessionNet-Adapter (synthetische Testportale).

Die Test-cfgs (Amt Lindenmark, Amt Probeinsel u. a.) laufen auf derselben
Software wie die Bestandskommunen, mit vier Eigenheiten, die der Adapter
beherrschen muss:

1. **`.php` statt `.asp`** (nur Probeinsel): SessionNet als PHP-Build. `.asp`
   antwortet dort 404, sonst ist alles strukturgleich.
2. **Mandanten ohne Präfix** (nur Lindenmark): die Mandantenspalte
   sagt „Musterklint", nicht „Gemeinde Musterklint" — die Präfix-Regel greift
   nicht und alle Vorlagen fielen auf das Amt zurück.
3. **`__cpanr`-Iteration**: Kalender, Gremienliste und Personen zeigen ohne
   Mandanten-Parameter NUR den Amt-Mandanten.
4. **SH-Anreden und -Ämter**: „BV", „Stv.", „Sen'in" vor dem Namen;
   Bürgervorsteher, Amtsvorsteher, Senatorin als Amt.

Hosts, Orte und Personen sind erfunden. Kein Netz. Die cfgs kommen aus
`tests/portal_cfgs.py`.
"""
import os
import re
import json
from datetime import date
from unittest.mock import MagicMock

import pytest

import aemter
import doktypen
import adapter_session as A
import adapter_oparl as OP
import adapter_allris as AL
import adapter_regisafe as RG
import scrape_stammdaten as SS
from tests import portal_cfgs as PC

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")

# Die Bestandskommunen. Sie dürfen sich durch die Amtsportal-Eigenheiten in
# KEINEM Punkt anders verhalten.
BESTAND = ["melle", "bersenbrueck", "georgsmarienhuette", "hilter", "badlaer",
           "badrothenfelde", "glandorf", "bohmte", "badessen", "neuenkirchen",
           "fuerstenau", "bramsche", "belm"]


@pytest.fixture(autouse=True)
def _ohne_pausen(monkeypatch):
    """Die Netz-Shells pausieren zwischen den Requests — im Test nicht."""
    monkeypatch.setattr(A.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(SS.time, "sleep", lambda *_a, **_k: None)


def _fix(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def _mock_session(html):
    sess = MagicMock()
    resp = MagicMock()
    resp.text = html
    resp.raise_for_status = lambda: None
    sess.get.return_value = resp
    return sess


# ---------------------------------------------------------------------------
def test_musterkoege_bekommt_keinen_eigenen_slug():
    # Musterklint ist ein Mandant im Portal D, kein eigenes RIS. Sichtbar wird
    # es über den Kommune-Split, nicht über einen zweiten Scrape.
    assert "musterkoege" not in A.CITIES
    assert PC.cfg("sessiond")["mandanten"]["Musterklint"] == "Gemeinde Musterklint"


# ---------------------------------------------------------------------------
# 2. Die Masken-Extension (.asp / .php)
# ---------------------------------------------------------------------------
def test_bestand_baut_weiter_asp_urls():
    for slug in BESTAND:
        cfg = A.CITIES[slug]
        assert cfg.get("ext", A.EXT_DEFAULT) == "asp", slug
        assert A.maske(cfg, "do0040") == cfg["base"] + "do0040.asp"


def test_portal_g_baut_php_urls():
    cfg = PC.cfg("sessiong")
    assert cfg["ext"] == "php"
    for name in ("do0040", "vo0050", "vo0053", "si0040", "si0057",
                 "gr0040", "kp0040", "pe0051", "getfile", "info"):
        assert A.maske(cfg, name) == cfg["base"] + name + ".php"


def test_asp_bestand_bleibt_am_asp_parser_haengen():
    # Regression: die Bestandsfixtures liefern unverändert ihre .asp-URLs.
    cfg = A.CITIES["bohmte"]
    recs = A.list_vorlagen(_mock_session(_fix("session_do0040_itebo.html")),
                           cfg, date(2026, 4, 10))
    assert len(recs) == 2
    for r in recs.values():
        assert ".asp?" in r["detail_url"] and ".php" not in r["detail_url"]


# ---------------------------------------------------------------------------
# 3. Timeout je Portal (Portal D und G liefern Megabytes in einem Stück)
# ---------------------------------------------------------------------------
def test_die_beiden_grossen_portale_bekommen_ein_grosszuegiges_timeout():
    # do0040 liefert dort mehrere Megabyte in EINER Antwort, das dauert gut eine
    # halbe Minute. Mit dem Default 60 s reicht ein schlechter
    # Tag des Portals für einen Pass-Fehler, der im Log wie ein Ausfall der
    # Kommune aussieht.
    for slug in ("sessiond", "sessiong"):
        assert PC.cfg(slug)["timeout"] >= 180, slug
    for slug in BESTAND:
        assert A.CITIES[slug].get("timeout", A.TIMEOUT_DEFAULT) == A.TIMEOUT_DEFAULT


def test_listing_benutzt_das_timeout_der_kommune():
    sess = MagicMock()
    resp = MagicMock()
    resp.text = "<html></html>"
    resp.raise_for_status = lambda: None
    sess.get.return_value = resp
    A.list_vorlagen(sess, PC.cfg("sessiond"), date(2026, 1, 1))
    assert sess.get.call_args.kwargs["timeout"] == PC.cfg("sessiond")["timeout"]
    sess.get.reset_mock()
    A.list_vorlagen(sess, A.CITIES["melle"], date(2026, 1, 1))
    assert sess.get.call_args.kwargs["timeout"] == A.TIMEOUT_DEFAULT


# ---------------------------------------------------------------------------
# 4. Mandant ohne Präfix (Lindenmark)
# ---------------------------------------------------------------------------


def test_ein_verband_ist_keine_kommune_auch_nicht_an_der_sitzung():
    """`parse_sitzungsdokumente` muss denselben Rückfall fahren wie
    `list_vorlagen` — sonst schreiben die beiden Speisewege für denselben
    Mandanten zwei verschiedene Kommunen in den Index."""
    html = ('<html><body><table><tr>'
            '<td class="doart">Sitzung</td>'
            '<td class="dovorgang">01.06.2026 Schulverbandsversammlung</td>'
            '<td class="dopagel">Schulverband Lindenmark</td>'
            '<td><div class="smc-dg-ds-1"><i class="smc-doc-dakurz">PR</i>'
            '<a href="getfile.asp?id=1&amp;type=do">Niederschrift</a></div></td>'
            '</tr></table></body></html>')
    cfg = PC.cfg("sessiond")
    s = A.parse_sitzungsdokumente(html, cfg["base"], "asp", cfg.get("mandanten"))
    assert len(s) == 1 and s[0]["kommune"] is None
    # Ohne Karte gilt dieselbe Regel: ein Verband fällt aufs Portal und wird
    # nicht als eigene Kommune geführt.
    ohne_karte = A.parse_sitzungsdokumente(html, cfg["base"], "asp", None, "Amt Probeau")
    assert ohne_karte[0]["kommune"] == "Amt Probeau"


def test_sitzung_und_vorlage_kuerzen_den_mandanten_gleich():
    """Hilter: die Vorlage hieß „Gemeinde Hilter", die Sitzung „Gemeinde
    Hilter a.T.W." (Rohwert). Beide Speisewege nehmen `kommune_from_mandant`."""
    html = ('<html><body><table><tr>'
            '<td class="doart">Sitzung</td>'
            '<td class="dovorgang">01.06.2026 Rat</td>'
            '<td class="dopagel">Gemeinde Hilter a.T.W.</td>'
            '<td><div class="smc-dg-ds-1"><i class="smc-doc-dakurz">PR</i>'
            '<a href="getfile.asp?id=1&amp;type=do">Niederschrift</a></div></td>'
            '</tr></table></body></html>')
    cfg = A.CITIES["hilter"]
    s = A.parse_sitzungsdokumente(html, cfg["base"], "asp", None, cfg["stadt"])
    v = A._vorlage_record(cfg, "1", "x", "Gemeinde Hilter a.T.W.", "", "")
    assert s[0]["kommune"] == v["kommune"]


def test_kommune_from_mandant_ohne_karte_ist_das_bisherige_verhalten():
    # Regression für die Bestandskommunen: ohne Karte muss die Funktion
    # zeichengleich das liefern, was kommune_from_dienststelle liefert.
    for roh in ("Gemeinde Berge", "Stadt Fürstenau", "Samtgemeinde Bersenbrück",
                "Gemeinde Kornbach-Roggenfeld", "Flecken Ankum", "", "Amt X"):
        assert (doktypen.kommune_from_mandant(roh, None, "Fallback")
                == doktypen.kommune_from_dienststelle(roh, "Fallback"))


def test_kommune_from_mandant_karte_schlaegt_die_praefix_regel():
    karte = {"Musterklint": "Gemeinde Musterklint"}
    assert doktypen.kommune_from_mandant("Musterklint", karte, "Amt") == "Gemeinde Musterklint"
    # Was nicht in der Karte steht, wird NICHT geraten.
    assert doktypen.kommune_from_mandant("Schulverband X", karte, "Amt") == "Amt"


# ---------------------------------------------------------------------------
# 5. „… auf Probeinsel" / „… auf Musterinsel"
# ---------------------------------------------------------------------------
def test_inselzusatz_wird_nicht_mehr_abgeschnitten():
    for roh in ("Stadt Hafenort auf Probeinsel", "Gemeinde Nordort auf Musterinsel",
                "Gemeinde Sanddorf auf Musterinsel"):
        assert doktypen.kommune_from_dienststelle(roh, "Amt Probeinsel") == roh
        assert doktypen.kommune_from_dienststelle(roh, "Amt Probeinsel",
                                                  nur_mandant=True) == roh


def test_der_inselzusatz_bleibt_eng_und_reisst_keinen_freitext_mit():
    # Regression: die Regex trägt die Bestandskommunen UND die Index-Heilung
    # (`s3index.heal_kommune`), die sie auf Fachbereichs-Freitext loslässt.
    assert doktypen.kommune_from_dienststelle(
        "FD 8 Gesundheitsdienst für Landkreis und Stadt Osnabrück", "Landkreis",
        nur_mandant=True) == "Landkreis"
    assert doktypen.kommune_from_dienststelle("Gemeinde Berge", None) == "Gemeinde Berge"
    assert doktypen.kommune_from_dienststelle("Rat der Gemeinde Beispielheide",
                                              None) == "Gemeinde Beispielheide"
    # Mitten im Freitext ist „auf <Wort>" ein Satzteil, kein Ortsname — der
    # Zusatz zählt nur am ENDE des Textes.
    assert doktypen.kommune_from_dienststelle("Gemeinde Berge auf Antrag der Fraktion",
                                              None) == "Gemeinde Berge"


# ---------------------------------------------------------------------------
# 6. Mandanten-Dropdown und __cpanr-Iteration
# ---------------------------------------------------------------------------


def test_ohne_dropdown_keine_mandanten():
    assert A.parse_mandanten("<html><body>nichts</body></html>") == []


def test_mandanten_iteration_ist_gedeckelt():
    viele = "".join(f'<a class="smcfiltermenumandant" href="info.asp?__cpanr={i}">M{i}</a>'
                    for i in range(2, 200))
    assert len(A.parse_mandanten(f"<html><body>{viele}</body></html>")) == A.MANDANTEN_MAX


def test_oeffentlichkeits_marker_gehoert_nicht_zum_gremiumsnamen():
    """Ein Portalkalender schreibt „Muster-Stiftung Vermächtnis (nicht
    öffentlich)", `gr0040` nur „Muster-Stiftung Vermächtnis". Die
    Mitglieder-Seitenspalte der Sitzungsseite sucht ihr Gremium über den NAMEN
    und fiele bei dieser Sitzung still weg."""
    assert A._gremium_name("Muster-Stiftung Vermächtnis (nicht öffentlich)") \
        == "Muster-Stiftung Vermächtnis"
    assert A._gremium_name("Bauausschuss (öffentlich)") == "Bauausschuss"
    # Was sonst in Klammern steht, ist Teil des Namens.
    assert A._gremium_name("Ortsrat Beispielfeld (V)") == "Ortsrat Beispielfeld (V)"
    assert A._gremium_name("Rat der Stadt") == "Rat der Stadt"


# ---------------------------------------------------------------------------
# 7. SH-Anreden im Namen
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("roh,sauber", [
    ("BV Otto Krüger", "Otto Krüger"),
    ("Stv. Dieter Wolf", "Dieter Wolf"),
    ("Stve Anna Becker", "Anna Becker"),
    ("Stve. Gisela Hahn", "Gisela Hahn"),
    ("Sen. Nils Koch", "Nils Koch"),
    ("Sen'in Berta Lange", "Berta Lange"),
    ("b. M. Kurt Möller", "Kurt Möller"),
    ("b.M. Gerd Busch", "Gerd Busch"),
    ("stv. b. M. Sara Neumann", "Sara Neumann"),
    ("Bürgermeisterin Jule Hartmann", "Jule Hartmann"),
])
def test_sh_anreden_fallen_aus_dem_anzeigenamen(roh, sauber):
    assert SS.clean_person_name(roh) == sauber


def test_grossgeschriebene_initialen_bleiben_stehen():
    # „b. M." ist das beratende Mitglied und wird KLEIN geschrieben. Als
    # Großbuchstaben sind es Initialen — ein Nachname allein wäre der falsche
    # Anzeigename.
    assert SS.clean_person_name("B. M. Schröder") == "B. M. Schröder"


def test_bestandsnamen_bleiben_zeichengleich():
    """Regressionsprobe über die Bestands-Fixtures: kein einziger Name darf
    sich durch die SH-Anreden ändern."""
    golden = json.loads(_fix("session_bestand_golden.json"))
    namen = set()
    for slug in ("melle", "bohmte", "gmh", "badessen", "bramsche"):
        for m in A.parse_gremium_mitglieder(_fix(f"session_kp0040_{slug}.html"),
                                            "https://x/bi/",
                                            clean_name=SS.clean_person_name):
            namen.add(m["name"])
    assert sorted(namen) == golden["namen"]


# ---------------------------------------------------------------------------
# 8. SH-Ämter
# ---------------------------------------------------------------------------
def test_buergervorsteher_ist_der_ratsvorsitz_auf_schleswig_holsteinisch():
    a = aemter.amt("Bürgervorsteher", "Rat")
    assert a["rang"] == aemter.RANG_RATSVORSITZ
    assert a["amt"] == "Bürgervorsteher"
    assert a["generisch"] is False
    assert aemter.amt("Bürgervorsteherin")["rang"] == aemter.RANG_RATSVORSITZ
    # Schrägstrichform nur mit bekanntem Geschlecht auflösen.
    assert aemter.amt("Bürgervorsteher/in", gender="female")["amt"] == "Bürgervorsteherin"
    assert aemter.amt("Bürgervorsteher/in")["amt"] == "Bürgervorsteher/in"


def test_amtsvorsteher_und_amtsdirektor_sind_das_spitzenamt_eines_amtes():
    for rolle in ("Amtsvorsteher", "Amtsvorsteherin", "Amtsdirektor", "Amtsdirektorin"):
        assert aemter.amt(rolle)["rang"] == aemter.RANG_SPITZE, rolle
    # Stellvertretungen zählen NUR beim Spitzenamt (Modulregel 3).
    assert aemter.amt("stellv. Amtsvorsteher")["rang"] == aemter.RANG_SPITZE_STV
    assert aemter.amt("1. Stellv. Amtsvorsteherin")["rang"] == aemter.RANG_SPITZE_STV


def test_senatorin_ist_ein_amt_der_stadtverordnete_nicht():
    assert aemter.amt("Senatorin")["amt"] == "Senatorin"
    assert aemter.amt("Senator")["rang"] == aemter.RANG_SPITZE_STV
    # Der Normalfall ist KEIN Amt — sonst trüge ihn jede Zeile der Liste.
    for rolle in ("Stadtverordneter", "Stadtverordnete", "Gemeindevertreter",
                  "Gemeindevertreterin", "Stadtvertreter", "Stadtvertreterin",
                  "Mitglied Stadtvertretung", "Mitglied Ausschuss",
                  "Stellvertretendes Mitglied", "Bürgerliches Mitglied",
                  "Verwaltung"):
        assert aemter.amt(rolle) is None, rolle


def test_ein_abgelegtes_sh_amt_ist_keines():
    assert aemter.amt("Bürgervorsteher a. D.") is None
    assert aemter.amt("ehem. Amtsvorsteher") is None
    # Die „Alt-"-Komposita müssen einzeln stehen, weil die Amts-Regexe als
    # Substring matchen — sonst wäre ein Altamtsvorsteher ein Spitzenamt.
    for rolle in ("Altamtsvorsteher", "Altamtsdirektorin", "Altbürgervorsteher"):
        assert aemter.amt(rolle) is None, rolle
    # Gegenprobe: „Altersvorsitzender" ist ein AMTIERENDER Vorsitz.
    assert aemter.amt("Altersvorsitzender")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ


def test_bestandsaemter_bleiben_unveraendert():
    """Regressionsprobe: kein SH-Begriff darf eine Bestandsrolle umdeuten."""
    golden = json.loads(_fix("session_bestand_golden.json"))
    for rolle, erwartet in golden["aemter"].items():
        a = aemter.amt(rolle)
        assert (a or {}).get("amt") == erwartet, rolle
