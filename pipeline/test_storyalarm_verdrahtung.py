"""Verdrahtung des Storyalarm-Nachtlaufs im `-fulltext-rebuild`-Job.

Muster test_laufzeit/test_nachlauf: per `inspect.getsource` festhalten, dass der
Pass nicht still aus `build_fulltext_db.main` verschwindet, dass er NACH dem
DB-Upload und VOR dem Ping-Wächter läuft, und dass sein Ping überwacht ist.
"""
import inspect
import pathlib

import build_fulltext_db as B
import pingwache


def test_main_ruft_den_storyalarm_nach_dem_volltext_und_vor_dem_waechter():
    quelle = inspect.getsource(B.main)
    run = quelle.index("manifest = run(")
    hook = quelle.index("_storyalarm_nachtlauf()")
    waechter = quelle.index("pingwache.melden(")
    assert run < hook < waechter


def test_der_hook_liest_die_gerade_gebaute_db():
    assert "LETZTE_DB" in inspect.getsource(B._storyalarm_nachtlauf)
    assert "LETZTE_DB = final_path" in inspect.getsource(B.run)


def test_storyalarm_ping_ist_im_waechter_der_nacht():
    assert "storyalarm" in pingwache.REBUILD_PINGS


def _main(monkeypatch, argv, hook):
    monkeypatch.setattr(B, "_termine_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_planzeiten_nachtragen", lambda: None)
    monkeypatch.setattr(B, "_repair_index", lambda: None)
    monkeypatch.setattr(B, "_split_erneuern", lambda: None)
    monkeypatch.setattr(B, "run", lambda **kw: None)
    monkeypatch.setattr(B.hc, "ping_success", lambda *a, **k: None)
    monkeypatch.setattr(B.pingwache, "melden", lambda **kw: None)
    monkeypatch.setattr(B, "_storyalarm_nachtlauf", hook)
    monkeypatch.setattr("sys.argv", ["x", *argv])
    B.main()


def test_nur_der_naechtliche_rebuild_ruft_den_storyalarm(monkeypatch):
    laeufe = []
    _main(monkeypatch, ["--append"], lambda: laeufe.append(1))
    assert laeufe == []
    _main(monkeypatch, ["--rebuild"], lambda: laeufe.append(1))
    assert laeufe == [1]


def test_ohne_slugs_ist_der_pass_aus_ohne_io_und_ohne_ping(monkeypatch):
    monkeypatch.delenv("STORYALARM_SLUGS", raising=False)
    pings = []
    monkeypatch.setattr(B.hc, "ping_success", lambda name: pings.append(name))

    def _kein_client(*a, **k):
        raise AssertionError("ohne STORYALARM_SLUGS kein GCS-Zugriff")
    monkeypatch.setattr(B.s3util, "get_client", _kein_client)
    B._storyalarm_nachtlauf()
    assert pings == []


def test_ein_fehler_reisst_den_volltext_nicht_mit_und_pingt_nicht(monkeypatch):
    import storyalarm
    monkeypatch.setenv("STORYALARM_SLUGS", "musterstadt")
    pings = []
    monkeypatch.setattr(B.hc, "ping_success", lambda name: pings.append(name))
    monkeypatch.setattr(B.s3util, "get_client", lambda: object())

    def _wirft(*a, **k):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(storyalarm, "run_stufe1", _wirft)
    B._storyalarm_nachtlauf()           # darf nicht werfen
    assert pings == []


def test_gepingt_wird_nur_ein_gesunder_lauf(monkeypatch):
    import storyalarm
    monkeypatch.setenv("STORYALARM_SLUGS", "musterstadt")
    pings = []
    monkeypatch.setattr(B.hc, "ping_success", lambda name: pings.append(name))
    monkeypatch.setattr(B.s3util, "get_client", lambda: object())
    monkeypatch.setattr(storyalarm, "lade_quellen", lambda s3: {})
    monkeypatch.setattr(storyalarm, "privat_bucket", lambda: object())
    monkeypatch.setattr(storyalarm, "run_stufe2", lambda *a, **k: None)

    def _gesund(s3, db, heute, stats, slugs, **kw):
        stats.update({"slugs": {"musterstadt": {"vorlagen_neu": 3, "sidecars_gescannt": 3}}, "fehler": []})
    monkeypatch.setattr(storyalarm, "run_stufe1", _gesund)
    B._storyalarm_nachtlauf()
    assert pings == ["storyalarm"]

    def _leer(s3, db, heute, stats, slugs, **kw):
        stats.update({"slugs": {"musterstadt": {"vorlagen_neu": 40, "sidecars_gescannt": 0}}, "fehler": []})
    monkeypatch.setattr(storyalarm, "run_stufe1", _leer)
    B._storyalarm_nachtlauf()
    assert pings == ["storyalarm"]


