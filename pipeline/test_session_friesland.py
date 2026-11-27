"""Sechs Portale am SOMACOS-SessionNet-Adapter.

Gemeinde Wangerland, Gemeinde Sande, Stadt Wilhelmshaven und drei erfundene
Testportale (Stadt Probesand, Stadt Beispielburg, Landkreis Beispielkreis)
laufen auf derselben Software wie die übrigen SessionNet-Kommunen (SessionNet
5.5.5 KP2 bis 5.5.7, Layout 6): kein Mandanten-Dropdown, kein Gate, alle Parser
liefern unverändert.
Zwei Eigenheiten stehen in der Registry, eine im Arten-Mapping:

1. **Drei Portale ohne `/bi/`** (Probesand, Beispielburg, Landkreis): die Masken
   liegen direkt unter der Root, `/bi/` antwortet dort 404.
2. **Wilhelmshaven liefert `do0040` in 3,9 MB am Stück** (40,5 s lokal), der
   60-s-Default reicht aus der Cloud nicht verlässlich.
3. **Neue Rohwerte der Vorlagenart**: „Infovorlage" (Landkreis)
   und „Anträge" (Wangerland, Wilhelmshaven). Ohne Mapping bekämen sie nie
   eine Kurzzusammenfassung — `summary_prompt.PROMPTS` schlägt exakt nach.

Kein Netz.
"""
import adapter_session as A
import scrape_incremental as SI
import scrape_stammdaten as SS

NEU = {
    "wangerland": ("Gemeinde Wangerland", "https://ratsinfo.wangerland.org/bi/"),
    "sande": ("Gemeinde Sande", "https://ratsinfo.sande.de/bi/"),
    "sessionk": ("Stadt Probesand", "https://session-k.example.org/"),
    "sessionl": ("Stadt Beispielburg", "https://session-l.example.org/"),
    "sessionm": ("Landkreis Beispielkreis", "https://session-m.example.org/"),
    "wilhelmshaven": ("Stadt Wilhelmshaven",
                      "https://ratsinformation.wilhelmshaven.de/bi/"),
}


def test_die_sechs_portale_stehen_in_der_session_registry():
    for slug, (stadt, base) in NEU.items():
        cfg = A.CITIES[slug]
        assert cfg["slug"] == slug
        assert cfg["stadt"] == stadt
        assert cfg["base"] == base


def test_masken_ohne_bi_praefix_liegen_unter_der_root():
    assert A.maske(A.CITIES["sessionl"], "vo0050") == \
        "https://session-l.example.org/vo0050.asp"


def test_wilhelmshaven_bekommt_den_langen_timeout():
    assert A._timeout(A.CITIES["wilhelmshaven"]) >= 180
    assert A._timeout(A.CITIES["sessionl"]) == A.TIMEOUT_DEFAULT


def test_keines_der_sechs_portale_iteriert_mandanten():
    # Kein Dropdown an der Quelle — eine Iteration zöge fremde Mandanten ein.
    for slug in NEU:
        assert not A.CITIES[slug].get("mandanten_iterieren")


#: Anonymisierte Testportale, nur in den Test-cfgs (tests/portal_cfgs.py).
ENTFERNT = {"sessionk", "sessionl", "sessionm"}


def test_die_sechs_slugs_laufen_im_stundenjob_und_in_den_stammdaten_mit():
    stundenjob = {c["slug"] for c in SI.select_cities(SI._REGISTRIES, [])}
    assert set(NEU) - ENTFERNT <= stundenjob
    assert set(NEU) - ENTFERNT <= set(SS.ALL_SLUGS)


def test_infovorlage_ist_eine_mitteilungsvorlage():
    assert A.normalize_art("Infovorlage") == "Mitteilungsvorlage"


def test_antraege_im_plural_sind_ein_antrag():
    assert A.normalize_art("Anträge") == "Antrag"
    # Nichts im Bestand verschiebt sich.
    assert A.normalize_art("Antrag") == "Antrag"
    assert A.normalize_art("Änderungsantrag") == "Antrag"
    assert A.normalize_art("Sitzungsvorlage") == "Sitzungsvorlage"


# ---------------------------------------------------------------------------
# Wilhelmshaven: do0040 ist erst ab Mai 2026 vollständig
# ---------------------------------------------------------------------------
# Live gemessen am 2026-09-23: `do0040` ab 2024-01-01 und ab 2026-01-01 liefert
# byte-identisch dasselbe, und die älteste Vorlage darin ist vom Mai 2026 — die
# Vorlagen-Recherche `vo0040` findet für dieselben zwölf Monate 224 statt 100.
# Die Sitzungen davor fehlen ebenso (9 statt ~15 im Monat). Sie existieren an
# der Quelle vollständig, nur die Freigabe-Liste führt sie nicht.
import os
import re
from datetime import date

import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, A)

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
WHV = "https://ratsinformation.wilhelmshaven.de/bi/"


