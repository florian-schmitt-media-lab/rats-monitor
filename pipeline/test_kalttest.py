"""Täglicher Kalttest der Live-Seite (kalttest.py).

Getestet wird an drei Stellen: den reinen Funktionen (Cookie, Stichprobe,
Bewertung) und an `main` mit gestubbtem HTTP und gestubbten Pings. Alles
offline.
"""
import kalttest as kt


# --- Cookie ------------------------------------------------------------------

def test_cookie_token_ist_byte_gleich_mit_signsession_aus_dem_frontend():
    # Literal einmalig erzeugt mit frontend/lib/user-session-core.ts:
    # signSession({email: "abnahme-kalttest@redaktion.example", name: "Kalttest"},
    #             "test-geheimnis", 1790000000000)
    erwartet = ("eyJlbWFpbCI6ImFibmFobWUta2FsdHRlc3RAcmVkYWt0aW9uLmV4YW1wbGUiLCJuYW1lIjoiS2Fs"
                "dHRlc3QiLCJpYXQiOjE3OTAwMDAwMDAwMDB9.6Ai4rlZ5Z4kvMlD3d90lkl8VPmVo8EHf8q5NtzMjxPo")
    assert kt.cookie_token("abnahme-kalttest@redaktion.example", "test-geheimnis",
                           1790000000000) == erwartet


# --- Stichprobe --------------------------------------------------------------

def _records(n):
    return [{"id": f"melle:{i}", "slug": "melle"} for i in range(n)]


def test_stichprobe_zieht_n_verschiedene_vorlagen_zufaellig():
    import random
    records = _records(50)
    a = kt.stichprobe(records, 8, random.Random(1))
    b = kt.stichprobe(records, 8, random.Random(2))
    assert len(a) == 8 and len(set(a)) == 8
    assert all(p.startswith("/vorlage/melle/") for p in a)
    assert {p.rsplit("/", 1)[1] for p in a} <= {str(i) for i in range(50)}
    assert a != b       # anderer Zufall, andere Vorlagen: jeden Tag unbesuchte


def test_stichprobe_teilt_am_ersten_doppelpunkt_und_kodiert_wie_das_frontend():
    # Manche Quell-Kennungen tragen selbst Doppelpunkt und Schrägstrich
    # (frontend/lib/id-pfad.ts, idZuPfad mit encodeURIComponent).
    import random
    records = [{"id": "lindental:VO/2026:12"}, {"id": "kaputt"}]
    assert kt.stichprobe(records, 5, random.Random(0)) == ["/vorlage/lindental/VO%2F2026%3A12"]


# --- Bewertung ---------------------------------------------------------------

BUDGETS = {
    "region": "fra1",
    "stichprobe": {"vorlagen": 4, "max_ziehungen": 8, "mindestens_unbesucht": 2},
    "budgets": {
        "vorlage_erste_erzeugung_kalt": {"budget_s": 5.0},
        "vorlage_erste_erzeugung_warm": {"budget_s": 1.0},
        "heute_ttfb": {"budget_s": 1.2},
        "suche_warm": {"budget_s": 1.0},
    },
}


def _m(sekunden, status=200, cache="MISS", region="fra1::fra1::x1"):
    return {"pfad": "/x", "status": status, "sekunden": sekunden,
            "cache": cache, "region": region}


def _gruen():
    return {
        "vorlage_erste_erzeugung_kalt": [_m(2.5)],
        "vorlage_erste_erzeugung_warm": [_m(0.3), _m(0.4)],
        "heute_ttfb": [_m(0.4, cache="HIT", region="fra1::x2")],
        # Such-Dienst: Cloud Run, kein Vercel-Header
        "suche_warm": [_m(0.2, cache=None, region=None)],
    }


def test_alles_im_budget_ist_ok():
    erg = kt.bewerte(_gruen(), BUDGETS)
    assert erg.status == "ok"
    assert "heute_ttfb ist=0.40 budget=1.20" in erg.zeilen


def test_ueber_budget_ist_verletzt_und_nennt_nur_die_verletzten_zeilen():
    m = _gruen()
    m["vorlage_erste_erzeugung_warm"] = [_m(0.3), _m(1.7)]    # die langsamste zählt
    erg = kt.bewerte(m, BUDGETS)
    assert erg.status == "verletzt"
    assert erg.zeilen == ["vorlage_erste_erzeugung_warm ist=1.70 budget=1.00"]


