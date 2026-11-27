"""Verdrahtung der drei Kommunen mit eigenen Adaptern in den woechentlichen
Stammdaten-/Personen-Lauf (scrape_stammdaten):

- oparlb  (OParl / adapter_oparl, cfg-generalisiert, KEIN HTML/Foto)
- lkos         (ALLRIS classic / adapter_allris, Gremien aus Mitgliedschaften)
- regisafea (regisafe / adapter_regisafe, tokenisierte Foto-URL derselben Session)

Kein Netz, kein GCS — die Netz-Schichten werden gemockt, DB laeuft in-memory.
Muster aus test_adapter_session_personen.py / test_foto_cache.py /
test_scrape_stammdaten_oparl.py."""
import os
import re
import json

import store
import adapter_session
import adapter_oparl
import adapter_allris
import adapter_regisafe
import adapter_gremieninfo
import adapter_allrisnet
import scrape_stammdaten as SS
from tests import portal_cfgs as PC

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


# ---------------------------------------------------------------------------
# Test-Helfer: In-Memory-DB, die alle store.connect()-Aufrufe teilen; kein close.
# ---------------------------------------------------------------------------
class _NoCloseConn:
    """Delegiert an eine echte sqlite3.Connection, ignoriert aber close() — die
    scrape_gremien_*-Funktionen schliessen am Ende, der Test will danach lesen.
    (sqlite3.Connection.close ist read-only -> Proxy statt Monkeypatch am Objekt.)"""
    def __init__(self, real):
        object.__setattr__(self, "_real", real)

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(self._real, name)


def _mem_db(monkeypatch):
    conn = _NoCloseConn(store.connect(":memory:"))
    store.init_db(conn)
    monkeypatch.setattr(store, "connect", lambda *a, **k: conn)
    return conn


def _no_gcs(monkeypatch):
    def _raise():
        raise RuntimeError("kein GCS im Test")
    monkeypatch.setattr(SS.s3util, "get_client", _raise)


def _no_sleep(monkeypatch):
    monkeypatch.setattr(SS.time, "sleep", lambda *_a: None)


# ---------------------------------------------------------------------------
# 1. ALL_SLUGS: Vollstaendigkeit, keine Dupes, env-var-tauglich, aus Registries
# ---------------------------------------------------------------------------
def test_all_slugs_vollstaendig_und_env_var_tauglich():
    slugs = SS.ALL_SLUGS
    # keine Duplikate
    assert len(slugs) == len(set(slugs))
    # aus allen fuenf Registries gebaut (kein Literal, keine Auslassung)
    erwartet = (set(adapter_session.CITIES)
                | set(adapter_oparl.CITIES) | set(adapter_allris.CITIES)
                | set(adapter_regisafe.CITIES) | set(adapter_gremieninfo.CITIES)
                | set(adapter_allrisnet.CITIES))
    assert set(slugs) == erwartet
    # Bewusst KEINE feste Zahl mehr: sie war bei jedem Ausbau rot, ohne dass
    # etwas kaputt gewesen waere. Die Vollstaendigkeit prueft die Mengengleichheit
    # eine Zeile darueber, und die faengt auch eine vergessene Registry.
    assert len(slugs) == len(set(slugs)) == len(erwartet)
    # je eine Kommune aus jeder Familie mit eingetragenen Kommunen ist dabei
    assert {"lkos", "melle", "amtsylt"} <= set(slugs)
    # env-var-tauglich (HC_PING_<SLUG_UPPER>): nur Kleinbuchstaben
    for s in slugs:
        assert re.fullmatch(r"[a-z]+", s), s


