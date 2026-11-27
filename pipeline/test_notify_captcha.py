"""Tests für die Grace-Period des Captcha-Alarms (notify_captcha).

Der Alarm bei einer vorgeschalteten Prüfseite soll NICHT sofort beim ersten Fehlschlag
rausgehen, sondern erst, wenn eine Kommune ~24 h DURCHGEHEND blockiert ist
(Grace-Period). Ein transienter Einzel-Blip (eine Prüfseite, die im nächsten stündlichen Lauf
wieder weg ist) darf keine Mail erzeugen.
Läuft die Blockade durch, geht danach höchstens EINE Mail pro Tag raus.

Der Zustand ist pro `slug` (Kommune) in GCS persistiert — die Grace-Uhr hängt an
der Kommune, nicht am Captcha-Typ (ein `kind`-Wechsel mitten im Block darf die Uhr
nicht zurücksetzen). `record_ok(slug)` löscht den Streak, sobald die Kommune wieder
sauber gescraped wurde.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import notify_captcha as nc

_TZ = ZoneInfo("Europe/Berlin")


def _dt(y, m, d, hh=9, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=_TZ)


# ---------------------------------------------------------------------------
# _grace_decision — reine Entscheidungsfunktion (kein Netz, feste Zeiten)
# ---------------------------------------------------------------------------
def test_grace_erster_fehler_startet_streak_ohne_mail():
    now = _dt(2026, 7, 22, 9)
    action, entry = nc._grace_decision(None, now, "2026-07-22")
    assert action == "start"
    assert entry["first_failed_at"] == now.isoformat()
    assert entry["last_failed_at"] == now.isoformat()


def test_grace_innerhalb_24h_wartet_und_haelt_first():
    first = _dt(2026, 7, 22, 9)
    now = first + timedelta(hours=1)
    entry = {"first_failed_at": first.isoformat(), "last_failed_at": first.isoformat()}
    action, new = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "wait"
    assert new["first_failed_at"] == first.isoformat()      # Streak-Beginn unverändert
    assert new["last_failed_at"] == now.isoformat()          # zuletzt gesehen aktualisiert


def test_grace_nach_24h_sendet():
    first = _dt(2026, 7, 21, 9)
    now = first + timedelta(hours=25)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(hours=1)).isoformat()}
    action, _ = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "send"


def test_grace_nach_24h_aber_heute_schon_alarmiert_drosselt():
    first = _dt(2026, 7, 21, 9)
    now = first + timedelta(hours=25)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(hours=1)).isoformat(),
             "last_alerted": "2026-07-22"}
    action, _ = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "throttled"


def test_grace_dauerblock_am_naechsten_tag_erinnert_erneut():
    first = _dt(2026, 7, 20, 9)
    now = _dt(2026, 7, 22, 9)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(hours=1)).isoformat(),
             "last_alerted": "2026-07-21"}                    # gestern zuletzt
    action, _ = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "send"


def test_grace_grenzfall_exakt_24h_sendet():
    first = _dt(2026, 7, 21, 9)
    now = first + timedelta(hours=24)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(hours=1)).isoformat()}
    action, _ = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "send"


def test_grace_nachtluecke_haelt_streak():
    # Fehler 18:00, nächster Lauf erst 08:00 Folgetag (Gap 14 h) -> Streak hält.
    first = _dt(2026, 7, 21, 18)
    entry = {"first_failed_at": first.isoformat(), "last_failed_at": first.isoformat()}
    morgen_frueh = _dt(2026, 7, 22, 8)
    action, entry2 = nc._grace_decision(entry, morgen_frueh, "2026-07-22")
    assert action == "wait"                                  # 14 h < 24 h Grace, aber Streak intakt
    # 18:00 Folgetag: 24 h durchgehend -> Mail
    action, _ = nc._grace_decision(entry2, _dt(2026, 7, 22, 18), "2026-07-22")
    assert action == "send"


def test_grace_gap_bricht_alten_streak_kein_sofort_mail():
    # Alter Streak (3 Tage), aber letzter Fehler 30 h her -> abgerissen -> "start",
    # NICHT sofort "send". Kernschutz gegen Blip-Sofort-Mails durch Alt-Einträge.
    first = _dt(2026, 7, 19, 9)
    now = _dt(2026, 7, 22, 9)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(hours=30)).isoformat(),
             "last_alerted": "2026-07-20"}
    action, new = nc._grace_decision(entry, now, "2026-07-22")
    assert action == "start"
    assert new["first_failed_at"] == now.isoformat()
    assert "last_alerted" not in new                          # alter Alarm-Stempel verworfen


def test_grace_korruptes_first_startet_neu():
    entry = {"first_failed_at": "garbage", "last_failed_at": "garbage"}
    action, new = nc._grace_decision(entry, _dt(2026, 7, 22, 9), "2026-07-22")
    assert action == "start"


def test_grace_naives_iso_startet_neu_statt_zu_crashen():
    # Hand-editierter/fremder State mit naivem ISO (ohne tz-Offset) oder reinem Datum
    # darf `now - naive` NICHT als TypeError durchschlagen (alert_captcha ist "nie
    # werfend"). _parse_iso verwirft naive Werte -> wie kaputtes first -> "start".
    now = _dt(2026, 7, 22, 9)
    for bad in ("2026-07-21T09:00:00", "2026-07-21"):
        entry = {"first_failed_at": bad, "last_failed_at": bad}
        action, _ = nc._grace_decision(entry, now, "2026-07-22")
        assert action == "start", bad


def test_migrate_nicht_dict_root_ergibt_leer():
    # Ein kaputter JSON-Root (Liste/String/None) darf `_migrate_state` nicht werfen.
    for bad in ([1, 2], "kaputt", None, 42):
        assert nc._migrate_state(bad) == {}


def test_migrate_string_ueberschreibt_guten_dict_nicht():
    # Rollback-Kante: gleicher slug hat neuen dict UND alten String-Key. Der laufende
    # Streak (dict) darf nicht vom Alt-String plattgemacht werden.
    raw = {"testportal": {"first_failed_at": "2026-07-22T09:00:00+02:00",
                       "last_failed_at": "2026-07-22T10:00:00+02:00"},
           "testportal:waf": "2026-07-20"}
    got = nc._migrate_state(raw)
    assert got["testportal"]["first_failed_at"] == "2026-07-22T09:00:00+02:00"  # Streak bleibt
    assert got["testportal"]["last_alerted"] == "2026-07-20"                     # Alt-Datum ergänzt


def test_grace_hours_parameter_greift():
    first = _dt(2026, 7, 22, 9)
    now = first + timedelta(hours=3)
    entry = {"first_failed_at": first.isoformat(),
             "last_failed_at": (now - timedelta(minutes=30)).isoformat()}
    assert nc._grace_decision(entry, now, "2026-07-22", grace_hours=2)[0] == "send"
    assert nc._grace_decision(entry, now, "2026-07-22", grace_hours=24)[0] == "wait"


# ---------------------------------------------------------------------------
# _migrate_state — Alt-Format (slug:kind -> Datum-String) tolerant nach slug-Dict
# ---------------------------------------------------------------------------
def test_migrate_alt_format_string_wird_slug_dict():
    got = nc._migrate_state({"testportal:waf": "2026-07-20"})
    assert got == {"testportal": {"last_alerted": "2026-07-20"}}


def test_migrate_zwei_alt_keys_selber_slug_mergen_max_datum():
    got = nc._migrate_state({"testportal:waf": "2026-07-19", "testportal:recaptcha": "2026-07-21"})
    assert got == {"testportal": {"last_alerted": "2026-07-21"}}


def test_migrate_neues_format_passthrough_und_muell_verworfen():
    neu = {"melle": {"first_failed_at": "2026-07-22T09:00:00+02:00",
                     "last_failed_at": "2026-07-22T10:00:00+02:00"}}
    mixed = {**neu, "testportal:waf": "2026-07-20", "kaputt": 42}
    got = nc._migrate_state(mixed)
    assert got["melle"] == neu["melle"]
    assert got["testportal"] == {"last_alerted": "2026-07-20"}
    assert "kaputt" not in got                                # Müll still verworfen, kein Crash


# ---------------------------------------------------------------------------
# alert_captcha — Integration (GCS + Versand gemonkeypatcht, Zeit injiziert)
# ---------------------------------------------------------------------------
class _FakeStore:
    """Persistenter Fake-GCS-State über mehrere alert_captcha-Aufrufe hinweg."""
    def __init__(self, initial=None):
        self.data = dict(initial or {})
        self.saves = 0

    def install(self, monkeypatch, now, today, send_ok=True):
        monkeypatch.setattr(nc, "_load_alert_state", lambda: dict(self.data))
        def speichern(mutator):
            neu = mutator(nc._migrate_state(dict(self.data)))
            if neu is not None:
                self.data.clear(); self.data.update(neu); self.saves += 1
        monkeypatch.setattr(nc, "_save_alert_state", speichern)
        self.sent = []
        monkeypatch.setattr(nc, "_send",
                            lambda to, su, h, t: (self.sent.append(su), send_ok)[1])
        monkeypatch.setattr(nc, "_now", lambda: now[0])
        monkeypatch.setattr(nc, "_today", lambda: today[0])


def test_alert_erster_block_startet_grace_ohne_mail(monkeypatch):
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore()
    st.install(monkeypatch, now, today)
    nc._alerted.clear()
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "waf") is False
    assert st.sent == []                                     # KEINE Mail beim ersten Block
    assert "first_failed_at" in st.data["testportal"]           # Grace-Uhr gestartet
    assert st.saves == 1


def test_alert_24h_dauerblock_mailt_genau_einmal_pro_tag(monkeypatch):
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore()
    st.install(monkeypatch, now, today)

    def run():                                               # ein frischer Prozess-Lauf
        nc._alerted.clear()
        return nc.alert_captcha("testportal", "Testportal", "http://x", "waf")

    # Stündliche Fehlläufe (0 8-18), nachts 14 h Lücke -> Streak hält durchgehend.
    assert run() is False                                    # 09:00 Tag1: Grace-Start
    now[0] = _dt(2026, 7, 22, 15)
    assert run() is False                                    # +6 h: Grace läuft
    now[0] = _dt(2026, 7, 23, 9); today[0] = "2026-07-23"
    assert run() is True                                     # 24 h durchgehend (14h-Nachtlücke < Gap): EINE Mail
    assert run() is False                                    # gleicher Tag, gleiche Stunde: gedrosselt
    now[0] = _dt(2026, 7, 23, 17)
    assert run() is False                                    # später am Tag2, Block hält: weiter gedrosselt
    assert len(st.sent) == 1
    now[0] = _dt(2026, 7, 24, 8); today[0] = "2026-07-24"    # Nachtlücke 15 h < 20 -> Streak intakt
    assert run() is True                                     # neuer Tag, Block hält: erneut erinnert
    assert len(st.sent) == 2


def test_alert_migriert_alt_format_ohne_crash(monkeypatch):
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore(initial={"testportal:waf": "2026-07-20"})   # Alt-Format in "GCS"
    st.install(monkeypatch, now, today)
    nc._alerted.clear()
    # Alt-Eintrag hat kein first_failed_at -> wie Streak-Start, keine Sofort-Mail.
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "waf") is False
    assert st.sent == []
    assert "first_failed_at" in st.data["testportal"]


def test_alert_versandfehler_setzt_kein_last_alerted(monkeypatch):
    first = _dt(2026, 7, 21, 9)
    now = [first + timedelta(hours=25)]
    today = ["2026-07-22"]
    # Streak läuft seit 25 h, letzter Fehler frisch (1 h her) -> Grace abgelaufen.
    st = _FakeStore(initial={"testportal": {"first_failed_at": first.isoformat(),
                                         "last_failed_at": (now[0] - timedelta(hours=1)).isoformat()}})
    st.install(monkeypatch, now, today, send_ok=False)       # Resend schlägt fehl
    nc._alerted.clear()
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "waf") is False
    assert len(st.sent) == 1                                 # versucht
    assert "last_alerted" not in st.data["testportal"]          # aber nicht als "heute gesendet" markiert
    assert "first_failed_at" in st.data["testportal"]           # Streak bleibt -> nächster Lauf retryt


def test_alert_fail_open_leerer_state_keine_mail(monkeypatch):
    # GEÄNDERTE Fail-open-Semantik: kann der State nicht geladen werden ({}), gilt
    # der Fehler als Streak-Start -> KEINE Sofort-Mail mehr (bewusst, gegen Blip-Spam
    # bei GCS-Glitches; harte Dauerausfälle fängt der per-Slug-Deadman nach ~6 h).
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore()
    st.install(monkeypatch, now, today)
    nc._alerted.clear()
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "waf") is False
    assert st.sent == []


def test_alert_force_sendet_sofort_ohne_state_write(monkeypatch):
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore()
    st.install(monkeypatch, now, today)
    nc._alerted.clear()
    assert nc.alert_captcha("oparla", "Musterstadt", "http://x", "recaptcha",
                            force=True) is True
    assert len(st.sent) == 1
    assert st.saves == 0                                     # force fasst den State nicht an


def test_alert_in_prozess_dedup_auch_bei_anderem_kind(monkeypatch):
    now = [_dt(2026, 7, 22, 9)]
    today = ["2026-07-22"]
    st = _FakeStore()
    st.install(monkeypatch, now, today)
    nc._alerted.clear()
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "waf") is False
    saves_after_first = st.saves
    # zweiter Aufruf gleicher slug, ANDERER kind, im selben Prozess -> No-op
    assert nc.alert_captcha("testportal", "Testportal", "http://x", "recaptcha") is False
    assert st.saves == saves_after_first                     # kein zweiter Save


# ---------------------------------------------------------------------------
# record_ok — Reset des Streaks bei erfolgreichem Kommune-Scrape
# ---------------------------------------------------------------------------
def test_record_ok_entfernt_streak_und_speichert(monkeypatch):
    st = _FakeStore(initial={"testportal": {"first_failed_at": "2026-07-22T09:00:00+02:00",
                                         "last_failed_at": "2026-07-22T09:00:00+02:00"}})
    st.install(monkeypatch, [_dt(2026, 7, 22)], ["2026-07-22"])
    nc._alerted.clear()
    nc.record_ok("testportal")
    assert "testportal" not in st.data
    assert st.saves == 1


def test_record_ok_ohne_eintrag_schreibt_nicht(monkeypatch):
    st = _FakeStore(initial={"melle": {"first_failed_at": "x"}})
    st.install(monkeypatch, [_dt(2026, 7, 22)], ["2026-07-22"])
    nc._alerted.clear()
    nc.record_ok("testportal")                                  # kein Eintrag für testportal
    assert st.saves == 0                                     # 28 gesunde Kommunen -> keine Writes


def test_record_ok_no_op_wenn_slug_in_diesem_lauf_alarmiert(monkeypatch):
    # Alarm im selben Lauf (z.B. Block nur in der Download-Phase, ok bleibt True)
    # schlägt Reset -> Streak bleibt stehen, sonst könnte so ein Block nie mailen.
    st = _FakeStore(initial={"testportal": {"first_failed_at": "2026-07-22T09:00:00+02:00",
                                         "last_failed_at": "2026-07-22T09:00:00+02:00"}})
    st.install(monkeypatch, [_dt(2026, 7, 22)], ["2026-07-22"])
    nc._alerted.clear()
    nc._alerted.add("testportal")                               # alert_captcha lief für testportal
    nc.record_ok("testportal")
    assert "testportal" in st.data                              # Streak bleibt
    assert st.saves == 0


def test_record_ok_raeumt_alt_format_eintrag(monkeypatch):
    st = _FakeStore(initial={"testportal:waf": "2026-07-20"})
    st.install(monkeypatch, [_dt(2026, 7, 22)], ["2026-07-22"])
    nc._alerted.clear()
    nc.record_ok("testportal")
    assert st.data == {}                                     # Migration + Reset
    assert st.saves == 1


def test_record_ok_schluckt_ladefehler(monkeypatch):
    def _boom():
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(nc, "_load_alert_state", _boom)
    monkeypatch.setattr(nc, "_save_alert_state", lambda s: None)
    nc._alerted.clear()
    nc.record_ok("testportal")                                  # darf nicht werfen


# ---------------------------------------------------------------------------
# Parallele Gruppen des Stundenlaufs (seit 2026-09-23): kein Lost Update
# ---------------------------------------------------------------------------
def _bucket_mit_stoerer(monkeypatch, start, fremd_slug, fremd_eintrag):
    import json
    import s3util
    from fake_gcs import FakeBucket
    bucket = FakeBucket({nc.ALERT_STATE_KEY: json.dumps(start)})
    einmal = [True]

    def stoere():
        if einmal:
            einmal.pop()
            stand = bucket.json(nc.ALERT_STATE_KEY)
            bucket.setze(nc.ALERT_STATE_KEY, {**stand, fremd_slug: fremd_eintrag})

    bucket.vor_put = stoere
    monkeypatch.setattr(s3util, "get_client", lambda *a, **k: bucket)
    monkeypatch.setattr(s3util.time, "sleep", lambda *_: None)
    return bucket


def test_record_ok_verliert_den_streak_einer_anderen_gruppe_nicht(monkeypatch):
    """Gruppe A räumt `melle` weg, während Gruppe C für `allrisc` gerade einen
    Streak beginnt. Mit einem unbedingten Write des ganzen Dicts wäre der Streak
    weg, und die Grace liefe nie ab: der Captcha-Alarm feuerte strukturell nie."""
    nc._alerted.clear()
    streak = {"first_failed_at": "2026-09-23T09:00:00+02:00",
              "last_failed_at": "2026-09-23T09:00:00+02:00"}
    b = _bucket_mit_stoerer(monkeypatch, {"melle": dict(streak)}, "allrisc", streak)
    nc.record_ok("melle")
    stand = b.json(nc.ALERT_STATE_KEY)
    assert "melle" not in stand and stand["allrisc"] == streak


def test_record_ok_ohne_eintrag_schreibt_nicht_auch_gegen_echten_bucket(monkeypatch):
    import json
    import s3util
    from fake_gcs import FakeBucket
    b = FakeBucket({nc.ALERT_STATE_KEY: json.dumps({"testportal": {"x": 1}})})
    monkeypatch.setattr(s3util, "get_client", lambda *a, **k: b)
    nc._alerted.clear()
    nc.record_ok("melle")
    assert b.puts == []
