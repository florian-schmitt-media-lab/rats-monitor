"""Tests: die Kommunen mit eigenem Adapter im stündlichen Lauf.

- OParl (OP): über die generisch gemachten oparl_*-Funktionen.
- ALLRIS (AL) + regisafe (RG): über den generischen html_vorlagen_incremental +
  den bereits generischen Protokoll-Pass.

Kein Netz, kein GCS — Session/Adapter/GCS werden per monkeypatch injiziert
(Muster wie test_incremental_pass_isolation.py). Die OParl- und
regisafe-Portale sind Fantasie-Testportale; ihre cfgs kommen aus
tests/portal_cfgs.py.
"""
from datetime import date

import pytest

from scrape_vorlagen import sanitize
import scrape_incremental as SI
import adapter_oparl as OP
import adapter_session as A
import adapter_allris as AL
import adapter_regisafe as RG
import adapter_gremieninfo as GI
import adapter_allrisnet as AN
from tests import portal_cfgs as PC

_LEGACY = {"melle", "bersenbrueck", "georgsmarienhuette"}


def _all_regs():
    return [OP.CITIES, A.CITIES, AL.CITIES, RG.CITIES,
            GI.CITIES, AN.CITIES]


# ---------------------------------------------------------------------------
# 1) _alert_recency_date: freigabedatum gewinnt. Der Sitzungsdatum-Fallback ist
#    NUR für Adapter erlaubt, deren Sitzungsdokumente strukturell nie ein
#    freigabedatum tragen (ALLRIS/regisafe) — sonst würde er das Alarmverhalten
#    der bestehenden Kommunen ändern (Session setzt freigabedatum nur, wenn die
#    Quelle es hergibt, sonst None).
# ---------------------------------------------------------------------------
def test_alert_recency_freigabedatum_gewinnt():
    d = {"freigabedatum": "2026-07-01"}
    s = {"sitzungsdatum": "2026-05-01"}
    assert SI._alert_recency_date(d, s, True) == "2026-07-01"
    assert SI._alert_recency_date(d, s, False) == "2026-07-01"


def test_alert_recency_fallback_nur_wenn_adapter_kein_freigabedatum_kennt():
    doc, sitz = {"freigabedatum": None}, {"sitzungsdatum": "2026-05-01"}
    assert SI._alert_recency_date(doc, sitz, True) == "2026-05-01"     # ALLRIS/regisafe
    assert SI._alert_recency_date(doc, sitz, False) is None            # Session


def test_alert_recency_kein_fallback_ist_default():
    """Ohne explizite Freigabe kein Sitzungsdatum-Fallback (bestehende Kommunen)."""
    assert SI._alert_recency_date({}, {"sitzungsdatum": "2026-05-01"}) is None


def test_alert_recency_beide_fehlen_none():
    assert SI._alert_recency_date({"freigabedatum": None}, {"sitzungsdatum": None}, True) is None
    assert SI._alert_recency_date({}, {}, True) is None


def test_adapter_deklarieren_ob_sitzungsdoks_ein_freigabedatum_tragen():
    """Session liefert es (wenn die Quelle es hergibt), ALLRIS/regisafe nie."""
    assert getattr(A, "SITZUNGSDOK_HAT_FREIGABEDATUM", True) is True
    assert AL.SITZUNGSDOK_HAT_FREIGABEDATUM is False
    assert RG.SITZUNGSDOK_HAT_FREIGABEDATUM is False