# ---------------------------------------------------------------------------
# 2. scrape_slug dispatcht jeden Slug in genau eine Adapter-Familie (+ cfg-Slug)
# ---------------------------------------------------------------------------
def test_scrape_slug_dispatch_pro_familie(monkeypatch):
    calls = {"session": [], "allris": [], "regisafe": [], "oparl": [],
             "rubin": [], "allrisnet": []}
    monkeypatch.setattr(SS, "scrape_gremien_session",
                        lambda cfg, **k: calls["session"].append(cfg["slug"]))
    monkeypatch.setattr(SS, "scrape_gremien_allris_classic",
                        lambda cfg, **k: calls["allris"].append(cfg["slug"]))
    monkeypatch.setattr(SS, "scrape_gremien_regisafe",
                        lambda cfg, **k: calls["regisafe"].append(cfg["slug"]))
    monkeypatch.setattr(SS, "scrape_gremien_rubin",
                        lambda cfg, **k: calls["rubin"].append(cfg["slug"]))
    monkeypatch.setattr(SS, "scrape_gremien_allrisnet",
                        lambda cfg, **k: calls["allrisnet"].append(cfg["slug"]))
    monkeypatch.setattr(SS, "scrape_gremien_oparl",
                        lambda cfg=None, workers=4, enrich=True:
                        calls["oparl"].append((cfg["slug"], enrich)))

    orig_connect = store.connect     # die Gremienart-Nachbesserung nicht gegen die echte DB
    monkeypatch.setattr(store, "connect", lambda *a, **k: orig_connect(":memory:"))
    for slug in SS.ALL_SLUGS:
        SS.scrape_slug(slug)

    assert set(calls["session"]) == set(adapter_session.CITIES)
    assert calls["allris"] == list(adapter_allris.CITIES)   # lkos
    assert set(calls["regisafe"]) == set(adapter_regisafe.CITIES)
    assert set(calls["rubin"]) == set(adapter_gremieninfo.CITIES)
    assert set(calls["allrisnet"]) == set(adapter_allrisnet.CITIES)
    # jeder Slug landet in genau EINER Familie (Summe == Gesamtzahl, keine Dopplung)
    total = sum(len(v) for v in calls.values())
    assert total == len(SS.ALL_SLUGS)
    # OParl: Kiosk-Enrichment nur, wo die cfg es nennt (`kiosk`)
    PC.einsetzen(monkeypatch, adapter_oparl)
    SS.scrape_slug("oparla")
    SS.scrape_slug("oparlb")
    assert ("oparla", True) in calls["oparl"]
    assert ("oparlb", False) in calls["oparl"]


# ---------------------------------------------------------------------------
# 3. RIM-Portal: Name ohne Anrede, nachname korrekt, email/telefon aus OParl
# ---------------------------------------------------------------------------


def _native_enrich_mit_location(loc):
    person = {"email": [], "phone": [], "locationObject": loc}
    prec = {"name": "Moritz Halbach", "raw_json": json.dumps(person)}
    return SS._oparl_native_enrich(prec)


def test_oparlb_anschrift_ohne_strasse_kein_komma_prefix():
    """Sternberg baut description als 'Straße, PLZ Ort' — fehlt die Straße,
    beginnt sie mit ', ' -> Segmente saeubern, nicht woertlich uebernehmen."""
    out = _native_enrich_mit_location({"description": ", 00000 Beispielhausen"})
    assert out.get("anschrift") == "00000 Beispielhausen"


def test_oparlb_leere_description_ergibt_keine_anschrift():
    out = _native_enrich_mit_location({"description": ",  "})
    assert not out.get("anschrift")


def test_oparlb_vollstaendige_description_bleibt():
    out = _native_enrich_mit_location(
        {"description": "Am Markt 3, 00000 Beispielhausen"})
    assert out.get("anschrift") == "Am Markt 3, 00000 Beispielhausen"


# ---------------------------------------------------------------------------
# 4. Musterstadt-Regression: persist unveraendert (slug/Kiosk); Enrich-Wiring
#    oparla vs. oparlb
# ---------------------------------------------------------------------------
def test_persist_ohne_cfg_ist_ein_fehler():
    """Es gibt keine Standard-Kommune mehr: ohne cfg wüsste der Lauf nicht,
    wem die Personen gehören."""
    import pytest
    conn = store.connect(":memory:")
    store.init_db(conn)
    with pytest.raises(ValueError):
        SS.persist_oparl_stammdaten(conn, [], {}, run_ts="2026-07-10")