def test_fehlende_messung_ist_nicht_messbar():
    m = _gruen()
    del m["suche_warm"]
    erg = kt.bewerte(m, BUDGETS)
    assert erg.status == "nicht_messbar"
    assert any(z.startswith("suche_warm") and "fehlt" in z for z in erg.zeilen)


def test_401_umleitung_und_5xx_sind_nicht_messbar():
    # 401 heißt: Cookie abgewiesen (Secret gedreht?). Eine Umleitung auf
    # /anmelden ebenso. 5xx misst einen Fehler, keine Ladezeit.
    for status in (401, 307, 500, 503):
        m = _gruen()
        m["heute_ttfb"] = [_m(0.1, status=status, region="fra1::x2")]
        erg = kt.bewerte(m, BUDGETS)
        assert erg.status == "nicht_messbar", status
        assert any(z.startswith("heute_ttfb") and f"HTTP {status}" in z
                   for z in erg.zeilen), status


def test_netzfehler_ohne_antwort_ist_nicht_messbar():
    m = _gruen()
    m["suche_warm"] = [{"pfad": "/search", "status": None, "sekunden": None,
                        "cache": None, "region": None, "fehler": "ReadTimeout"}]
    erg = kt.bewerte(m, BUDGETS)
    assert erg.status == "nicht_messbar"
    assert any("suche_warm" in z and "ReadTimeout" in z for z in erg.zeilen)


def test_funktion_ausserhalb_fra1_ist_nicht_messbar():
    # x-vercel-id: <edge>::<funktion>::<id>. iad1 hieße: der Region-Pin in
    # frontend/vercel.json ist weg, jede Zahl wäre Atlantik-Latenz.
    m = _gruen()
    m["vorlage_erste_erzeugung_kalt"] = [_m(2.0, region="fra1::iad1::abc")]
    erg = kt.bewerte(m, BUDGETS)
    assert erg.status == "nicht_messbar"
    assert any(z.startswith("vorlage_erste_erzeugung_kalt") and "iad1" in z
               for z in erg.zeilen)


def test_der_edge_pop_darf_woanders_stehen_nur_die_funktion_zaehlt():
    # vercel.json pinnt die Funktion, nicht den Edge-PoP: den wählt Vercel nach
    # Netznähe des Absenders (hier Google europe-west3). Ein CDN-Treffer nennt
    # nur den PoP und ist damit immer in Ordnung.
    m = _gruen()
    m["vorlage_erste_erzeugung_kalt"] = [_m(2.0, region="cdg1::fra1::abc")]
    m["heute_ttfb"] = [_m(0.4, cache="HIT", region="ams1::xyz")]
    assert kt.bewerte(m, BUDGETS).status == "ok"


def test_vercel_antwort_ohne_region_header_ist_nicht_messbar():
    m = _gruen()
    m["heute_ttfb"] = [_m(0.4, cache="HIT", region="")]
    assert kt.bewerte(m, BUDGETS).status == "nicht_messbar"


def test_zu_wenige_unbesuchte_vorlagen_sind_nicht_messbar():
    # Kamen fast nur CDN-Treffer, hat die Stichprobe die Funktion kaum
    # erreicht; eine einzelne kalte Zahl ist dann Zufall, kein Befund.
    import copy
    budgets = copy.deepcopy(BUDGETS)
    budgets["stichprobe"]["mindestens_unbesucht"] = 4
    erg = kt.bewerte(_gruen(), budgets)          # 1 kalt + 2 warm = 3 MISS
    assert erg.status == "nicht_messbar"
    assert any("3" in z and "unbesucht" in z for z in erg.zeilen)
    budgets["stichprobe"]["mindestens_unbesucht"] = 3
    assert kt.bewerte(_gruen(), budgets).status == "ok"


# --- main: Ablauf mit gestubbtem HTTP und gestubbten Pings -------------------

import datetime as _dt
import json as _json
import pathlib as _pathlib

BUDGET_DATEI = _pathlib.Path(__file__).resolve().parent.parent / "frontend" / "perf-budgets.json"
GCS = "https://storage.googleapis.com/example-ratsmonitor-data/data"
BASIS = "https://live.example"
SUCHE = "https://suche.example"


