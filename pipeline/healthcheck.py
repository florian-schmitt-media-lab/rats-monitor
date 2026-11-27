"""Deadman-Switch-Pings (healthchecks.io) je Kommune.

Sinn: Wenn eine Kommune ueber mehrere Stunden NICHT mehr erfolgreich gescraped
wird (Adapter kaputt, RIS-Seite tot/umgebaut, Pruefseite vorgeschaltet, oder
der Cloud-Run-Job laeuft gar nicht mehr), soll healthchecks.io Alarm per E-Mail
schlagen. Realisiert ueber einen Check PRO Kommune mit Cron-Schedule
``0 8-18 * * *`` (Europe/Berlin, deckungsgleich mit dem Cloud Scheduler) und
6 Stunden Grace-Time.

Prinzip "6 Stunden hintereinander":
- Der stuendliche Lauf sendet fuer jede Kommune, die OHNE Fehler durchlief, EINEN
  Erfolgs-Ping (``ping_success(slug)``).
- Es wird BEWUSST KEIN ``/fail``-Ping gesendet. Ein Fail-Ping wuerde den Check
  sofort auf "down" setzen und sofort alarmieren -- das wuerde die gewuenschte
  6-Stunden-Toleranz aushebeln. Stattdessen bleibt bei einem Fehlschlag der
  Erfolgs-Ping einfach aus.
- Bleibt der Erfolgs-Ping 6 Laeufe (= 6 Stunden) in Folge aus, laeuft die
  Grace-Time ab und healthchecks.io schickt die Mail. Genau ein Erfolg innerhalb
  von 6 Stunden reicht also, um Ruhe zu geben.
- Die naechtliche Pause (18->08 Uhr) loest keinen Fehlalarm aus: im Cron-Modus
  ist der naechste erwartete Ping erst 08:00 Uhr.
- BEKANNT/akzeptiert (seit Fenster-Verkleinerung 6-23 -> 8-18 am 2026-07-09):
  Faellt ausgerechnet der LETZTE Lauf des Tages (18:00) als einziger aus (17:00
  war noch ok), geht der Check erst um 00:00 auf DOWN (18:00-Tick + 6h Grace) und
  bleibt bis zum ersten Lauf 08:00 rot -> die Mail kommt um Mitternacht und der
  Alarm steht ~8h. Das ist KEIN Fehlalarm (der 18:00-Lauf ist echt gescheitert),
  nur schlechter getimt als frueher (damals 23:00-Fehler -> 05:00-Alarm, um 06:00
  geheilt). Bewusst so belassen: Grace bei 6h zu halten bewahrt die "6 Laeufe in
  Folge"-Semantik fuer alle TAGSUEBER-Fehler (die operativ wichtigen); Grace
  aufweiten wuerde genau diese Tages-Erkennung verschlechtern.

Konfiguration: pro Kommune eine Env-Var ``HC_PING_<SLUG_UPPER>`` mit der
Ping-URL des jeweiligen Checks (z.B. ``HC_PING_MELLE=https://hc-ping.com/<uuid>``).
Fehlt die Var (z.B. lokaler Lauf ohne Env), wird der Ping still uebersprungen --
so treiben nur die echten Cloud-Laeufe den Deadman-Switch, und lokale Laeufe
maskieren einen kaputten Cloud-Job nicht.

Pings duerfen den Scraping-Lauf NIE zum Scheitern bringen: alle Fehler werden
geschluckt.
"""
import os
import urllib.request


def _ping_url(slug):
    return os.environ.get(f"HC_PING_{slug.upper()}", "").strip()


def ping_success(slug, body=None):  # http-konvention: Deadman-Ping an die eigene healthchecks-Instanz
    """Erfolgs-Ping fuer eine Kommune. No-op ohne passende Env-Var.

    Mit ``body`` geht der Ping als POST samt Rumpf raus (gekürzt wie bei
    ``ping_fail``); healthchecks zeigt ihn im Ereignis-Log des Checks.
    """
    url = _ping_url(slug)
    if not url:
        return
    try:
        if body is None:
            urllib.request.urlopen(url, timeout=10)
        else:
            req = urllib.request.Request(url, data=_gekuerzt(body), method="POST")
            urllib.request.urlopen(req, timeout=10)
    except Exception:
        # Ein flakiges healthchecks.io darf den Scraping-Lauf nicht killen.
        pass


MAX_BODY_BYTES = 10 * 1024


def _gekuerzt(body):
    """Der Ping-Rumpf als UTF-8, höchstens ``MAX_BODY_BYTES`` lang.

    Gekürzt wird in Bytes; ein am Schnitt zerteiltes Mehrbyte-Zeichen fällt weg,
    damit healthchecks gültiges UTF-8 bekommt.
    """
    roh = str(body).encode("utf-8")[:MAX_BODY_BYTES]
    return roh.decode("utf-8", errors="ignore").encode("utf-8")


def ping_fail(slug, body):  # http-konvention: Deadman-Ping an die eigene healthchecks-Instanz
    """Fehlschlag-Ping: setzt den Check SOFORT auf „down", mit Begründung.

    Nur für Jobs, bei denen ein Fehlschlag sofort melden soll, etwa der tägliche
    Kalttest (kalttest.py). Die Scraper bleiben beim Ausbleiben des Erfolgs-Pings
    (6-h-Semantik, s. Modul-Docstring). No-op ohne passende Env-Var, schluckt
    Netzfehler wie ``ping_success``.
    """
    url = _ping_url(slug)
    if not url:
        return
    try:
        req = urllib.request.Request(url.rstrip("/") + "/fail",
                                     data=_gekuerzt(body), method="POST")
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass
