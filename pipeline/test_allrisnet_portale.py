"""Tests für ALLRIS-net-Portale mit besonderen Eigenheiten.

Sechs Testportale auf `adapter_allrisnet` (Fantasie-Orte, cfgs aus
tests/portal_cfgs.py): Amt Weidenbruch, Amt Rosenhagen-Land, Stadt Fliederstedt
(VG), Amt Nelkenfeld (Portal mit Stadt Tulpenau), Kreis Eschental, Gemeinde
Pappelwiese.

Getestet wird an drei Nähten: die Registry-Eigenheiten der cfgs,
`list_vorlagen` gegen eine Stub-Session bzw. gestubbte `_uebersicht`/`_seite`,
und die Bisektion mit datierter Spalte.
"""
import re
from datetime import date, timedelta

import pytest

import adapter_allrisnet as AN


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("slug,stadt,base", [
    ("allrisnetb", "Amt Weidenbruch", "https://allrisnet-b.example.org/public/"),
    ("allrisnetc", "Amt Rosenhagen-Land",
     "https://allrisnet-c.example.org/public/"),
    ("allrisnetd", "Verwaltungsgemeinschaft Fliederstedt",
     "https://allrisnet-d.example.org/public/"),
    ("allrisnete", "Verwaltungsgemeinschaft Tulpenau-Nelkenfeld",
     "https://allrisnet-e.example.org/public/"),
    ("allrisnetf", "Kreis Eschental",
     "https://allrisnet-f.example.org/public/"),
    ("allrisnetg", "Gemeinde Pappelwiese", "https://allrisnet-g.example.org/public/"),
])
def test_registry_traegt_die_testportale(slug, stadt, base):
    cfg = AN.CITIES[slug]
    assert (cfg["slug"], cfg["stadt"], cfg["base"]) == (slug, stadt, base)


def test_registry_nelkenfeld_kennt_seine_kommune_namen():
    # Das Portal trägt Stadt Tulpenau UND Amt Nelkenfeld; die Gremien
    # schreiben den Ort blank ans Ende („Gemeindevertretung Salbeikamp"). Der
    # Feldname ist derselbe wie bei adapter_allris und adapter_regisafe.
    assert "koerperschaften" not in PC.cfg("allrisnete")
    assert PC.cfg("allrisnete")["kommune_namen"] == (
        "Gemeinde Salbeikamp", "Gemeinde Thymianbüll", "Stadt Tulpenau",
        "Gemeinde Minzrade", "Gemeinde Moosbrand-Nelkenfeld", "Gemeinde Borretschau")


def test_registry_verwaltungsgemeinschaften_tragen_eine_default_kommune():
    # `stadt` ist der Portalname; wer im Split nicht aufgelöst wird, gehört der
    # federführenden Körperschaft, nicht der Verwaltungsgemeinschaft.
    assert PC.cfg("allrisnetd")["kommune_default"] == "Stadt Fliederstedt"
    assert PC.cfg("allrisnete")["kommune_default"] == "Amt Nelkenfeld"


def test_registry_pappelwiese_holt_vorlagen_ueber_die_tagesordnung():
    assert PC.cfg("allrisnetg")["vorlagen_ueber"] == "tagesordnung"
    assert "vorlagen_ueber" not in PC.cfg("allrisneta")


# ---------------------------------------------------------------------------
# Test-cfgs
# ---------------------------------------------------------------------------
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, AN)


# ---------------------------------------------------------------------------
# Bisektion: mit datierter Spalte genügt Vollständigkeit (A2)
# ---------------------------------------------------------------------------
def _datierte_tabelle(zeilen, total):
    """vo040-Tabelle MIT Spalte „Vorlage freigegeben" (Format Weidenbruch)."""
    tr = "".join(
        f'<tr><td class="vonr"><div>VO/{sid}</div></td>'
        f'<td class="betreff"><div><a href="./vo020?VOLFDNR={sid}">Titel {sid}</a></div></td>'
        f'<td class="filterSelectAT"><div>Fachbereich I</div></td>'
        f'<td><div>{tag.strftime("%d.%m.%Y")}</div></td>'
        f'<td><div>Beschlussvorlage</div></td></tr>'
        for sid, tag in zeilen)
    return (f'<div class="info">Zeige 1 bis {len(zeilen)} von {total}</div>'
            '<table><thead><tr class="headers">'
            '<th class="vonr"><span>Nummer</span></th>'
            '<th class="betreff"><span>Betreff</span></th>'
            '<th class="filterSelectAT"><span>Amt</span></th>'
            '<th><span>Vorlage freigegeben</span></th>'
            '<th><span>Art</span></th></tr></thead>'
            f'<tbody>{tr}</tbody></table>')


class _DatiertesPortal:
    """Stub für `_uebersicht`: filtert BEGINN/ENDE inklusiv, blättert bei
    PAGE_SIZE und rendert das Freigabedatum als Spalte."""

    def __init__(self, vorlagen):
        self.vorlagen = sorted(vorlagen.items(), key=lambda kv: kv[1])
        self.fenster = []

    def __call__(self, session, cfg, seite, query=""):
        m = re.fullmatch(r"BEGINN=(\d{8})&ENDE=(\d{8})", query)
        b, e = (date(int(g[:4]), int(g[4:6]), int(g[6:])) for g in m.groups())
        self.fenster.append((b, e))
        treffer = [(sid, tag) for sid, tag in self.vorlagen if b <= tag <= e]
        return _datierte_tabelle(treffer[:AN.PAGE_SIZE], len(treffer))