def test_dok_ohne_freigabedatum_alarmiert_nicht(monkeypatch):
    """Regressionsschutz: ein frisch geladenes Dokument OHNE Freigabedatum darf
    bei einem Adapter, der es führen kann, trotz junger Sitzung keinen Alarm
    auslösen (Verhalten vor der ALLRIS/regisafe-Erweiterung)."""
    heute = SI._TODAY.isoformat()
    sitzung = {"source_id": "s1", "gremium": "Rat", "sitzungsdatum": heute,
               "oeffentlich": 1, "kommune": None, "detail_url": None,
               "dokumente": [{"doktyp": "protokoll", "quelle_doc_id": "d1",
                              "freigabedatum": None, "pdf_url": "u", "label": "Niederschrift"}]}

    class _FakeAdapter:
        QUELLE = "fake"
        # kein SITZUNGSDOK_HAT_FREIGABEDATUM -> Default True (wie adapter_session)
        @staticmethod
        def list_sitzungsdokumente(session, cfg, start):
            return [sitzung]

        @staticmethod
        def fetch_sitzungsdokument(session, s3, cfg, s, doc):
            return {**doc, "ok": True, "skipped": False, "error": None, "s3_key": "k"}

    alarme = []
    monkeypatch.setattr(SI, "make_session", lambda: object())
    monkeypatch.setattr(SI, "_fail_if_gate_blocked", lambda *a: None)
    monkeypatch.setattr(SI, "s3sitz", type("X", (), {"merge_new": staticmethod(lambda *a: None)}))
    monkeypatch.setattr(SI, "_fire_stage_alerts", lambda *a: alarme.append(a))
    monkeypatch.setattr(SI, "DRY_RUN", False)

    SI.session_protokolle_incremental({"slug": "musterstadt", "stadt": "Musterstadt"},
                                      object(), None, SI._TODAY, adapter=_FakeAdapter)
    assert alarme == [], "Dokument ohne freigabedatum darf nicht alarmieren"


# ---------------------------------------------------------------------------
# gemeinsame OParl-Fakes
# ---------------------------------------------------------------------------
def _patch_oparl_common(monkeypatch, termine=None, ergebnisse=None):
    """Der Pass holt die Roh-Meetings EINMAL und leitet beide Karten daraus ab —
    gefaket wird deshalb der Abruf, nicht die Karte."""
    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI.OP, "rohe_meetings_since", lambda s, since, cfg=None: [])
    monkeypatch.setattr(SI.OP, "termin_map", lambda rohe: dict(termine or {}))
    monkeypatch.setattr(SI.OP, "ergebnis_map",
                        lambda rohe, cfg=None: dict(ergebnisse or {}))


def _fake_harvest_ok(sess, cli, r, cfg=None):
    return {"ok": True, "skipped": False,
            "pdf_dateiname": "x", "pdf_url": "u", "pdf_doc_id": "d",
            "dokument_label": "l", "s3_key": f"{cfg['slug']}/vorlagen/x/00_vorlage.pdf",
            "s3_url": "gs://x", "dokumente": [], "beratungen": []}


# ---------------------------------------------------------------------------
# 2) oparl_incremental mit cfg=oparlb -> Keys/Records unter "oparlb/"
# ---------------------------------------------------------------------------
def test_oparl_incremental_oparlb_keys(monkeypatch):
    cfg = PC.cfg("oparlb")
    rec = {"slug": "oparlb", "stadt": "Beispielhausen", "quelle": "oparl",
           "source_id": "42", "vorlagennummer": "SV/2026/1", "betreff": "Testvorlage",
           "freigabedatum": "2026-07-01", "urheber": [], "dokumente": [], "beratungen": []}
    _patch_oparl_common(monkeypatch)
    monkeypatch.setattr(SI.OP, "list_papers_since",
                        lambda s, start, orgmap, cfg=None, termine=None,
                        ergebnisse=None: [dict(rec)])
    exists_keys, put_keys = [], []
    monkeypatch.setattr(SI.s3util, "object_exists",
                        lambda s3, key: exists_keys.append(key) or None)
    monkeypatch.setattr(SI.s3util, "put_bytes",
                        lambda s3, key, body, content_type=None: put_keys.append(key))
    monkeypatch.setattr(SI.OP, "harvest_paper", _fake_harvest_ok)

    up, errs, recs = SI.oparl_incremental(cfg, object(), None, date(2026, 6, 1), orgmap={})
    assert up == 1 and errs == []
    assert exists_keys and all(k.startswith("oparlb/") for k in exists_keys)
    assert any(k.startswith("oparlb/meta/") for k in put_keys)
    assert recs[0]["slug"] == "oparlb" and recs[0]["source_id"] == "42"


