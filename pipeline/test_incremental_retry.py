"""Test: zweiter Anlauf am Laufende für Kommunen, die an transienten Netzfehlern
gescheitert sind.

Hintergrund (04.08.2026): eine Kommune kippte den Deadman-Check, weil ein
einzelner Read-Timeout ausgerechnet den 18-Uhr-Lauf traf, den letzten des Tages.
Tagsüber heilt der nächste stündliche Lauf so einen Aussetzer stumm, abends
nicht: die 6h-Grace läuft in die Nachtlücke und der Check geht um Mitternacht
DOWN.
Der Retry-Pass gibt jeder gescheiterten Kommune im selben Lauf einen zweiten
Versuch, bevor der Erfolgs-Ping endgültig ausbleibt.
"""
import scrape_incremental as SI


def _patch_main(monkeypatch, pings, merged):
    """main() ohne Netz/GCS: alle Pässe stumm, Ping und Index-Merge beobachtbar."""
    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI, "_open_db", lambda: None)
    monkeypatch.setattr(SI.OP, "org_name_map", lambda s, cfg=None: {})
    monkeypatch.setattr(SI, "oparl_incremental", lambda cfg, *a, **k: (0, [], []))
    monkeypatch.setattr(SI, "oparl_protokolle_incremental", lambda cfg, *a, **k: (0, []))
    monkeypatch.setattr(SI, "session_incremental", lambda cfg, *a, **k: (0, [], []))
    monkeypatch.setattr(SI, "session_protokolle_incremental", lambda cfg, *a, **k: (0, []))
    monkeypatch.setattr(SI, "html_vorlagen_incremental", lambda cfg, *a, **k: (0, [], []))
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: pings.append(slug))
    monkeypatch.setattr(SI.s3index, "merge_new", lambda s3, recs: merged.extend(recs))
    monkeypatch.setattr(SI, "RETRY_DELAY_SEC", 0)


def test_retry_heilt_transienten_fehler_und_pingt_deadman(monkeypatch):
    """Kern: Pass wirft beim ersten Anlauf, klappt beim zweiten -> Deadman-Ping."""
    pings, versuche = [], []
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: pings.append(slug))

    def vorlagen():
        versuche.append("v")
        if len(versuche) == 1:
            raise ConnectionError("Read timed out")
        return (0, [], [])

    failed = []
    ok, _, _, _ = SI._run_passes([("Melle", vorlagen)], failed_out=failed)
    assert ok is False and pings == []          # Erst-Lauf: kein Ping

    healthy = []
    SI._retry_failed([("melle", failed)], healthy, delay=0)

    assert versuche == ["v", "v"]               # genau ein zweiter Versuch
    assert pings == ["melle"]                   # Deadman jetzt grün
    assert healthy == ["melle"]                 # und für den Captcha-Reset vorgemerkt


def test_main_gescheiterte_kommune_bekommt_zweiten_anlauf(monkeypatch):
    """Verdrahtung: main() sammelt die gescheiterten Pässe und retryt sie am Laufende.

    Der Ertrag des Retrys muss noch in den explorer.json-Merge fließen — der Retry
    läuft deshalb VOR s3index.merge_new.
    """
    pings, merged, versuche = [], [], []

    def flaky(cfg, *a, **k):
        versuche.append(cfg["slug"])
        if len(versuche) == 1:
            raise ConnectionError("Read timed out")
        return (1, [], [{"id": "lkos-1"}])

    _patch_main(monkeypatch, pings, merged)
    monkeypatch.setattr(SI, "html_vorlagen_incremental", flaky)

    SI.main(["--slug", "lkos"])

    assert versuche == ["lkos", "lkos"]        # genau ein zweiter Anlauf
    assert pings.count("lkos") == 1            # Deadman grün statt Fehlalarm um Mitternacht
    assert merged == [{"id": "lkos-1"}]        # im Retry gefundene Vorlage landet im Index


