"""Verdrahtung des Zeitbudgets je Kommune in `scrape_incremental.main`.

Eine Kommune, die ihr Budget reißt, bekommt keinen Deadman-Ping und keinen
Retry (der nächste Stundenlauf ist der Retry), was sie bis dahin geholt hat,
kommt trotzdem in den Index, und die übrigen Kommunen der Gruppe laufen weiter.
Backfills (`--slug`) haben kein Budget: sie laufen absichtlich stundenlang.
"""
import scrape_incremental as SI
import zeitbudget as Z
from test_incremental_retry import _patch_main


class _Uhr:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _setup(monkeypatch, fehler=None):
    pings, merged, aufrufe = [], [], []
    _patch_main(monkeypatch, pings, merged)
    from tests import portal_cfgs as PC
    PC.einsetzen(monkeypatch, SI.AL)
    uhr = _Uhr()
    monkeypatch.setattr(Z, "_jetzt", uhr)
    monkeypatch.setattr(Z, "_frist", None)
    monkeypatch.setattr(SI, "KOMMUNE_BUDGET_SEC", 60.0)
    monkeypatch.setattr(SI, "_LAUF", {"stundenlauf": False, "t0": None})
    monkeypatch.delenv("LAUFZEIT_BUDGET_SEC", raising=False)

    def vorlagen(cfg, *a, **k):
        aufrufe.append(cfg["slug"])
        if cfg["slug"] == "allrisd":
            uhr.t += 120            # das langsame Portal
            if fehler:
                raise fehler
            return (1, [], [{"id": "allrisd:1"}])
        return (0, [], [])

    monkeypatch.setattr(SI, "html_vorlagen_incremental", vorlagen)
    return pings, merged, aufrufe


def test_langsame_kommune_reisst_ihr_budget_die_gruppe_laeuft_weiter(monkeypatch, capsys):
    pings, merged, aufrufe = _setup(monkeypatch)
    SI.main(["--gruppe", "c"])
    assert "allrisd" not in pings
    assert "lkos" in pings and "allrisc" in pings  # dieselbe Gruppe (ALLRIS classic)
    assert aufrufe.count("allrisd") == 1          # kein Retry
    assert {"id": "allrisd:1"} in merged          # Gesichertes bleibt
    assert "Zeitbudget erreicht" in capsys.readouterr().out


def test_ein_folgefehler_nach_fristablauf_zaehlt_als_budget_nicht_als_aussetzer(monkeypatch):
    """Der Adapter packt die Abweisung des Wächters oft in einen eigenen Fehler
    („si010_r-Export nicht erreichbar: ZeitbudgetErreicht(…)"). Auch das ist
    das Budget: kein Retry, der ihr ein zweites Budget schenkte."""
    pings, _, aufrufe = _setup(monkeypatch, fehler=RuntimeError("Export nicht erreichbar"))
    SI.main(["--gruppe", "c"])
    assert "allrisd" not in pings
    assert aufrufe.count("allrisd") == 1


def test_backfill_hat_kein_budget(monkeypatch):
    pings, _, _ = _setup(monkeypatch)
    SI.main(["--slug", "allrisd"])
    assert pings == ["allrisd"]


def test_restbudget_des_laufs_deckelt_die_frist(monkeypatch):
    """Die letzten Kommunen einer Gruppe bekommen nur, was vor der
    3000-s-Wand übrig ist, abzüglich Reserve für Merge und Retry."""
    monkeypatch.setattr(SI, "KOMMUNE_BUDGET_SEC", 900.0)
    monkeypatch.setattr(SI, "LAUF_RESERVE_SEC", 300.0)
    monkeypatch.setenv("LAUFZEIT_BUDGET_SEC", "3000")
    assert SI._kommune_budget(verstrichen=100, stundenlauf=True) == 900
    assert SI._kommune_budget(verstrichen=2000, stundenlauf=True) == 700
    assert SI._kommune_budget(verstrichen=2900, stundenlauf=True) == 0
    assert SI._kommune_budget(verstrichen=2900, stundenlauf=False) is None