def _fix(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class _Resp:
    def __init__(self, text):
        self.text, self.status_code, self.encoding = text, 200, "utf-8"

    def raise_for_status(self):
        pass


class _FakeSession:
    """Routet nach Maskenname und Kennung auf gekürzte Portal-Antworten.

    Die Detailseiten gibt es nur für die drei Kennungen der Recherche; jede
    andere Kennung wirft — ein falsch gebauter Link fällt so auf, statt still
    dieselbe Seite zu bekommen. `kaputt` sind Kennungen, deren Detailseite mit
    einem Serverfehler antwortet, `ohne_beratung` solche ohne datierte Beratung."""

    KVONR = ("58625", "58629", "58648")

    def __init__(self, do0040="<html></html>", kaputt=(), ohne_beratung=()):
        self.do0040 = do0040
        self.kaputt, self.ohne_beratung = set(kaputt), set(ohne_beratung)
        self.gets, self.posts = [], []

    def _kvonr(self, url):
        kvonr = re.search(r"__kvonr=(\d+)", url).group(1)
        if kvonr not in self.KVONR:
            raise AssertionError(f"unbekannte Vorlage {url}")
        if kvonr in self.kaputt:
            raise ConnectionError(f"502 {url}")
        return kvonr

    def get(self, url, timeout=None, **kw):
        self.gets.append(url)
        if "do0040" in url:
            return _Resp(self.do0040)
        if "vo0050" in url:
            self._kvonr(url)
            return _Resp(_fix("session_wilhelmshaven_vo0050_58222.html"))
        if "vo0053" in url:
            if self._kvonr(url) in self.ohne_beratung:
                return _Resp("<html></html>")
            return _Resp(_fix("session_wilhelmshaven_vo0053_58222.html"))
        if "si0040" in url:
            return _Resp(_fix("session_wilhelmshaven_si0040_2026_03.html"))
        if "si0057" in url:
            return _Resp(_fix("session_wilhelmshaven_si0057_54073.html"))
        raise AssertionError(url)

    def post(self, url, data=None, timeout=None, **kw):
        self.posts.append((url, data))
        assert "vo0040" in url
        return _Resp(_fix("session_wilhelmshaven_vo0040_recherche.html"))


@pytest.fixture
def _ohne_pausen(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda *_a, **_k: None)


def test_wilhelmshaven_traegt_die_grenze_der_freigabeliste():
    assert A.CITIES["wilhelmshaven"]["do0040_vollstaendig_ab"] == "2026-05-01"
    for slug in ("sessionl", "sande", "sessionk", "wangerland", "sessionm", "melle"):
        assert "do0040_vollstaendig_ab" not in A.CITIES[slug]


def test_die_recherche_liefert_die_vorlagen_ihres_zeitraums():
    treffer = A.parse_vorlagen_recherche(_fix("session_wilhelmshaven_vo0040_recherche.html"))
    assert sorted(treffer) == ["58625", "58629", "58648"]
    assert treffer["58629"].startswith("Annahme von Zuwendungen")


def test_der_kopf_der_vorlage_nennt_betreff_nummer_und_art():
    kopf = A.parse_vorlage_kopf(_fix("session_wilhelmshaven_vo0050_58222.html"))
    assert kopf["vorlagennummer"] == "523/2025"
    assert kopf["art"] == "DÜ-Fraktionsantrag"
    assert kopf["betreff"].startswith("Gemeinsamer Antrag Gruppe WIN@WBV")


def test_die_sitzungsseite_liefert_nur_die_dokumente_der_sitzung():
    # Die TOP-Tabelle trägt Vorlagen und Anlagen — die sind keine
    # Sitzungsdokumente und kämen sonst doppelt in den Bestand.
    docs = A.parse_sitzung_kopfdokumente(_fix("session_wilhelmshaven_si0057_54073.html"), WHV)
    assert [d["doktyp"] for d in docs] == ["einladung"] * 3
    assert all(d["pdf_url"].startswith(WHV + "getfile.asp?id=") for d in docs)


def test_vorlagen_vor_der_grenze_kommen_aus_der_recherche(_ohne_pausen):
    sess = _FakeSession()
    recs = A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2025, 6, 1))
    assert len(sess.posts) == 1
    daten = sess.posts[0][1]
    # Bis 60 Tage ÜBER die Grenze: die Recherche schneidet nach Beratung,
    # do0040 nach Freigabe. Eine im April freigegebene, erst im Mai beratene
    # Vorlage läge sonst in keinem der beiden Sätze.
    assert (daten["__axxdat_full"], daten["__exxdat_full"]) == ("2025-06-01", "2026-06-30")
    assert sorted(r["source_id"] for r in recs.values()) == ["58625", "58629", "58648"]
    rec = recs["wilhelmshaven:58629"]
    # Das Datum ist die früheste Beratung — die Seite selbst führt keins.
    assert rec["freigabedatum"] == "2025-06-16"
    assert rec["vorlagenart"] == "Antrag"
    assert rec["kommune"] == "Stadt Wilhelmshaven"
    # Der Betreff kommt aus dem Kopf der Detailseite (die Trefferliste kürzt
    # nicht, aber nur die Detailseite ist dieselbe Quelle wie beim do0040-Weg).
    # Die Fake-Session liefert für jede Vorlage dieselbe Seite.
    assert rec["betreff"].startswith("Gemeinsamer Antrag Gruppe WIN@WBV")