def test_oparl_incremental_oparlb_ohne_urheber_kein_crash(monkeypatch):
    """OP.list_papers_since liefert für Beispielhausen evtl. leere/fehlende urheber
    -> replace_vorlage_urheber(..., []) darf nicht crashen (conn-Pfad)."""
    cfg = PC.cfg("oparlb")
    rec = {"slug": "oparlb", "stadt": "Beispielhausen", "quelle": "oparl",
           "source_id": "7", "vorlagennummer": "SV/2026/7", "betreff": "X",
           "freigabedatum": "2026-07-01", "dokumente": [], "beratungen": []}  # KEIN urheber-Key
    _patch_oparl_common(monkeypatch)
    monkeypatch.setattr(SI.OP, "list_papers_since",
                        lambda s, start, orgmap, cfg=None, termine=None,
                        ergebnisse=None: [dict(rec)])
    monkeypatch.setattr(SI.s3util, "object_exists", lambda s3, key: None)
    monkeypatch.setattr(SI.s3util, "put_bytes", lambda s3, key, body, content_type=None: None)
    monkeypatch.setattr(SI.OP, "harvest_paper", _fake_harvest_ok)

    calls = []
    monkeypatch.setattr(SI.store, "upsert_meta", lambda conn, recs: None)
    monkeypatch.setattr(SI.store, "make_id", lambda slug, sid: f"{slug}:{sid}")
    monkeypatch.setattr(SI.store, "replace_vorlage_urheber",
                        lambda conn, vid, slug, rows: calls.append((vid, slug, rows)))
    monkeypatch.setattr(SI.store, "update_pdf", lambda *a, **k: None)

    class FakeConn:
        def execute(self, *a, **k): pass
        def commit(self): pass
    up, errs, recs = SI.oparl_incremental(cfg, object(), FakeConn(), date(2026, 6, 1), orgmap={})
    assert up == 1 and errs == []
    assert calls == [("oparlb:7", "oparlb", [])]   # leere Liste, kein Crash


def test_oparl_incremental_reicht_die_terminkarte_an_die_vorlagen_durch(monkeypatch):
    """Die Sitzungstermine der Beratungsfolge stehen bei OParl nicht am
    Beratungsschritt, sondern an der Sitzung. Der Vorlagen-Pass baut die Karte
    einmal je Kommune und reicht sie durch — sonst bliebe die Beratungsfolge
    dauerhaft ohne Termin."""
    gesehen = {}
    _patch_oparl_common(monkeypatch, termine={"c/1": "2026-02-26"},
                        ergebnisse={"c/1": "vertagt"})
    monkeypatch.setattr(SI.OP, "list_papers_since",
                        lambda s, start, orgmap, cfg=None, termine=None, ergebnisse=None:
                        gesehen.update(karte=termine, ergebnisse=ergebnisse) or [])

    SI.oparl_incremental(PC.cfg("oparla"), object(), None, date(2026, 6, 1), orgmap={})
    assert gesehen["karte"] == {"c/1": "2026-02-26"}
    # Dieselbe Antwort trägt auch das Ergebnis des Tagesordnungspunkts.
    assert gesehen["ergebnisse"] == {"c/1": "vertagt"}


def test_oparl_incremental_laeuft_weiter_wenn_die_terminkarte_klemmt(monkeypatch):
    """Eine klemmende Meetings-Liste darf den Vorlagen-Pass nicht kippen: die
    Vorlagen sind wichtiger als ihr Termin, und nachts wird ohnehin ergänzt."""
    def _wirft(s, since, cfg=None):
        raise RuntimeError("503")
    gesehen = {}
    _patch_oparl_common(monkeypatch)
    monkeypatch.setattr(SI.OP, "rohe_meetings_since", _wirft)
    monkeypatch.setattr(SI.OP, "list_papers_since",
                        lambda s, start, orgmap, cfg=None, termine=None, ergebnisse=None:
                        gesehen.update(karte=termine, ergebnisse=ergebnisse) or [])

    SI.oparl_incremental(PC.cfg("oparla"), object(), None, date(2026, 6, 1), orgmap={})
    # Ein Wurf lässt BEIDE Karten leer, nicht nur eine.
    assert gesehen["karte"] == {} and gesehen["ergebnisse"] == {}