def _datierter_lauf(monkeypatch, vorlagen):
    portal = _DatiertesPortal(vorlagen)
    monkeypatch.setattr(AN, "_uebersicht", portal)
    monkeypatch.setattr(AN.time, "sleep", lambda *a, **k: None)
    recs = AN.list_vorlagen(None, PC.cfg("allrisnetb"), date.today() - timedelta(days=30))
    return portal, recs


def test_datierte_spalte_spart_die_tagesbisektion(monkeypatch):
    heute = date.today()
    vorlagen = {"1": heute - timedelta(days=3), "2": heute - timedelta(days=10),
                "3": heute - timedelta(days=10)}
    portal, recs = _datierter_lauf(monkeypatch, vorlagen)
    assert len(portal.fenster) == 1              # eine Antwort, vollständig und datiert
    assert {r["source_id"]: r["freigabedatum"] for r in recs.values()} == {
        sid: tag.isoformat() for sid, tag in vorlagen.items()}


def test_datierte_spalte_teilt_nur_bis_jede_antwort_vollstaendig_ist(monkeypatch):
    heute = date.today()
    vorlagen = {str(i): heute - timedelta(days=i % 20) for i in range(40)}
    portal, recs = _datierter_lauf(monkeypatch, vorlagen)
    assert len(recs) == 40
    assert all(recs[k]["freigabedatum"] == vorlagen[recs[k]["source_id"]].isoformat()
               for k in recs)
    # Weit weniger Abrufe als eine Teilung bis auf 20 Einzeltage.
    assert len(portal.fenster) <= 7
    assert all(b < e for b, e in portal.fenster)


# ---------------------------------------------------------------------------
# Redirect = Fehler (A4): ein abgeschaltetes Listing darf nicht still leer sein
# ---------------------------------------------------------------------------
class _Antwort:
    def __init__(self, url, text, history=()):
        self.url, self.text, self.history = url, text, list(history)
        self.status_code, self.encoding, self.headers = 200, "utf-8", {}

    def raise_for_status(self):
        pass


class _StubSession:
    """Spielt ein Wicket-Portal: `umleitung` bildet eine Maske auf das Ziel
    ihres 302 ab, `ajax` liefert je Maske das Tabellen-HTML der AJAX-Antwort."""

    def __init__(self, base, umleitung=None, ajax=None):
        self.base, self.umleitung, self.ajax = base, umleitung or {}, ajax or {}
        self.abrufe = []

    def get(self, url, timeout=None, headers=None, **kw):
        self.abrufe.append(url)
        pfad = url[len(self.base):]
        maske = re.match(r"[a-z]+\d+", pfad).group(0)
        if headers and headers.get("Wicket-Ajax"):
            return _Antwort(url, f'<ajax-response><component><![CDATA['
                                 f'{self.ajax.get(maske, "")}]]></component></ajax-response>')
        history = []
        if maske in self.umleitung:
            history = [_Antwort(url, "")]
            pfad = self.umleitung[maske]
            maske = re.match(r"[a-z]+\d+", pfad).group(0)
        huelle = ('<script>Wicket.Timer.set("id1", function(){Wicket.Ajax.ajax('
                  f'{{"u":"./{maske}?1-1.0-&BEGINN=1&ENDE=2"}})}}, 10);</script>')
        return _Antwort(self.base + pfad, huelle, history)


def test_vorlagen_umleitung_auf_eine_andere_maske_wirft(monkeypatch):
    # Pappelwiese: vo040 antwortet mit 302 auf si010. Ohne Prüfung läse der
    # Vorlagen-Pass die Kalenderseite, fände keinen vo040-Timer und meldete
    # still „0 Vorlagen".
    monkeypatch.setattr(AN.time, "sleep", lambda *a, **k: None)
    cfg = {**PC.cfg("allrisnetg"), "vorlagen_ueber": None}
    s = _StubSession(cfg["base"], umleitung={"vo040": "si010"})
    with pytest.raises(RuntimeError, match="leitet um"):
        AN.list_vorlagen(s, cfg, date.today() - timedelta(days=30))


# ---------------------------------------------------------------------------
# Pappelwiese: Vorlagen über die Tagesordnungen (A5)
# ---------------------------------------------------------------------------
def _pappelwiese_lauf(monkeypatch, kalender):
    cfg = PC.cfg("allrisnetg")
    abrufe = []

    def uebersicht(session, c, seite, query=""):
        abrufe.append(seite)
        assert seite == "si010", "vo040 ist bei Pappelwiese abgeschaltet"
        return kalender

    def seite(session, c, pfad):
        return "<html></html>"

    monkeypatch.setattr(AN, "_uebersicht", uebersicht)
    monkeypatch.setattr(AN, "_seite", seite)
    monkeypatch.setattr(AN.time, "sleep", lambda *a, **k: None)
    return abrufe, AN.list_vorlagen(None, cfg, date.today() - timedelta(days=30))


def test_pappelwiese_ohne_sitzung_im_fenster_meldet_sich(monkeypatch, capsys):
    _, recs = _pappelwiese_lauf(monkeypatch, kalender="")
    assert recs == {}
    assert "WARN" in capsys.readouterr().out