def test_oparl_enrich_wiring_oparla_vs_oparlb(monkeypatch):
    seen = {"kiosk": [], "native": []}
    _no_sleep(monkeypatch)
    _no_gcs(monkeypatch)
    monkeypatch.setattr(SS, "make_session", lambda: object())

    def fake_orgmap(s, cfg=None):
        return {}, set()

    def fake_persons(s, o, cfg=None, fraktionen=None):
        return [{"person": {"slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": "oparl",
                            "source_id": "1", "name": "Herr Max Muster", "nachname": "Muster",
                            "raw_json": '{"email":["m@x.de"],"phone":["01"]}',
                            "detail_url": "https://x/KP020?KPLFDNR=1"},
                 "mitgliedschaften": []}]
    monkeypatch.setattr(adapter_oparl, "org_maps", fake_orgmap)
    monkeypatch.setattr(adapter_oparl, "list_persons", fake_persons)

    def fake_kiosk(session, s3, sid, url, **k):
        seen["kiosk"].append(sid)
        return {"mobil": "0171"}, None
    monkeypatch.setattr(SS, "_oparl_enrich", fake_kiosk)
    orig_native = SS._oparl_native_enrich

    def fake_native(prec):
        seen["native"].append(prec["source_id"])
        return orig_native(prec)
    monkeypatch.setattr(SS, "_oparl_native_enrich", fake_native)

    orig_connect = store.connect

    def _fresh(*a, **k):
        c = _NoCloseConn(orig_connect(":memory:"))
        store.init_db(c)
        return c
    monkeypatch.setattr(store, "connect", _fresh)

    SS.scrape_gremien_oparl(cfg=PC.cfg("oparla"), enrich=True)
    SS.scrape_gremien_oparl(cfg=PC.cfg("oparlb"), enrich=False)

    assert seen["kiosk"] == ["1"]     # nur Musterstadt reichert per ALLRIS-Kiosk an
    assert seen["native"] == ["1"]    # nur Beispielhausen nutzt OParl-native Kontaktdaten


# ---------------------------------------------------------------------------
# 5. LKOS: Gremien + datierte Mitgliedschaften aus den Personen-Details abgeleitet
# ---------------------------------------------------------------------------
def test_lkos_leitet_gremien_und_datierte_mitgliedschaften_ab(monkeypatch):
    _no_sleep(monkeypatch)
    _no_gcs(monkeypatch)
    monkeypatch.setattr(SS, "make_session", lambda: object())
    conn = _mem_db(monkeypatch)

    cfg = adapter_allris.CITIES["lkos"]
    base = cfg["base"]
    with open(os.path.join(FIX, "allris_lkos_kp020.html"), encoding="utf-8",
              errors="replace") as f:
        det = adapter_allris.parse_person_detail(f.read(), base)

    monkeypatch.setattr(adapter_allris, "list_personen",
                        lambda s, c: [{"kplfdnr": "31", "source_id": "31",
                                       "name": "Abendroth, Monika", "herkunft": "SPD",
                                       "detail_url": base + "kp020_r.asp?KPLFDNR=31"}])
    monkeypatch.setattr(adapter_allris, "person_detail", lambda s, c, k: (det, None))

    SS.scrape_gremien_allris_classic(cfg, workers=1)

    # Person: Name auf 'Vorname Nachname' normalisiert, nachname korrekt
    p = conn.execute("SELECT name, nachname, slug FROM personen "
                     "WHERE id='lkos:31'").fetchone()
    assert p["slug"] == "lkos"
    assert p["name"] == "Monika Abendroth"
    assert p["nachname"] == "Abendroth"

    # Gremium aus Mitgliedschaft abgeleitet (art klassifiziert)
    g = conn.execute("SELECT id, art FROM gremien "
                     "WHERE name='Kreistag des Landkreises Osnabrück'").fetchone()
    assert g is not None

    # datierte Mitgliedschaft (von aus 'seit DD.MM.YYYY')
    m = conn.execute("""
        SELECT m.von FROM mitgliedschaften m JOIN gremien g ON g.id = m.gremium_id
        WHERE g.name='Kreistag des Landkreises Osnabrück' AND m.person_id='lkos:31'
    """).fetchone()
    assert m is not None and m["von"] == "2011-11-01"
