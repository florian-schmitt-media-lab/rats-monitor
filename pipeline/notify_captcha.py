#!/usr/bin/env python3
"""E-Mail-Alarm, wenn ein RIS eine Anti-Bot-Prüfseite vorschaltet (Resend).

Ratsmonitor löst keine Gates; gate.py erkennt sie nur (ALTCHA, reCAPTCHA,
hCaptcha, Cloudflare, Browser-Verifizierung, unbekannt), bricht den Abruf ab
und ruft diesen Alarm. Folge: die neuesten Vorlagen dieser Kommune konnten
nicht abgerufen werden -> dann sollst du es zeitnah mitbekommen.

GRACE-PERIOD (seit 2026-07-22): Der Alarm feuert NICHT beim ersten Fehlschlag,
sondern erst, wenn eine Kommune ~24 h DURCHGEHEND blockiert ist (`_grace_decision`,
Zustand pro slug in GCS). Ein transienter Einzel-Blip (eine Prüfseite, die
im nächsten stündlichen Lauf wieder weg ist) erzeugt keine Mail. `record_ok(slug)` räumt den Streak beim nächsten sauberen Scrape weg.
Geänderte Fail-open-Semantik: ist der GCS-State nicht ladbar ({}), gilt der Fehler
als Streak-Start -> KEINE Sofort-Mail mehr (bewusst gegen Blip-Spam bei GCS-
Glitches; harte Dauerausfälle fängt der per-slug-Deadman nach ~6 h). Der Alarm ist
damit ein Detail-Signal NACH dem Deadman, nicht mehr davor.

Env (lokal aus .env.local, im Cloud Run Job aus den Env-Vars):
- RESEND_API_KEY        Pflicht. Ohne Key wird der Versand still übersprungen.
- RATSMONITOR_ALERT_TO    Empfänger (Default absender@example.org)
- RATSMONITOR_ALERT_FROM  Absender  (Default Ratsmonitor <ratsmonitor@example.org>)
- CAPTCHA_GRACE_HOURS   Grace-Period in Stunden (Default 24)

CLI:
  ./.venv/bin/python notify_captcha.py --test   # Test-Alarm an RATSMONITOR_ALERT_TO
"""
import os
import sys
import json
import threading
import html as _html
from datetime import datetime, timedelta

import requests

import s3util

_ENV = {**s3util.load_env(), **{k: v for k, v in os.environ.items()}}

RESEND_ENDPOINT = "https://api.resend.com/emails"
RESEND_API_KEY = _ENV.get("RESEND_API_KEY")
ALERT_TO = _ENV.get("RATSMONITOR_ALERT_TO", "absender@example.org")
ALERT_FROM = _ENV.get("RATSMONITOR_ALERT_FROM",
                      "Ratsmonitor <ratsmonitor@example.org>")

# Lesbare Namen je Captcha-Typ für Betreff/Body.
_KIND_LABEL = {
    "altcha": "ALTCHA (Proof-of-Work)",
    "recaptcha": "Google reCAPTCHA",
    "hcaptcha": "hCaptcha",
    "cloudflare": "Cloudflare-Challenge",
    "waf": "WAF (Browser-Verifizierung)",
    "unknown": "unbekanntes Captcha",
}

# Dedup je Prozess-Lauf: pro slug nur EIN Alarm-/State-Touch (kein Spam bei vielen
# Requests, und der Guard für record_ok — "Alarm im selben Lauf schlägt Reset").
# `_alerted_lock` macht den Check-then-Add atomar: alert_captcha wird aus den
# PDF-Download-Worker-Threads gerufen (jede Thread-Session hat den Gate-Hook), und
# bei einer WAF-Welle könnten sonst zwei Threads desselben slug gleichzeitig
# durchrutschen -> Doppelmail / paralleler State-R-M-W.
_alerted = set()
_alerted_lock = threading.Lock()

