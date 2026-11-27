"""Integration der 8 neuen SOMACOS-SessionNet-Kommunen (itebo-Hosting) in den
generischen Session-Adapter. Alle laufen auf derselben Software (SessionNet 5.5.5
bi, Layout 6) wie Melle/Bersenbrück/GMHütte, daher greifen die bestehenden Parser
unverändert — geprüft gegen gekürzte Fixtures. Kein Netz."""
import os
import re
from datetime import date
from unittest.mock import MagicMock

import adapter_session as A
import adapter_allris as AL
import adapter_gremieninfo as GI
import scrape_stammdaten
import doktypen
from tests import portal_cfgs as PC

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")

NEUE = ["hilter", "badlaer", "badrothenfelde", "glandorf",
        "bohmte", "badessen", "neuenkirchen", "fuerstenau"]

# Zweite Welle: Bramsche/Belm mit /bi/-Base. Die Root-Base-Variante (Installation
# OHNE /bi/-Präfix direkt unter Root) prüft die Test-cfg sessionj aus
# tests/portal_cfgs.py.
NEUE2 = ["bramsche", "belm"]


def test_neue_slugs_in_registry_mit_gueltiger_base():
    for slug in NEUE:
        assert slug in A.CITIES, f"{slug} fehlt in adapter_session.CITIES"
        cfg = A.CITIES[slug]
        assert cfg["slug"] == slug
        assert cfg["base"].endswith("/bi/"), cfg["base"]
        assert cfg["base"].startswith("https://")


def test_welle2_slugs_in_registry_mit_gueltiger_base():
    for slug in NEUE2:
        assert slug in A.CITIES, f"{slug} fehlt in adapter_session.CITIES"
        cfg = A.CITIES[slug]
        assert cfg["slug"] == slug
        assert cfg["base"].startswith("https://")
        assert cfg["base"].endswith("/"), cfg["base"]
    # Portal J ist die Root-Base-Variante; die anderen haben das /bi/-Präfix
    assert "sessionj" not in A.CITIES
    assert PC.cfg("sessionj")["base"] == "https://session-j.example.org/"
    for slug in ("bramsche", "belm"):
        assert A.CITIES[slug]["base"].endswith("/bi/"), A.CITIES[slug]["base"]


def test_slugs_kollisionsfrei_und_env_var_tauglich():
    # env-var-tauglich (HC_PING_<SLUG_UPPER>): nur Kleinbuchstaben
    for slug in NEUE + NEUE2:
        assert re.fullmatch(r"[a-z]+", slug), slug
    # kollisionsfrei gegen die anderen Registries
    fremde = set(AL.CITIES) | set(GI.CITIES)
    assert fremde.isdisjoint(NEUE + NEUE2)
    assert len(set(NEUE + NEUE2)) == len(NEUE + NEUE2)


def test_stammdaten_all_slugs_enthaelt_neue_automatisch():
    for slug in NEUE + NEUE2:
        assert slug in scrape_stammdaten.ALL_SLUGS


def _mock_session(html):
    sess = MagicMock()
    resp = MagicMock()
    resp.text = html
    resp.raise_for_status = lambda: None
    sess.get.return_value = resp
    return sess


def test_itebo_sitzungsprotokoll_wird_erfasst():
    # bohmte nutzt den Marker 'NS' (nicht im Marker-Map) -> Label-Fallback
    # 'Niederschrift' greift und klassifiziert korrekt als protokoll; die
    # 'BM'-Bekanntmachung derselben Zeile ist seit 2026-09-24 die Einladung.
    html = open(os.path.join(FIX, "session_do0040_itebo.html"), encoding="utf-8").read()
    base = A.CITIES["bohmte"]["base"]
    sitzungen = A.parse_sitzungsdokumente(html, base)
    assert len(sitzungen) == 1
    s = sitzungen[0]
    assert s["gremium"] == "Ausschuss für Bauen und Planen"
    assert s["sitzungsdatum"] == "2026-04-13"
    assert s["ksinr"] == "1088"
    assert s["detail_url"] == base + "si0057.asp?__ksinr=1088"
    doks = s["dokumente"]
    assert [d["doktyp"] for d in doks] == ["protokoll", "einladung"]
    assert doks[0]["quelle_doc_id"] == "48006"
    assert doks[0]["pdf_url"] == base + "getfile.asp?id=48006&type=do"


def test_itebo_list_vorlagen_ueber_gemockte_session():
    html = open(os.path.join(FIX, "session_do0040_itebo.html"), encoding="utf-8").read()
    cfg = A.CITIES["bohmte"]
    recs = A.list_vorlagen(_mock_session(html), cfg, date(2026, 4, 10))
    # 2 Beschlussvorlagen mit vo0050-Link; die Sitzungszeile ist keine Vorlage
    assert len(recs) == 2
    by_src = {r["source_id"]: r for r in recs.values()}
    assert set(by_src) == {"5098", "5066"}
    v = by_src["5098"]
    assert v["slug"] == "bohmte"
    assert v["vorlagenart"] == "Beschlussvorlage"
    assert v["kommune"] == "Gemeinde Bohmte"
    assert v["detail_url"] == cfg["base"] + "vo0050.asp?__kvonr=5098"