# ---------------------------------------------------------------------------
# 3) Musterstadt-Regression: exakt die bisherigen Keys/source_ids
# ---------------------------------------------------------------------------
def test_oparl_incremental_oparla_regression(monkeypatch):
    cfg = PC.cfg("oparla")
    rec = {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
           "source_id": "12345", "vorlagennummer": "VO/2026/0815", "betreff": "Alt",
           "freigabedatum": "2026-07-01", "urheber": [], "dokumente": [], "beratungen": []}
    _patch_oparl_common(monkeypatch)
    monkeypatch.setattr(SI.OP, "list_papers_since",
                        lambda s, start, orgmap, cfg=None, termine=None,
                        ergebnisse=None: [dict(rec)])
    exists_keys = []
    monkeypatch.setattr(SI.s3util, "object_exists",
                        lambda s3, key: exists_keys.append(key) or None)
    monkeypatch.setattr(SI.s3util, "put_bytes", lambda s3, key, body, content_type=None: None)
    monkeypatch.setattr(SI.OP, "harvest_paper", _fake_harvest_ok)

    up, errs, recs = SI.oparl_incremental(cfg, object(), None, date(2026, 6, 1), orgmap={})
    # Dedup-Key bit-identisch zum Alt-Verhalten
    assert exists_keys[0] == SI.s3util.doc_key("oparla", sanitize("VO/2026/0815"), 0, "vorlage")
    assert recs[0]["source_id"] == "12345" and recs[0]["slug"] == "oparla"


def test_oparl_protokolle_oparlb_pending_slug(monkeypatch):
    """oparl_protokolle_incremental mit cfg=oparlb nutzt die pending-Worklist
    des slugs 'oparlb' und schreibt Sitzungsdok-Keys unter 'oparlb/'."""
    cfg = PC.cfg("oparlb")
    sitzung = {"source_id": "7", "gremium": "Rat der Gemeinde", "sitzungsdatum": "2026-07-01",
               "oeffentlich": 1, "kommune": "Beispielhausen", "detail_url": "u",
               "dokumente": [{"doktyp": "protokoll", "quelle_doc_id": "d1",
                              "pdf_url": "p", "freigabedatum": None}]}
    _patch_oparl_common(monkeypatch)
    monkeypatch.setattr(SI.OP, "list_meetings_since",
                        lambda s, start, orgmap, cfg=None: [dict(sitzung)])
    load_calls, save_calls = [], []
    monkeypatch.setattr(SI.pending_protocols, "load",
                        lambda s3, slug: load_calls.append(slug) or {})
    monkeypatch.setattr(SI.pending_protocols, "save",
                        lambda s3, slug, state: save_calls.append(slug))
    monkeypatch.setattr(SI.pending_protocols, "due", lambda state, today: [])
    monkeypatch.setattr(SI.s3sitz, "merge_new", lambda s3, recs: None)

    fetched = []
    def fake_fsd(session, s3, c, s, doc):
        key = SI.s3util.sitzungsdok_key(c["slug"], s["source_id"], doc["doktyp"], doc["quelle_doc_id"])
        fetched.append(key)
        return {**doc, "ok": True, "skipped": False, "s3_key": key, "s3_url": "gs"}
    monkeypatch.setattr(SI.A, "fetch_sitzungsdokument", fake_fsd)

    harvested, errs = SI.oparl_protokolle_incremental(cfg, object(), None, date(2026, 6, 1), orgmap={})
    assert harvested == 1 and errs == []
    assert load_calls == ["oparlb"] and save_calls == ["oparlb"]
    assert fetched and all(k.startswith("oparlb/") for k in fetched)