def test_make_session_laesst_nach_fristablauf_nichts_raus(monkeypatch):
    """Abgewiesen wird VOR dem Netz: die Adresse ist unerreichbar, ein echter
    Abruf endete mit ConnectionError statt mit der Abweisung."""
    import pytest
    import scrape_vorlagen
    monkeypatch.setattr(Z, "_frist", None)
    s = scrape_vorlagen.make_session()
    with Z.kommune(0):
        with pytest.raises(Z.ZeitbudgetErreicht):
            s.get("https://127.0.0.1:9/")


def test_allris_wiederholt_eine_abweisung_des_waechters_nicht(monkeypatch):
    """`adapter_allris._get` wiederholt Netzfehler mit Pausen. Die Abweisung
    nach Fristablauf ist keiner: sie geht sofort durch, ohne Schlaf."""
    import pytest
    import adapter_allris as AL
    geschlafen, aufrufe = [], []
    monkeypatch.setattr(AL.time, "sleep", geschlafen.append)

    class _S:
        def get(self, url, **kw):
            aufrufe.append(url)
            raise Z.ZeitbudgetErreicht(url)

    with pytest.raises(Z.ZeitbudgetErreicht):
        AL._get(_S(), "https://portal/bi/si010_r.asp")
    assert len(aufrufe) == 1 and geschlafen == []


def test_budget_nach_transientem_fehler_pingt_auch_nicht_ueber_den_retry(monkeypatch):
    """Review 2026-09-25: Pass 1 scheitert transient (landet im Retry), Pass 2
    reißt das Budget. Der Retry wiederholte nur Pass 1 und pingte dann, obwohl
    Pass 2 nie fertig wurde."""
    pings, _, aufrufe = _setup(monkeypatch)
    uhr = Z._jetzt

    def vorlagen(cfg, *a, **k):
        aufrufe.append(cfg["slug"])
        if cfg["slug"] == "allrisd" and aufrufe.count("allrisd") == 1:
            raise ConnectionError("Read timed out")
        return (0, [], [])

    def protokolle(cfg, *a, **k):
        if cfg["slug"] == "allrisd":
            uhr.t += 120
        return (0, [])

    monkeypatch.setattr(SI, "html_vorlagen_incremental", vorlagen)
    monkeypatch.setattr(SI, "session_protokolle_incremental", protokolle)
    SI.main(["--gruppe", "c"])
    assert "allrisd" not in pings
    assert aufrufe.count("allrisd") == 1


def _abweisender_get(aufrufe):
    class _S:
        def get(self, url, **kw):
            aufrufe.append(url)
            raise Z.ZeitbudgetErreicht(url)
    return _S()


import pytest  # noqa: E402
from tests import portal_cfgs as PC


@pytest.mark.parametrize("modul, aufruf", [
    ("adapter_allris", lambda m, s: m._get(s, "https://p/x")),
    ("adapter_oparl", lambda m, s: m._get_json(s, "https://p/x")),
])
def test_kein_retry_helfer_wiederholt_die_abweisung(monkeypatch, modul, aufruf):
    """Alle Retry-Helfer reichen die Abweisung nach Fristablauf sofort durch,
    ohne Pause: sonst brennt jeder offene Fetch seine Wiederholungen ab."""
    import importlib
    m = importlib.import_module(modul)
    geschlafen, aufrufe = [], []
    monkeypatch.setattr(m.time, "sleep", geschlafen.append)
    with pytest.raises(Z.ZeitbudgetErreicht):
        aufruf(m, _abweisender_get(aufrufe))
    assert len(aufrufe) == 1 and geschlafen == []


def test_allrisnet_prueft_die_frist_vor_dem_takt(monkeypatch):
    """Birkenhain schläft 3 s je Abruf im Takt; nach Fristablauf darf er das
    nicht mehr, bevor die Abweisung kommt."""
    import adapter_allrisnet as AN
    uhr = _Uhr()
    monkeypatch.setattr(Z, "_jetzt", uhr)
    geschlafen = []
    monkeypatch.setattr(AN.time, "sleep", geschlafen.append)
    import threading, time
    # Gerade eben abgerufen: der Takt müsste jetzt 3 s warten.
    monkeypatch.setattr(AN, "_TAKT", {"allrisnetj": [threading.Lock(), time.monotonic()]})
    with Z.kommune(0):
        with pytest.raises(Z.ZeitbudgetErreicht):
            AN._get(_abweisender_get([]), PC.cfg("allrisnetj"), "https://p/x")
    assert geschlafen == []