# GCS-persistierter Grace-/Drossel-State je slug (first_failed_at/last_failed_at/
# last_alerted), auch über die stündlich frisch startenden Cloud-Run-Prozesse
# hinweg. Trägt die Grace-Period (~24 h durchgehende Blockade) und danach die
# Tages-Drossel (max. 1 Mail/Tag), damit eine mehrstündige Sperre das Postfach
# nicht mit einer Mail pro Stunde flutet. Schema/Logik: `_grace_decision`.
ALERT_STATE_KEY = "data/captcha-alerts.json"


def _today() -> str:
    """Heutiges Datum (Europe/Berlin) als YYYY-MM-DD."""
    return _now().date().isoformat()


# Grace-Period: erst nach so vielen Stunden DURCHGEHENDER Blockade mailen (statt
# beim ersten Fehlschlag). Env-konfigurierbar (Default 24 h). Real ist der Job auf
# 0 8-18 gedrosselt -> maßgeblich ist die Zeitspanne, nicht die Anzahl Fehlläufe.
GRACE_HOURS = float(_ENV.get("CAPTCHA_GRACE_HOURS", "24"))

# Ein Streak gilt als ABGERISSEN, wenn zwischen zwei Fehlern mehr als so viele
# Stunden liegen (Kommune hat sich zwischendurch erholt). Default 20 h deckt die
# nächtliche Cron-Lücke (`0 8-18` -> 18:00->08:00 = 14 h) plus ein paar ausgefallene
# Läufe ab, damit ein durchgehender Block über Nacht NICHT als abgerissen zählt.
# ACHTUNG Kopplung ans Scheduler-Fenster: wird der stündliche Cron je so geändert,
# dass eine planmäßige Lücke > diesem Gap entsteht, reißt der Streak jede Nacht ab
# und der Alarm feuert strukturell nie mehr -> dann `CAPTCHA_STREAK_GAP_HOURS`
# mitziehen (s. docs/infra.md, Scheduler). Wichtig gegen stehengebliebene
# Alt-Streaks: `record_ok` räumt zwar bei Erfolg auf, aber `ok==True` ist nicht
# exakt "nicht gate-blockiert" (Download-Phasen-Sessions werden nie geprüft) ->
# ohne Gap-Regel könnte ein alter Streak einen späteren Einzel-Blip sofort mailen.
_STREAK_GAP_HOURS = float(_ENV.get("CAPTCHA_STREAK_GAP_HOURS", "20"))