def test_setup_skript_traegt_die_env_des_passes():
    skript = (pathlib.Path(B.__file__).resolve().parent.parent / "scripts" / "setup_fulltext_rebuild_job.sh").read_text(encoding="utf-8")
    for var in ("FEEDBACK_GCS_BUCKET", "HC_PING_STORYALARM", "STORYALARM_SLUGS",
                "STORYALARM_MAX_ALTER_TAGE", "STORYALARM_MAX_LAUFZEIT_SEC",
                "STORYALARM_RECHERCHE_MAX_PRO_LAUF", "STORYALARM_BUDGET_USD_MONAT",
                "STORYALARM_RECHERCHE_MAX_INPUT_TOKENS", "OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP"):
        assert var in skript, var


def test_waechter_fragt_die_storyalarm_url_nur_bei_eingeschaltetem_pass():
    assert "storyalarm" not in B._rebuild_pings({})
    assert "storyalarm" in B._rebuild_pings({"STORYALARM_SLUGS": "musterstadt"})
    assert "fulltext_rebuild" in B._rebuild_pings({})
    assert "_rebuild_pings()" in inspect.getsource(B.main)


def test_der_hook_ruft_stufe2_nach_stufe1():
    quelle = inspect.getsource(B._storyalarm_nachtlauf)
    assert quelle.index("storyalarm.run_stufe1(") < quelle.index("storyalarm.run_stufe2(")


def test_stufe2_befunde_halten_den_ping_zurueck():
    import storyalarm
    stats = {"slugs": {}, "fehler": [], "stufe2": {"recherchiert": 3, "verworfen": 3, "funde": 0,
                                                   "fehlermeldungen": []}}
    assert not storyalarm.lauf_gesund(stats)
    assert any("verworfen" in b for b in storyalarm.befunde(stats))


def test_stufe2_aus_bleibt_gesund():
    import storyalarm
    assert storyalarm.lauf_gesund({"slugs": {}, "fehler": [], "stufe2": {"aus": True}})


def test_storyalarm_run_stufe2_reicht_an_den_recherche_pass_weiter(monkeypatch):
    import storyalarm
    import storyalarm_stufe2
    gesehen = {}

    def fake(s3, werkzeuge, heute, stats, laufzeit, **kw):
        gesehen.update(s3=s3, werkzeuge=werkzeuge, heute=heute, laufzeit=laufzeit)
        stats["stufe2"] = {"aus": False, "funde": 1}
        return stats["stufe2"]
    monkeypatch.setattr(storyalarm_stufe2, "run_stufe2", fake)
    monkeypatch.setenv("STORYALARM_RECHERCHE_MAX_PRO_LAUF", "2")
    stats = {}
    storyalarm.run_stufe2("privat", None, "2026-10-12", stats,
                          quellen={"records": [], "status": {}, "personen_index": []},
                          werkzeuge="W", laufzeit="L")
    assert gesehen == {"s3": "privat", "werkzeuge": "W", "heute": "2026-10-12", "laufzeit": "L"}
    assert stats["stufe2"]["funde"] == 1


def test_stufe2_ohne_deckel_baut_keine_werkzeuge(monkeypatch):
    import storyalarm
    monkeypatch.delenv("STORYALARM_RECHERCHE_MAX_PRO_LAUF", raising=False)
    stats = {}
    storyalarm.run_stufe2("privat", "/gibt/es/nicht.db", "2026-10-12", stats)
    assert stats["stufe2"] == {"aus": True}


def test_storyalarm_run_stufe2_gibt_alle_slugs_weiter(monkeypatch):
    import storyalarm
    import storyalarm_stufe2
    gesehen = {}
    monkeypatch.setattr(storyalarm_stufe2, "run_stufe2",
                        lambda s3, w, heute, stats, l, **kw: gesehen.update(kw) or {})
    monkeypatch.setenv("STORYALARM_RECHERCHE_MAX_PRO_LAUF", "2")
    storyalarm.run_stufe2("privat", None, "2026-10-12", {}, werkzeuge="W", laufzeit="L",
                          slugs=["musterstadt", "melle"])
    assert gesehen["slugs"] == ["musterstadt", "melle"]