class _Antwort:
    def __init__(self, status=200, sekunden=0.1, headers=None, daten=None):
        self.status_code = status
        self.elapsed = _dt.timedelta(seconds=sekunden)
        self.headers = headers or {}
        self._daten = daten

    def json(self):
        return self._daten

    def close(self):
        pass


class _FakeHttp:
    """Beantwortet GCS-Indexe, Live-Seite und Such-Dienst; merkt sich jede
    Anfrage. `vorlage` bestimmt die Antwort je Vorlagen-Aufruf (Zähler)."""

    def __init__(self, vorlage=None, seite=None):
        self.anfragen = []
        self.n_vorlage = 0
        self.vorlage = vorlage or (lambda n: _Antwort(
            sekunden=0.2, headers={"x-vercel-cache": "MISS",
                                   "x-vercel-id": "fra1::fra1::v"}))
        self.seite = seite or (lambda pfad: _Antwort(
            sekunden=0.3, headers={"x-vercel-cache": "HIT", "x-vercel-id": "fra1::s"}))

    def get(self, url, headers=None, **kw):
        self.anfragen.append((url, dict(headers or {})))
        if url == f"{GCS}/explorer-aktuell.json":
            return _Antwort(daten={"records": [{"id": f"oparla:{i}"} for i in range(40)]})
        if url == f"{GCS}/gremien.json":
            return _Antwort(daten={"oparla": [
                {"id": "oparla:gr_1", "aufgeloest": True, "mitglieder": [{"name": "A"}]},
                {"id": "oparla:gr_2", "mitglieder": [{"name": "B"}]}]})
        if url == f"{GCS}/personen-index.json":
            return _Antwort(daten=[
                {"canonical_id": "p-alt", "aktuell": False, "kommunen": ["Stadt Melle"]},
                {"canonical_id": "p-1", "aktuell": True, "kommunen": ["Stadt Melle"]}])
        if url.startswith(SUCHE):
            return _Antwort(sekunden=0.2)          # Cloud Run: kein Vercel-Header
        pfad = url[len(BASIS):]
        if pfad.startswith("/vorlage/"):
            self.n_vorlage += 1
            return self.vorlage(self.n_vorlage)
        return self.seite(pfad)


class _Pings:
    def __init__(self, monkeypatch):
        self.erfolg, self.fail = [], []
        monkeypatch.setattr(kt.hc, "ping_success",
                            lambda slug, body=None: self.erfolg.append((slug, body)))
        monkeypatch.setattr(kt.hc, "ping_fail",
                            lambda slug, body: self.fail.append((slug, body)))


def _env(monkeypatch):
    monkeypatch.setenv("USER_SESSION_SECRET", "test-geheimnis")
    monkeypatch.setenv("KALTTEST_BASIS", BASIS)
    monkeypatch.setenv("SEARCH_URL", SUCHE)
    monkeypatch.setenv("KALTTEST_BUDGETS", str(BUDGET_DATEI))


def _main(http):
    import random
    return kt.main([], http=http, rng=random.Random(7))


def test_alles_gruen_pingt_erfolg_mit_jedem_budget_schluessel(monkeypatch):
    # Zugleich der Drift-Wächter: jeder Schlüssel aus perf-budgets.json muss
    # gemessen werden, und nichts wird gemessen, wofür kein Budget steht.
    _env(monkeypatch)
    pings = _Pings(monkeypatch)
    assert _main(_FakeHttp()) == 0
    assert pings.fail == []
    ((slug, body),) = pings.erfolg
    assert slug == "kalttest"
    gemessen = {z.split(" ", 1)[0] for z in body.splitlines() if " ist=" in z}
    budgets = _json.loads(BUDGET_DATEI.read_text(encoding="utf-8"))["budgets"]
    assert gemessen == set(budgets)


def test_budget_verletzt_pingt_fail_mit_zeile_und_endet_mit_exit_0(monkeypatch):
    # Der Lauf hat funktioniert, die Seite ist zu langsam: Alarm ja, aber kein
    # roter Job (der hieße „Kalttest kaputt").
    _env(monkeypatch)
    pings = _Pings(monkeypatch)
    langsam = _FakeHttp(vorlage=lambda n: _Antwort(
        sekunden=0.2 if n == 1 else 3.0,
        headers={"x-vercel-cache": "MISS", "x-vercel-id": "fra1::fra1::v"}))
    assert _main(langsam) == 0
    assert pings.erfolg == []
    ((slug, body),) = pings.fail
    assert slug == "kalttest"
    assert "vorlage_erste_erzeugung_warm ist=3.00 budget=1.00" in body.splitlines()


