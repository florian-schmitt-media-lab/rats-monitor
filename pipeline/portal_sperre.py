"""Merker für Portale, die uns sperren — damit wir die Sperre nicht selbst verlängern.

Ein Portal (etwa ALLRIS net) kann auf jede Anfrage antworten mit „Zu viele
Zugriffe aus Ihrem Netzwerk, Zugriff temporär gesperrt" (`PortalGesperrt`). Der
Stundenlauf fragte trotzdem jede Stunde an, der Kalender dreimal am Tag, und eine
Rate-Sperre läuft so womöglich nie aus. Nach einer Sperre lassen deshalb alle Jobs
den Slug eine Weile aus; nach der Pause probt der nächste Lauf mit EINEM Abruf
(`_uebersicht` wirft schon am Gerüst). Sperrt das Portal weiter, verdoppelt sich
die Pause: 24 h, 48 h, 96 h, dann wöchentlich.

Stand in GCS `data/portal-sperre.json` = {slug: {seit, letzte_probe, fehlversuche,
grund}}. Drei Stundenlauf-Gruppen und der Kalender schreiben parallel, deshalb
über `s3util.cas_update`; jeder Mutator fasst nur seinen eigenen Slug an.

Fail-open: ein unlesbarer oder kaputter Stand heißt „nicht pausiert", nie „für
immer pausiert". Lieber eine Probe zu viel als eine Kommune, die still ausfällt.
"""
import os
from datetime import datetime, timedelta, timezone

import portal_block

KEY = "data/portal-sperre.json"
try:
    PAUSE_STUNDEN = float(os.environ.get("PORTAL_SPERRE_PAUSE_STUNDEN", "24"))
except ValueError:
    PAUSE_STUNDEN = 24.0
MAX_PAUSE_STUNDEN = 168.0


def _jetzt():
    return datetime.now(timezone.utc)


def _zeit(iso):
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def pause_stunden(eintrag: dict) -> float:
    try:
        n = max(1, int(eintrag.get("fehlversuche") or 1))
    except (TypeError, ValueError):
        n = 1
    return min(PAUSE_STUNDEN * 2 ** (n - 1), MAX_PAUSE_STUNDEN)


def pausiert(stand: dict, slug: str, jetzt=None) -> bool:
    """Liegt `slug` noch in der Pause nach seiner letzten gesperrten Probe?"""
    eintrag = stand.get(slug) if isinstance(stand, dict) else None
    if not isinstance(eintrag, dict):
        return False
    probe = _zeit(eintrag.get("letzte_probe"))
    if probe is None:
        return False
    return (jetzt or _jetzt()) < probe + timedelta(hours=pause_stunden(eintrag))


def vermerke(stand: dict, slug: str, grund: str, jetzt=None) -> dict:
    """Mutator: eine (weitere) gesperrte Probe für `slug`. `seit` bleibt stehen."""
    jetzt = (jetzt or _jetzt()).isoformat(timespec="seconds")
    stand = dict(stand) if isinstance(stand, dict) else {}
    alt = stand.get(slug) if isinstance(stand.get(slug), dict) else {}
    stand[slug] = {"seit": alt.get("seit") or jetzt,
                   "letzte_probe": jetzt,
                   "fehlversuche": int(alt.get("fehlversuche") or 0) + 1,
                   "grund": grund}
    return stand


def hebe_auf(stand: dict, slug: str):
    """Mutator: Sperre von `slug` entfernen. None = war nicht vermerkt, kein Write."""
    if not isinstance(stand, dict) or slug not in stand:
        return None
    return {k: v for k, v in stand.items() if k != slug}


def ist_sperre(ex) -> bool:
    """Die eine Stelle, die die Sperr-Ausnahme kennt (`portal_block`, auch
    ALLRIS net wirft sie)."""
    return isinstance(ex, portal_block.PortalGesperrt)


# ---------------------------------------------------------------------------
# GCS-Shells: werfen nie, ein Merker darf keinen Lauf kippen.
# ---------------------------------------------------------------------------
def laden(s3) -> dict:
    import s3util
    try:
        stand = s3util.get_json(s3, KEY, default={})
        return stand if isinstance(stand, dict) else {}
    except Exception as ex:  # noqa: BLE001
        print(f"[portal-sperre] WARN laden: {ex!r} — keine Pause", flush=True)
        return {}


def _cas(s3, mutator):
    import s3util
    try:
        return s3util.cas_update(s3, KEY, lambda alt: mutator(
                                     alt if isinstance(alt, dict) else {}), default={},
                                 cache_control="no-cache")
    except Exception as ex:  # noqa: BLE001
        print(f"[portal-sperre] WARN speichern: {ex!r}", flush=True)
        return None


def vermerken(s3, slug: str, grund: str, jetzt=None) -> None:
    jetzt = jetzt or _jetzt()
    stand = _cas(s3, lambda alt: vermerke(alt, slug, grund, jetzt))
    if stand and slug in stand:
        e = stand[slug]
        print(f"[portal-sperre] {slug} gesperrt seit {e['seit']}, Probe Nr. "
              f"{e['fehlversuche']}; Pause {pause_stunden(e):.0f} h", flush=True)


def aufheben(s3, slug: str) -> None:
    """Sperre von `slug` löschen und EINMAL mailen: nach der Sperre steht ein
    Nachlauf an (docs/alarme.md, Abschnitt Portal-Sperre), den kein Job von selbst fährt."""
    vorher = {}

    def mutator(alt):
        vorher.clear()
        vorher.update(alt.get(slug) or {})
        return hebe_auf(alt, slug)

    if _cas(s3, mutator) is None or not vorher:
        return
    betreff = f"Ratsmonitor: Portalsperre {slug} aufgehoben"
    text = (f"Das Portal von {slug} antwortet wieder (gesperrt seit {vorher.get('seit')}, "
            f"{vorher.get('fehlversuche')} gesperrte Proben).\n\n"
            f"Offen ist der Nachlauf, den kein Job von selbst fährt: Personen, "
            f"Sitzungsorte/-termine (repair_sitzungstermine.py --slug {slug}) und "
            f"Vorlagen aus dem Sperrzeitraum. Rezept: docs/alarme.md, Abschnitt Portal-Sperre.\n")
    print(f"[portal-sperre] {betreff}", flush=True)
    try:
        import html
        from notify_captcha import _send, ALERT_TO
        if not _send(ALERT_TO, betreff, f"<pre>{html.escape(text)}</pre>", text):
            print(f"[portal-sperre] WARN Mail nicht verschickt. {text}", flush=True)
    except Exception as ex:  # noqa: BLE001
        print(f"[portal-sperre] WARN Mail: {ex!r}", flush=True)