# ---------------------------------------------------------------------------
# 4) html_vorlagen_incremental zieht vorlagenart/dienststelle/vorlagennummer
#    aus dem fetch-Ergebnis nach (Listing trägt nur Platzhalter)
# ---------------------------------------------------------------------------
def test_html_vorlagen_zieht_echte_werte_aus_fetch_nach(monkeypatch):
    cfg = {"slug": "lkos", "stadt": "Landkreis Osnabrück"}
    listing_rec = {"slug": "lkos", "stadt": "Landkreis Osnabrück", "quelle": "allris",
                   "source_id": "99", "volfdnr": 99, "vorlagennummer": None, "betreff": "B",
                   "dienststelle": "Kreistag", "vorlagenart": "Sonstige", "_art_raw": "",
                   "freigabedatum": "2026-07-01", "detail_url": "u"}

    class FakeAdapter:
        WORKERS = 4
        QUELLE = "allris"
        @staticmethod
        def list_vorlagen(session, cfg, start):
            return {"lkos:99": dict(listing_rec)}
        @staticmethod
        def fetch(session, s3, cfg, rec):
            return {"ok": True, "skipped": False,
                    "vorlagennummer": "SV/2026/99", "vorlagenart": "Beschlussvorlage",
                    "dienststelle": "Fachbereich 3", "_art_raw": "Beschlussvorlage",
                    "pdf_dateiname": "x", "pdf_url": "u", "pdf_doc_id": "d",
                    "dokument_label": "l", "s3_key": "lkos/vorlagen/99/00_vorlage.pdf",
                    "s3_url": "gs", "dokumente": [], "beratungen": []}

    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI.s3util, "object_exists", lambda s3, key: None)
    meta_recs = []
    monkeypatch.setattr(SI, "_meta_json", lambda s3, slug, rid, rec: meta_recs.append(rec))

    up, errs, recs = SI.html_vorlagen_incremental(cfg, object(), None, date(2026, 6, 1), FakeAdapter)
    assert up == 1 and errs == []
    r = recs[0]
    assert r["vorlagennummer"] == "SV/2026/99"
    assert r["vorlagenart"] == "Beschlussvorlage"
    assert r["dienststelle"] == "Fachbereich 3"
    # der an s3index gegebene Record (== _meta_json-Record) trägt die echten Werte
    assert meta_recs[0]["vorlagenart"] == "Beschlussvorlage"
    assert meta_recs[0]["dienststelle"] == "Fachbereich 3"


# ---------------------------------------------------------------------------
# 5) main()-Registry: alle Slugs genau einmal, je ein Ping
# ---------------------------------------------------------------------------
def test_main_verdrahtet_alle_kommunen_genau_einmal(monkeypatch):
    all_slugs = [slug for reg in _all_regs() for slug in reg]

    processed, pings = [], []
    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI, "_open_db", lambda: None)
    monkeypatch.setattr(SI.OP, "org_name_map", lambda s, cfg=None: {})

    def rec_vorlagen(cfg, *a, **k):
        processed.append(cfg["slug"]); return 0, [], []
    def rec_proto(cfg, *a, **k):
        return 0, []
    monkeypatch.setattr(SI, "oparl_incremental", rec_vorlagen)
    monkeypatch.setattr(SI, "oparl_protokolle_incremental", rec_proto)
    monkeypatch.setattr(SI, "session_incremental", rec_vorlagen)
    monkeypatch.setattr(SI, "session_protokolle_incremental", lambda cfg, *a, **k: (0, []))
    monkeypatch.setattr(SI, "html_vorlagen_incremental", rec_vorlagen)

    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: pings.append(slug))

    SI.main(["--alle"])

    # jeder Registry-Slug wird als Vorlagen-Pass genau einmal abgearbeitet
    assert sorted(processed) == sorted(all_slugs)
    assert len(processed) == len(set(processed)) == len(all_slugs)
    # je Kommune genau ein Erfolgs-Ping. Die Pass-Pings (fulltext_index,
    # markup, summaries, beschluss_status, sitzungs_summaries) gehoeren seit dem
    # 16.09.2026 NICHT mehr hierher: die fuenf Paesse sind ein eigener Job
    # (`nachlauf.py`), und ihre Deadmen haengen dort. Stuenden sie noch hier,
    # pingte der Scrape-Job Checks gruen, die er gar nicht mehr bedient.
    kommune_pings = [p for p in pings if p in set(all_slugs)]
    assert sorted(kommune_pings) == sorted(all_slugs)
    assert not (set(pings) - set(all_slugs)), sorted(set(pings) - set(all_slugs))