def _now() -> datetime:
    """Jetzt als aware datetime (Europe/Berlin). Monkeypatchbar in Tests."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Berlin"))
    except Exception:
        return datetime.now().astimezone()


def _parse_iso(s):
    """ISO-8601 -> AWARE datetime, oder None bei Müll (nie werfend).

    Naive Werte (ohne tz-Offset, z.B. hand-editiert oder reines Datum) werden zu None
    verworfen — sonst würde `now (aware) - naive` in `_grace_decision` als TypeError
    durchschlagen und den Alarm für den slug dauerhaft stumm schalten. None wirkt wie
    ein kaputtes first -> sauberer Streak-Neustart."""
    try:
        dt = datetime.fromisoformat(s) if s else None
    except (ValueError, TypeError):
        return None
    return None if (dt is not None and dt.tzinfo is None) else dt


def _grace_decision(entry, now, today, grace_hours=None, gap_hours=_STREAK_GAP_HOURS):
    """Reine Entscheidung, was bei einem Fehlschlag zu tun ist (kein Netz).

    Rückgabe: (action, new_entry) mit action ∈ {"start","wait","send","throttled"}.
      - "start":     kein/abgerissener Streak -> Grace beginnt jetzt, keine Mail.
      - "wait":      Streak läuft, aber Grace noch nicht abgelaufen -> keine Mail.
      - "send":      Grace abgelaufen, heute noch nicht alarmiert -> Mail.
      - "throttled": Grace abgelaufen, aber heute schon alarmiert -> keine Mail.

    `new_entry` trägt IMMER die aktualisierte `last_failed_at`; `last_alerted` setzt
    diese Funktion NICHT (das macht der Aufrufer erst nach erfolgreichem Versand).
    """
    grace_hours = GRACE_HOURS if grace_hours is None else grace_hours
    now_iso = now.isoformat()
    first = _parse_iso((entry or {}).get("first_failed_at"))
    last = _parse_iso((entry or {}).get("last_failed_at"))

    # Kein Entry / kaputtes first / abgerissener Streak -> neuer Streak, keine Mail.
    if first is None or last is None or (now - last) > timedelta(hours=gap_hours):
        return "start", {"first_failed_at": now_iso, "last_failed_at": now_iso}

    new_entry = dict(entry)
    new_entry["last_failed_at"] = now_iso
    if (now - first) < timedelta(hours=grace_hours):
        return "wait", new_entry
    if new_entry.get("last_alerted") == today:
        return "throttled", new_entry
    return "send", new_entry


def _migrate_state(raw: dict) -> dict:
    """Normalisiert den GCS-State auf das slug-basierte Grace-Schema (nie werfend).

    Alt-Format war `{"slug:kind": "YYYY-MM-DD"}` (letztes Sende-Datum, Tages-Drossel
    je (slug,kind)). Neu ist `{"slug": {first_failed_at, last_failed_at, last_alerted,
    kind}}`. Alte String-Werte werden als `last_alerted` übernommen (ohne
    `first_failed_at` -> der nächste Fehler startet den Streak frisch); mehrere
    kinds desselben slug mergen auf das jüngste `last_alerted`. Unbekannte/kaputte
    Werte werden still verworfen. Rollback-sicher: der alte Code liest das neue
    dict via `_should_send` als != String -> sendet (altes Verhalten), kein Crash.
    """
    out: dict = {}
    if not isinstance(raw, dict):   # kaputter JSON-Root (Liste/String/None) -> leer
        return out
    for key, val in raw.items():
        slug = key.split(":", 1)[0]
        if isinstance(val, dict):
            out[slug] = dict(val)
        elif isinstance(val, str):
            cur = out.get(slug)
            if isinstance(cur, dict):
                # Guten neuen dict-Eintrag NICHT plattmachen (Rollback-Kante: gleicher
                # slug hat dict UND Alt-String) — nur das Alt-Datum ergänzen.
                prev = cur.get("last_alerted")
                cur["last_alerted"] = max(val, prev) if prev else val
            else:
                out[slug] = {"last_alerted": val}
        # alles andere (Zahlen, None, Listen): still verwerfen
    return out


def _load_alert_state() -> dict:
    """Liest den Grace-State aus GCS. Bei Fehler {} (=> gilt als Streak-Start, keine
    Sofort-Mail — bewusste Fail-open-Semantik seit der Grace-Period, s. Modul-Doc)."""
    try:
        s3 = s3util.get_client()
        return s3util.get_json(s3, ALERT_STATE_KEY, default={}) or {}
    except Exception as ex:
        print(f"[notify_captcha] WARN Alert-State laden: {ex!r}", flush=True)
        return {}


def _save_alert_state(mutator) -> None:
    """Schreibt den Drossel-State per CAS (fehlertolerant, nie werfend).

    `mutator(alt)` bekommt den frischen, migrierten Stand und gibt den neuen
    zurück (`None` = nicht schreiben). Er fasst nur den EIGENEN Slug an: seit
    2026-09-23 laufen drei Gruppen des Stundenlaufs nebeneinander, und ein
    unbedingter Write des ganzen Dicts verlöre die Streaks der anderen."""
    try:
        s3 = s3util.get_client()
        s3util.cas_update(s3, ALERT_STATE_KEY,
                          lambda alt: mutator(_migrate_state(alt or {})), default={})
    except Exception as ex:
        print(f"[notify_captcha] WARN Alert-State speichern: {ex!r}", flush=True)


def _setze(slug, entry):
    """Mutator: genau diesen Slug setzen, alles andere unverändert."""
    return lambda stand: {**stand, slug: entry}


def _send(to, subject, html_body, text_body):
    if not RESEND_API_KEY:
        print("[notify_captcha] Kein RESEND_API_KEY gesetzt - Versand übersprungen.", flush=True)
        return False
    try:
        resp = requests.post(  # http-konvention: Resend-API (Alarm-Mail)
            RESEND_ENDPOINT,
            headers={"Authorization": f"Bearer {RESEND_API_KEY}",
                     "Content-Type": "application/json"},
            json={"from": ALERT_FROM, "to": to, "subject": subject,
                  "html": html_body, "text": text_body},
            timeout=20,
        )
        if resp.status_code >= 300:
            print(f"[notify_captcha] FEHLER Resend {resp.status_code}: {resp.text[:300]}", flush=True)
            return False
        print(f"[notify_captcha] Alarm-Mail an {to} verschickt (id={resp.json().get('id','?')}): {subject}", flush=True)
        return True
    except Exception as ex:
        print(f"[notify_captcha] FEHLER beim Versand: {ex!r}", flush=True)
        return False


def _blockiert_seit(entry) -> str:
    """Menschenlesbarer Zusatz 'seit <Datum/Zeit>' aus first_failed_at (oder '')."""
    dt = _parse_iso((entry or {}).get("first_failed_at"))
    if not dt:
        return ""
    return dt.strftime("%d.%m.%Y %H:%M Uhr")


def alert_captcha(slug, stadt, url, kind, to=None, force=False):
    """Meldet eine vorgeschaltete Prüfseite (Captcha/WAF), aber erst nach einer
    Grace-Period von ~24 h DURCHGEHENDER Blockade (nicht beim ersten Fehlschlag).
    Danach höchstens EINE Mail pro Tag, solange der Block hält. Nie werfend.

    Zustand pro `slug` in GCS (`_grace_decision`): ein transienter Einzel-Blip, der
    sich im nächsten stündlichen Lauf selbst heilt, erzeugt keine Mail; `record_ok`
    räumt den Streak beim nächsten sauberen Scrape der Kommune weg.

    `force=True` überspringt Grace + Drossel + State (nur für den `--test`-Versandweg).

    Rückgabe: True bei tatsächlichem Versand, False sonst (kein Key / Prozess-Dedup /
    Grace läuft noch / heute schon alarmiert / Versandfehler).
    """
    with _alerted_lock:       # In-Prozess-Dedup je slug (atomar, max 1 State-Write/Lauf)
        if slug in _alerted:
            return False
        _alerted.add(slug)

    label = _KIND_LABEL.get(kind, kind or "Captcha")
    stadt = stadt or slug

    seit = ""
    if not force:
        today = _today()
        state = _migrate_state(_load_alert_state())
        action, entry = _grace_decision(state.get(slug), _now(), today)
        entry["kind"] = kind      # rein zur menschlichen Inspektion von captcha-alerts.json
        if action != "send":
            _save_alert_state(_setze(slug, entry))
            print(f"[notify_captcha] {slug}/{kind}: {action} (Grace) -> keine Mail", flush=True)
            return False
        seit = _blockiert_seit(entry)

    subject = f"[Ratsmonitor] Prüfseite vor {stadt}, Abruf ausgesetzt ({label})"
    safe_url = _html.escape(url or "")
    safe_stadt = _html.escape(stadt)
    html_body = f"""<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f4f1ea;">