def test_main_gescheiterter_orgmap_abruf_wird_ebenfalls_retryt(monkeypatch):
    """OParl: scheitert schon der org-map-Abruf, übersprang main() die Kommune ganz
    (continue) — auch das ist ein Netzfehler mit derselben Fehlalarm-Folge. Der
    Retry holt die org-map neu und fährt dann beide Pässe."""
    pings, merged, om_calls, passes = [], [], [], []

    def flaky_orgmap(session, cfg=None):
        om_calls.append(cfg["slug"])
        if len(om_calls) == 1:
            raise ConnectionError("Read timed out")
        return {}

    _patch_main(monkeypatch, pings, merged)
    from tests import portal_cfgs as PC
    PC.einsetzen(monkeypatch, SI.OP)
    monkeypatch.setattr(SI.OP, "org_name_map", flaky_orgmap)
    monkeypatch.setattr(SI, "oparl_incremental",
                        lambda cfg, *a, **k: (passes.append("v"), (0, [], []))[1])
    monkeypatch.setattr(SI, "oparl_protokolle_incremental",
                        lambda cfg, *a, **k: (passes.append("p"), (0, []))[1])

    SI.main(["--slug", "oparla"])

    assert om_calls == ["oparla", "oparla"]   # org-map im Retry neu geholt
    assert passes == ["v", "p"]                       # beide Pässe liefen dann doch
    assert pings.count("oparla") == 1             # kein Fehlalarm


def test_retry_wiederholt_nur_den_gescheiterten_pass(monkeypatch):
    """Kein doppelter Traffic: der gesunde Geschwister-Pass derselben Kommune
    (Vorlagen ok, Protokolle kaputt) wird NICHT noch einmal gefahren."""
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: None)
    laeufe = []

    def vorlagen(): laeufe.append("v"); return (0, [], [])
    def protokolle():
        laeufe.append("p")
        if laeufe.count("p") == 1:
            raise ConnectionError("Read timed out")
        return (0, [])

    failed = []
    SI._run_passes([("Stadt", vorlagen), ("Stadt", protokolle)], failed_out=failed)
    SI._retry_failed([("stadt", failed)], [], delay=0)

    assert laeufe == ["v", "p", "p"]           # Vorlagen-Pass lief genau einmal


def test_dauerhafter_ausfall_pingt_nicht_und_meldet_den_fehler_nur_einmal(monkeypatch):
    """Retry scheitert erneut: kein Deadman-Ping (der Alarm SOLL kommen), und der
    Erst-Fehler steht nur einmal im Lauf-Protokoll."""
    pings = []
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: pings.append(slug))

    def kaputt(): raise RuntimeError("Zugriff durch Gate/WAF blockiert")

    failed = []
    _ok, _up, errs, _recs = SI._run_passes([("Stadt", kaputt)], failed_out=failed)
    healthy = []
    up, recs = SI._retry_failed([("stadt", failed)], healthy, delay=0)

    assert pings == [] and healthy == []       # Deadman bleibt stumm -> Alarm greift
    assert len(errs) == 1                      # Fehler nicht doppelt gezählt
    assert (up, recs) == (0, [])


def test_flaechendeckender_ausfall_wird_nicht_retryt(monkeypatch):
    """Fällt mehr als RETRY_MAX_CITIES Kommunen aus, ist das kein Aussetzer, sondern
    ein echter Ausfall (Sperre, Netz weg). Dann kein Retry-Sturm — der Deadman
    soll alarmieren."""
    versuche = []
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: None)
    monkeypatch.setattr(SI, "RETRY_MAX_CITIES", 2)

    def kaputt(): versuche.append(1); raise ConnectionError("boom")

    queue = [(f"stadt{i}", [("Stadt", kaputt)]) for i in range(3)]
    up, recs = SI._retry_failed(queue, [], delay=0)

    assert versuche == []                      # kein einziger zweiter Versuch
    assert (up, recs) == (0, [])


def test_retry_faellt_aus_wenn_der_lauf_schon_lange_dauert(monkeypatch):
    """Der Job hat 900s Task-Timeout. Läuft der Scrape-Teil ohnehin schon lange,
    darf der Retry ihn nicht ins harte Timeout schieben — sonst fielen auch die
    Pings von Volltext-Index und Summaries aus (deren Pässe kommen danach)."""
    versuche = []
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: None)
    monkeypatch.setattr(SI, "RETRY_MAX_RUNTIME_SEC", 600)

    def kaputt(): versuche.append(1); raise ConnectionError("boom")

    up, recs = SI._retry_failed([("stadt", [("Stadt", kaputt)])], [],
                                delay=0, elapsed=700)

    assert versuche == []
    assert (up, recs) == (0, [])
