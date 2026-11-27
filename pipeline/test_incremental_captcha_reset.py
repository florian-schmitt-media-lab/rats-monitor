"""Test: ein sauber gescrapter Kommune-Lauf setzt den Captcha-Grace-Streak zurück.

Der Reset ist AUFGESCHOBEN ans Laufende: `_kommune_ok` pingt den Deadman und merkt
den slug nur vor; `_reset_captcha_streaks` ruft `record_ok` erst, NACHDEM alle Pässe
aller Kommunen liefen. Grund sind Mandanten auf einem geteilten Host: sie teilen
den Streak-Slug des zuerst registrierten (aus `_city_for_url`), aber `record_ok`
läuft mit den Registry-Slugs. Würde ein früh im Lauf gesunder Mandant sofort
`record_ok` rufen, löschte er den Streak eines
erst SPÄTER im Lauf blockierten Geschwister-Mandanten, bevor dessen Alarm den
`_alerted`-Guard setzen kann -> Grace liefe nie ab, Mail feuerte nie.
"""
import scrape_incremental as SI
import notify_captcha as nc


def test_kommune_ok_pingt_deadman_und_sammelt_ohne_sofort_reset(monkeypatch):
    calls = []
    monkeypatch.setattr(SI.hc, "ping_success", lambda slug: calls.append(("ping", slug)))
    monkeypatch.setattr(SI.notify_captcha, "record_ok", lambda slug: calls.append(("reset", slug)))
    healthy = []
    SI._kommune_ok("melle", healthy)
    assert ("ping", "melle") in calls       # Deadman weiter wie bisher
    assert healthy == ["melle"]              # slug für aufgeschobenen Reset vorgemerkt
    assert ("reset", "melle") not in calls    # aber NOCH kein Reset (aufgeschoben)


def test_reset_captcha_streaks_ruft_record_ok_fuer_alle_gesunden(monkeypatch):
    resets = []
    monkeypatch.setattr(SI.notify_captcha, "record_ok", lambda slug: resets.append(slug))
    SI._reset_captcha_streaks(["lindental", "melle", "oparlb"])
    assert resets == ["lindental", "melle", "oparlb"]


def test_geteilter_host_aufgeschobener_reset_loescht_streak_nicht(monkeypatch):
    # Regression Critical: lindental-cfg gesund (früh im Lauf) -> in healthy.
    # eichendorf später blockiert -> Alarm unter Streak-Slug "lindental" (setzt
    # _alerted). Der aufgeschobene Reset am Laufende darf "lindental" NICHT löschen.
    persisted = {"lindental": {"first_failed_at": "2026-07-21T09:00:00+02:00",
                             "last_failed_at": "2026-07-22T09:00:00+02:00"}}
    monkeypatch.setattr(nc, "_load_alert_state", lambda: dict(persisted))
    monkeypatch.setattr(nc, "_save_alert_state",
                        lambda m: (lambda neu: neu is not None and (
                            persisted.clear(), persisted.update(neu)))(m(dict(persisted))))
    nc._alerted.clear()
    nc._alerted.add("lindental")               # eichendorf-Block hat "lindental" alarmiert
    SI._reset_captcha_streaks(["lindental"])   # lindental-cfg war gesund -> in healthy
    assert "lindental" in persisted            # Streak überlebt -> Grace läuft weiter


def test_gesunder_host_ohne_alarm_wird_zurueckgesetzt(monkeypatch):
    # Gegenprobe: kein Alarm dieses Laufs -> gesunder Host wird sauber zurückgesetzt.
    persisted = {"melle": {"first_failed_at": "2026-07-22T09:00:00+02:00",
                           "last_failed_at": "2026-07-22T09:00:00+02:00"}}
    monkeypatch.setattr(nc, "_load_alert_state", lambda: dict(persisted))
    monkeypatch.setattr(nc, "_save_alert_state",
                        lambda m: (lambda neu: neu is not None and (
                            persisted.clear(), persisted.update(neu)))(m(dict(persisted))))
    nc._alerted.clear()
    SI._reset_captcha_streaks(["melle"])
    assert "melle" not in persisted          # Streak gelöscht -> Kommune wieder ok