def test_abgewiesenes_cookie_pingt_fail_und_endet_mit_exit_1(monkeypatch):
    _env(monkeypatch)
    pings = _Pings(monkeypatch)
    zu = _FakeHttp(vorlage=lambda n: _Antwort(status=401, headers={"x-vercel-id": "fra1::v"}),
                   seite=lambda pfad: _Antwort(status=307, headers={"x-vercel-id": "fra1::s"}))
    assert _main(zu) == 1
    assert pings.erfolg == []
    ((_, body),) = pings.fail
    assert "HTTP 401" in body and "HTTP 307" in body


def test_ohne_secret_ist_nicht_messbar_ohne_eine_anfrage_an_die_seite(monkeypatch):
    _env(monkeypatch)
    monkeypatch.delenv("USER_SESSION_SECRET")
    pings = _Pings(monkeypatch)
    http = _FakeHttp()
    assert _main(http) == 1
    assert http.anfragen == []
    ((_, body),) = pings.fail
    assert "USER_SESSION_SECRET" in body


def test_cdn_treffer_zaehlen_nicht_die_erste_miss_ist_die_kalte(monkeypatch):
    # Die ersten zwei gezogenen Vorlagen hat schon jemand besucht (HIT, und
    # dabei absurd langsam). Sie dürfen weder als kalt zählen noch ein Budget
    # reißen.
    _env(monkeypatch)
    pings = _Pings(monkeypatch)

    def vorlage(n):
        if n <= 2:
            return _Antwort(sekunden=9.0, headers={"x-vercel-cache": "HIT",
                                                   "x-vercel-id": "fra1::v"})
        return _Antwort(sekunden=4.0 if n == 3 else 0.2,
                        headers={"x-vercel-cache": "MISS", "x-vercel-id": "fra1::fra1::v"})

    assert _main(_FakeHttp(vorlage=vorlage)) == 0
    ((_, body),) = pings.erfolg
    assert "vorlage_erste_erzeugung_kalt ist=4.00 budget=5.00" in body.splitlines()
    assert "vorlage_erste_erzeugung_warm ist=0.20 budget=1.00" in body.splitlines()


def test_die_erste_anfrage_an_die_seite_ist_eine_vorlage_und_das_cookie_bleibt_dort(
        monkeypatch):
    # Reihenfolge ist Messtechnik: nur die erste Anfrage trifft die kalte
    # Funktion. Und das Session-Cookie geht nie an GCS oder den Such-Dienst.
    _env(monkeypatch)
    _Pings(monkeypatch)
    http = _FakeHttp()
    _main(http)
    an_seite = [url for url, _ in http.anfragen if url.startswith(BASIS)]
    assert an_seite[0].startswith(f"{BASIS}/vorlage/")
    assert [u for u in an_seite if not u.startswith(f"{BASIS}/vorlage/")] == [
        f"{BASIS}/", f"{BASIS}/gremium/oparla/gr_2", f"{BASIS}/person/p-1",
        f"{BASIS}/api/explorer-aktuell/osnabrueck/0", f"{BASIS}/api/gebiet-daten"]
    for url, headers in http.anfragen:
        assert ("Cookie" in headers) == url.startswith(BASIS), url
    assert [u for u, _ in http.anfragen if u.startswith(SUCHE)] == [
        f"{SUCHE}/warmup", f"{SUCHE}/search?q=Windpark"]


def test_nur_test_identitaeten_bekommen_ein_cookie(monkeypatch):
    # Das Token gilt auf der Live-Domain; wie abnahme-cookie.mjs signiert der
    # Kalttest nie für die Adresse eines echten Menschen.
    _env(monkeypatch)
    monkeypatch.setenv("KALTTEST_EMAIL", "redakteurin@redaktion.example")
    pings = _Pings(monkeypatch)
    http = _FakeHttp()
    assert _main(http) == 1
    assert http.anfragen == []
    ((_, body),) = pings.fail
    assert "abnahme-" in body