def test_eine_vorlage_mit_beratung_vor_dem_fenster_bleibt_draussen(_ohne_pausen):
    # Dieselbe Regel wie bei do0040: was vor dem Fenster freigegeben ist, kommt
    # nicht herein — auch wenn es im Fenster noch einmal beraten wurde.
    recs = A.list_vorlagen(_FakeSession(), A.CITIES["wilhelmshaven"], date(2025, 9, 23))
    assert recs == {}


def test_der_stundenlauf_fragt_die_recherche_nie(_ohne_pausen):
    sess = _FakeSession()
    A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2026, 8, 24))
    A.list_sitzungsdokumente(sess, A.CITIES["wilhelmshaven"], date(2026, 7, 25))
    assert sess.posts == []
    assert [u for u in sess.gets if "do0040" not in u] == []


def test_sitzungen_vor_der_grenze_kommen_aus_dem_kalender(_ohne_pausen):
    sess = _FakeSession()
    cfg = dict(A.CITIES["wilhelmshaven"], do0040_vollstaendig_ab="2026-04-01")
    sitzungen = A.list_sitzungsdokumente(sess, cfg, date(2026, 3, 1))
    # März bis Mai: die Grenze plus 60 Tage Überlappung (s. Recherche).
    assert len([u for u in sess.gets if "si0040" in u]) == 3
    assert len(sitzungen) == 14
    s0 = sitzungen[0]
    assert s0["ksinr"] and s0["sitzungsdatum"].startswith("2026-03")
    assert [d["doktyp"] for d in s0["dokumente"]] == ["einladung"] * 3


_DO0040_MIT_58629 = """<html><body><table><tbody><tr>
<td class="doart">Beschlussvorlage</td>
<td class="dovorgang"><a href="vo0050.asp?__kvonr=58629">Annahme von Zuwendungen</a></td>
<td class="dopagel"></td>
<td><div class="smc-dg-ds-1"><a href="getfile.asp?id=1&amp;type=do">Vorlage</a>
<ul class="smc-detail-list"><li>12.05.2026</li></ul></div></td>
</tr></tbody></table></body></html>"""


def test_was_do0040_fuehrt_holt_die_recherche_nicht_noch_einmal(_ohne_pausen):
    sess = _FakeSession(do0040=_DO0040_MIT_58629)
    recs = A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2025, 6, 1))
    assert recs["wilhelmshaven:58629"]["freigabedatum"] == "2026-05-12"   # aus do0040
    assert not [u for u in sess.gets if "__kvonr=58629" in u]


def test_ohne_datierte_beratung_bleibt_die_vorlage_draussen(_ohne_pausen):
    # Ohne Datum rutschte sie durch Fensterfilter UND Summary-Stichtag (beide
    # behalten Undatiertes). Ein leeres vo0053 ist ein Abruffehler, keine
    # Aussage über die Vorlage.
    sess = _FakeSession(ohne_beratung={"58625"})
    recs = A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2025, 6, 1))
    assert sorted(r["source_id"] for r in recs.values()) == ["58629", "58648"]


def test_eine_kaputte_detailseite_kippt_den_pass_nicht(_ohne_pausen):
    sess = _FakeSession(kaputt={"58629"})
    recs = A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2025, 6, 1))
    assert sorted(r["source_id"] for r in recs.values()) == ["58625", "58648"]


def test_scheitern_alle_detailseiten_wirft_der_pass(_ohne_pausen):
    sess = _FakeSession(kaputt=set(_FakeSession.KVONR))
    with pytest.raises(RuntimeError):
        A.list_vorlagen(sess, A.CITIES["wilhelmshaven"], date(2025, 6, 1))


def test_ein_mandanten_portal_bekommt_keine_recherche(_ohne_pausen):
    # Die Recherche kennt keine Mandantenspalte; jede Vorlage fiele aufs Amt.
    cfg = dict(PC.cfg("sessiond"), do0040_vollstaendig_ab="2026-05-01")
    with pytest.raises(ValueError):
        A.list_vorlagen(_FakeSession(), cfg, date(2025, 6, 1))


def test_der_summary_stichtag_kennt_nur_registrierte_slugs():
    # Ein Tippfehler im Slug hebelte die Bremse still aus.
    import build_summaries as bs
    alle = {s for reg in SI._REGISTRIES for s in reg}
    assert set(bs.ZUSAMMENFASSUNG_AB) <= alle