# ---------------------------------------------------------------------------
# 6) select_cities: Registry-Filter (leer/eins/mehrere/unbekannt)
# ---------------------------------------------------------------------------
def test_select_cities_leer_liefert_alle_kommunen():
    cfgs = SI.select_cities(_all_regs(), [])
    assert len(cfgs) == len(set().union(*(set(r) for r in _all_regs())))
    assert {c["slug"] for c in cfgs} == set().union(*(set(r) for r in _all_regs()))


def test_select_cities_ein_slug():
    assert [c["slug"] for c in SI.select_cities(_all_regs(), ["lkos"])] == ["lkos"]


def test_select_cities_mehrere_slugs_in_reihenfolge():
    got = [c["slug"] for c in SI.select_cities(_all_regs(), ["lkos", "bramsche"])]
    assert got == ["lkos", "bramsche"]


def test_select_cities_unbekannt_systemexit_mit_gueltigen():
    with pytest.raises(SystemExit) as ei:
        SI.select_cities(_all_regs(), ["quatsch"])
    msg = str(ei.value)
    assert "quatsch" in msg and "lkos" in msg  # nennt den Fehler + gueltige Slugs


# ---------------------------------------------------------------------------
# 7) _only_new_slugs(): alle spaeter hinzugekommenen (alle minus Alt-Kommunen)
# ---------------------------------------------------------------------------
def test_only_new_slugs_lassen_die_alt_kommunen_aus():
    ns = SI._only_new_slugs()
    alle = set().union(*(set(r) for r in _all_regs()))
    assert set(ns) == alle - _LEGACY
    assert not (set(ns) & _LEGACY)
    assert "lkos" in ns and "amtsylt" in ns


# ---------------------------------------------------------------------------
# 8) parse_args: Flags werden korrekt geparst (kein argparse beim Import)
# ---------------------------------------------------------------------------
def test_parse_args_dry_run():
    assert SI.parse_args(["--alle", "--dry-run"]).dry_run is True
    assert SI.parse_args(["--alle"]).dry_run is False


def test_parse_args_slug_mehrfach_sammelt():
    assert SI.parse_args(["--slug", "lkos", "--slug", "bramsche"]).slugs == ["lkos", "bramsche"]


def test_parse_args_only_new_expandiert_auf_die_nicht_legacy_slugs():
    a = SI.parse_args(["--only-new"])
    assert set(a.slugs) == set(SI._only_new_slugs()) and "oparla" not in a.slugs


def test_parse_args_no_summaries():
    assert SI.parse_args(["--alle", "--no-summaries"]).no_summaries is True
    assert SI.parse_args(["--alle"]).no_summaries is False