<div style="max-width:640px;margin:0 auto;padding:28px 22px;font-family:-apple-system,
            Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#2b2723;">
  <div style="font-size:13px;color:#8a8175;margin-bottom:4px;">Ratsmonitor</div>
  <h1 style="font-size:21px;margin:0 0 14px;color:#b3261e;">Portal verlangt eine Bestätigung, Abruf ausgesetzt: {safe_stadt}</h1>
  <p style="font-size:15px;line-height:1.55;margin:0 0 14px;">
    Beim stündlichen Lauf hat das Ratsinformationssystem von <strong>{safe_stadt}</strong>
    eine Prüfseite vorgeschaltet, die eine <strong>Bestätigung durch einen Menschen</strong>
    verlangt. Der Abruf dieser Kommune ist ausgesetzt, die neuesten Vorlagen fehlen,
    bis das Portal die Prüfseite wieder entfernt.</p>
  <table cellpadding="0" cellspacing="0" style="font-size:14px;line-height:1.6;">
    <tr><td style="color:#8a8175;padding-right:10px;">Typ</td><td><strong>{_html.escape(label)}</strong></td></tr>
    <tr><td style="color:#8a8175;padding-right:10px;">Kommune</td><td>{safe_stadt} ({_html.escape(slug)})</td></tr>
    {f'<tr><td style="color:#8a8175;padding-right:10px;">Blockiert seit</td><td>{_html.escape(seit)}</td></tr>' if seit else ''}
    <tr><td style="color:#8a8175;padding-right:10px;vertical-align:top;">URL</td>
        <td><a href="{safe_url}" style="color:#0f6fae;">{safe_url}</a></td></tr>
  </table>
  <p style="font-size:12px;color:#8a8175;margin-top:24px;line-height:1.5;">
    Automatischer Hinweis des stündlichen Ratsmonitor-Laufs. Ratsmonitor löst keine
    Prüfseiten; solange sie vorgeschaltet ist, ruft der Lauf diese Kommune nicht ab.</p>