# Eine do0040-Vorlagenzeile, in der EINE Anlage ein Datum im Titel trägt
# ("... bis 31.12.2028", das Enddatum einer öffentlich-rechtlichen Vereinbarung).
# Das echte Dokumentdatum beider Anlagen steht in der Detail-Liste (25.11.2025).
# Nachbau der realen Bad-Essen-Zeile BV/FD5/2025/762 (kvonr=1477).
_DO0040_TITELDATUM = """<html><body><table>
<tr class="smc-t-r-l">
  <td class="smc-t-cl991 doart" data-label="Vorgang">Beschlussvorlage</td>
  <td class="smc-t-cl991 dovorgang">
    <a class="smce-a-u smc-link-normal" href="vo0050.asp?__kvonr=1477"
       title="Vorlage anzeigen: Willkommensbüro Wittlager Land">Willkommensbüro Wittlager Land: Weitere Fortsetzung der interkommunalen Zusammenarbeit im Wittlager Land</a>
  </td>
  <td class="smc-t-cl991 dopagel" data-label="Mandant">Gemeinde Bad Essen</td>
  <td class="smc-t-cl991 xxdocs"><div class="smc-dg-c-2-11 smc-documents smc-pr-n">
    <div class="smc-dg-ds-1 col-lg-6 smc-d-el smc-d-ex" id="smcy1"><div class="smc-doc-content">
      <div class="smc-el-h smc-link-normal smc_datatype_do smc-t-r991">
        <a class="smce-a-u smc-link-normal" href="getfile.asp?id=53753&amp;type=do"
           title="Dokument Download Dateityp: pdf">örV Willkommensbüro zum 01.01.26 bis 31.12.2028</a></div>
      <ul class="list-inline smc-detail-list smc_datatype_do smc-t-r991"><li class="list-inline-item">25.11.2025</li><li class="list-inline-item">119 KB</li></ul>
    </div></div>
    <div class="smc-dg-ds-1 col-lg-6 smc-d-el" id="smcy2"><div class="smc-doc-content">
      <div class="smc-el-h smc-link-normal smc_datatype_do smc-t-r991">
        <a class="smce-a-u smc-link-normal" href="getfile.asp?id=53717&amp;type=do"
           title="Dokument Download Dateityp: pdf">Vorlage</a></div>
      <ul class="list-inline smc-detail-list smc_datatype_do smc-t-r991"><li class="list-inline-item">25.11.2025</li><li class="list-inline-item">182 KB</li></ul>
    </div></div>
  </div></td>
</tr>
</table></body></html>"""


def test_freigabedatum_ignoriert_datum_im_anlagentitel():
    # Regression: ein Datum im Dokumenttitel ("bis 31.12.2028") darf NICHT als
    # Freigabedatum durchschlagen. Das echte Datum steht in der Detail-Liste.
    cfg = A.CITIES["badessen"]
    recs = A.list_vorlagen(_mock_session(_DO0040_TITELDATUM), cfg, date(2025, 11, 1))
    assert len(recs) == 1
    v = next(iter(recs.values()))
    assert v["source_id"] == "1477"
    assert v["freigabedatum"] == "2025-11-25"


def test_samtgemeinde_kommune_split_aus_mandant():
    # Fürstenau-Portal: der Mandant (dopagel) trägt die Mitgliedskommune, nicht
    # die Samtgemeinde -> kommune_from_dienststelle trennt sie im Explorer-Filter.
    html = open(os.path.join(FIX, "session_do0040_fuerstenau.html"), encoding="utf-8").read()
    cfg = A.CITIES["fuerstenau"]
    assert cfg["stadt"] == "Samtgemeinde Fürstenau"
    recs = A.list_vorlagen(_mock_session(html), cfg, date(2026, 4, 10))
    kommunen = {r["source_id"]: r["kommune"] for r in recs.values()}
    assert kommunen["7458"] == "Gemeinde Berge"
    assert kommunen["7420"] == "Stadt Fürstenau"
    # Direktprüfung des reinen Klassifizierers auf einem echten Mandant-String
    assert doktypen.kommune_from_dienststelle("Gemeinde Berge", cfg["stadt"]) == "Gemeinde Berge"


def test_fuerstenau_person_detail_kontakt_deobfuskiert():
    # SG Fürstenau liefert volle Kontaktdaten; E-Mail/Telefon/Mobil sind per
    # CSS-rtl-Trick verschleiert und werden vom bestehenden Parser entschlüsselt.
    html = open(os.path.join(FIX, "session_person_fuerstenau.html"), encoding="utf-8").read()
    p = A.parse_person_detail(html, A.CITIES["fuerstenau"]["base"])
    assert p["name"] == "Ralf Albers"
    assert p["email"] == "r.beispiel@example.org"
    assert p["telefon"] == "0000 000000"
    assert p["mobil"] == "0000 000002"
    assert p["anschrift"] == "00000 Musterort"


def test_person_foto_url_wird_absolutiert():
    # Fürstenau-Personen tragen selten ein Foto; die Foto-Absolutierung (im/pe<N>.jpg
    # -> absolute Portal-URL) wird darum an einem synthetischen, aber strukturechten
    # SessionNet-Snippet mit der Fürstenau-Base geprüft.
    html = ('<html><head><title>SessionNet | Max Muster</title></head><body>'
            '<img class="smcimgperson" src="im/pe738.jpg" alt="" /></body></html>')
    p = A.parse_person_detail(html, A.CITIES["fuerstenau"]["base"])
    assert p["foto_url"] == "https://fuerstenauris.itebo.de/bi/im/pe738.jpg"