# ---------------------------------------------------------------------------
# 9) main() mit --slug lkos: nur lkos-Pass
# ---------------------------------------------------------------------------
def _patch_main_passes(monkeypatch, processed, pings, bf_calls):
    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI, "_open_db", lambda: None)
    monkeypatch.setattr(SI.OP, "org_name_map", lambda s, cfg=None: {})

    def rec_vorlagen(cfg, *a, **k):
        processed.append(cfg["slug"]); return 0, [], []
    monkeypatch.setattr(SI, "oparl_incremental", rec_vorlagen)
    monkeypatch.setattr(SI, "oparl_protokolle_incremental", lambda cfg, *a, **k: (0, []))
    monkeypatch.setattr(SI, "session_incremental", rec_vorlagen)
    monkeypatch.setattr(SI, "session_protokolle_incremental", lambda cfg, *a, **k: (0, []))
    monkeypatch.setattr(SI, "html_vorlagen_incremental", rec_vorlagen)
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: pings.append(slug))


def test_main_slug_filter_nur_lkos(monkeypatch):
    processed, pings, bf_calls = [], [], []
    _patch_main_passes(monkeypatch, processed, pings, bf_calls)

    SI.main(["--slug", "lkos"])

    assert processed == ["lkos"]          # nur der lkos-Vorlagen-Pass lief
    assert "lkos" in pings


def test_main_ohne_filter_alle_kommunen(monkeypatch):
    """Regression: ohne Filter laufen alle Kommunen; die Bürgerforen hängen
    nicht mehr am Stundenlauf."""
    processed, pings, bf_calls = [], [], []
    _patch_main_passes(monkeypatch, processed, pings, bf_calls)

    SI.main(["--alle"])

    assert len(processed) == len([slug for reg in _all_regs() for slug in reg])
    assert not hasattr(SI, "BF")


def test_protokoll_pass_reicht_plan_zeit_an_den_index(monkeypatch):
    """Liefert ein Adapter vergangenen Sitzungen Uhrzeit, Ort und die
    Plan-Markierung (`uhrzeit_quelle`) mit, reicht der stündliche Lauf sie an
    `merge_new` durch; Sitzungen ohne Markierung bleiben wie bisher ohne beides."""
    doc = {"doktyp": "protokoll", "quelle_doc_id": "d1", "freigabedatum": None,
           "pdf_url": "u", "label": "Niederschrift"}
    basis = {"gremium": "Rat", "sitzungsdatum": "2026-08-20", "oeffentlich": 1,
             "kommune": None, "detail_url": None}
    sitzungen = [
        {**basis, "source_id": "s1", "dokumente": [dict(doc)],
         "uhrzeit": "2026-08-20T19:00:00", "ort": "Rathaus",
         "uhrzeit_quelle": "plan_viertel"},
        {**basis, "source_id": "s2", "dokumente": [dict(doc, quelle_doc_id="d2")],
         "uhrzeit": "2026-08-20T19:00:00", "ort": "Rathaus"},
    ]

    class _FakeAdapter:
        QUELLE = "fake"

        @staticmethod
        def list_sitzungsdokumente(session, cfg, start):
            return sitzungen

        @staticmethod
        def fetch_sitzungsdokument(session, s3, cfg, s, doc):
            return {**doc, "ok": True, "skipped": True, "error": None, "s3_key": "k"}

    gemerged = []
    monkeypatch.setattr(SI, "make_session", lambda: object())
    monkeypatch.setattr(SI, "_fail_if_gate_blocked", lambda *a: None)
    monkeypatch.setattr(SI, "s3sitz", type("X", (), {
        "merge_new": staticmethod(lambda s3, recs: gemerged.extend(recs))}))
    monkeypatch.setattr(SI, "_fire_stage_alerts", lambda *a: None)
    monkeypatch.setattr(SI, "DRY_RUN", False)

    SI.session_protokolle_incremental({"slug": "musterstadt", "stadt": "Musterstadt"},
                                      object(), None, SI._TODAY, adapter=_FakeAdapter)

    recs = {r["source_id"]: r for r in gemerged}
    assert recs["s1"]["uhrzeit"] == "2026-08-20T19:00:00"
    assert recs["s1"]["ort"] == "Rathaus"
    assert recs["s1"]["uhrzeit_quelle"] == "plan_viertel"
    assert not {"uhrzeit", "ort", "uhrzeit_quelle"} & set(recs["s2"])