</div></body></html>"""
    text_body = (
        f"Portal verlangt eine Bestätigung, Abruf ausgesetzt: {stadt}\n\n"
        f"Das RIS von {stadt} hat eine Prüfseite vorgeschaltet, die eine Bestätigung verlangt.\n"
        f"Der Abruf dieser Kommune ist ausgesetzt, die neuesten Vorlagen fehlen.\n\n"
        f"Typ:     {label}\n"
        f"Kommune: {stadt} ({slug})\n"
        + (f"Seit:    {seit}\n" if seit else "")
        + f"URL:     {url}\n\n"
        f"Automatischer Hinweis des stündlichen Ratsmonitor-Laufs."
    )
    ok = _send(to or ALERT_TO, subject, html_body, text_body)
    if force:
        return ok
    if ok:
        # Erst nach erfolgreichem Versand den heutigen Tag als "alarmiert" festhalten
        # -> ein fehlgeschlagener Versand darf im nächsten Lauf erneut versucht werden.
        entry = dict(entry, last_alerted=today)
    _save_alert_state(_setze(slug, entry))   # Streak in JEDEM Fall persistieren
    return ok


def record_ok(slug) -> None:
    """Räumt den Grace-Streak einer Kommune weg, sobald sie wieder sauber gescraped
    wurde (Aufruf an den Erfolgs-Stellen von scrape_incremental, neben ping_success).
    Nie werfend.

    Guard: hat `alert_captcha` in DIESEM Prozess für den slug gefeuert, bleibt der
    Streak stehen ("Alarm im selben Lauf schlägt Reset"). Nötig, weil `ok==True`
    nicht exakt "nicht gate-blockiert" heißt: ein Block nur in der PDF-Download-Phase
    (eigene Thread-Sessions, deren `_gate_blocked` niemand prüft) lässt den Alarm
    feuern, während der Lauf als ok gilt — ohne Guard würde derselbe Lauf seinen
    frisch gestarteten Streak sofort wieder löschen und könnte nie mailen.

    Kein GCS-Write, wenn für den slug ohnehin kein Eintrag existiert (28 gesunde
    Kommunen pro Lauf -> nur Reads, keine Writes)."""
    if slug in _alerted:
        return
    try:
        if slug not in _migrate_state(_load_alert_state()):
            return

        def ohne(stand):
            if slug not in stand:
                return None                  # schon weg: kein Write
            return {k: v for k, v in stand.items() if k != slug}

        _save_alert_state(ohne)
        print(f"[notify_captcha] {slug}: wieder erreichbar -> Grace-Streak zurückgesetzt", flush=True)
    except Exception as ex:
        print(f"[notify_captcha] WARN record_ok({slug}): {ex!r}", flush=True)


def _test():
    """Test-Alarm an das eigene Test-Postfach (verifiziert den Versandweg)."""
    to = "captcha@inbox.example.org"
    ok = alert_captcha(slug="test", stadt="Testkommune",
                       url="https://ris.example/bi/vo0040.asp",
                       kind="recaptcha", to=to, force=True)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(_test())
    print(__doc__)
