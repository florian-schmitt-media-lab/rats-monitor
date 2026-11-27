#!/usr/bin/env python3
"""Laufzeit-Wächter: schlägt an, wenn ein Lauf sein Zeitbudget auffrisst.

Warum überhaupt: Der Deadman-Switch (`healthcheck.py`) hängt allein an "der Pass
lief ohne Exception". Wie NAH ein Lauf am harten Task-Timeout vorbeigeschrammt
ist, sieht er nicht — und genau das ist am 16.09.2026 passiert: der 10-Uhr-Lauf
kam mit VIER SEKUNDEN Reserve durch und pingte fröhlich grün, eine Stunde später
riss derselbe Lauf die Grenze. Cloud Run fuhr daraufhin wegen `max-retries 1`
einen zweiten kompletten Scrape über alle Portale, und die nachgelagerten Pässe fielen
still aus. Die Wand hat sich nicht angekündigt, weil niemand die Reserve gemessen
hat. Genau diese Lücke schließt dieses Modul.

Gewarnt wird in zwei Stufen (75 %, 90 % des Budgets), je genau einmal, solange
sich die Lage nicht weiter verschärft. Erholt sich die Laufzeit wieder unter die
unterste Stufe, beginnt die Stufenfolge von vorn — sonst schwiege der Wächter
nach einem einmaligen Ausreißer für immer.

CLI:
  ./.venv/bin/python laufzeit.py           # Stand aus GCS nachsehen
"""
import datetime as dt

# Alarmstufen als Anteil am Budget, aufsteigend. 0.75 ist früh genug, dass noch
# ein Viertel Budget zum Handeln bleibt; 0.90 ist die letzte Warnung, bevor ein
# Lauf über die Kante geht. Je Stufe geht genau EINE Mail raus.
STUFEN = (0.75, 0.90)


def stufe(*, dauer, budget):
    """Erreichte Alarmstufe (Anteil am Budget) oder None, wenn die Lage entspannt ist.

    Rein (kein Netz). Ohne Budget gibt es nichts zu wachen: das Task-Timeout
    steht NICHT in der Container-Umgebung (Cloud Run reicht nur
    CLOUD_RUN_JOB/-EXECUTION/-TASK_* durch), es muss also als Env gesetzt sein.
    Fehlt es, schweigt der Wächter, statt gegen eine geratene Zahl zu melden.
    """
    if not budget or budget <= 0:
        return None
    getroffen = [s for s in STUFEN if dauer >= s * budget]
    return max(getroffen) if getroffen else None


def entscheide(eintrag, *, stufe_wert, dauer, jetzt):
    """Reine Entscheidung (kein Netz): folgt aus dieser Laufzeit eine Mail?

    Rückgabe: (aktion, neuer_eintrag) mit aktion ∈ {"ruhig","alarm","gemeldet"}.
    Gemeldet wird nur die VERSCHÄRFUNG — je Stufe genau eine Mail.
    `gemeldete_stufe` setzt diese Funktion; die Tagesmarke `zuletzt_gemeldet`
    schreibt erst der Aufrufer nach erfolgreichem Versand (Muster
    `leerlauf`).
    """
    neu = dict(eintrag or {})
    neu["dauer"] = dauer
    neu["geprueft"] = jetzt.isoformat()
    if stufe_wert is None:
        # Erholung: der Lauf passt wieder bequem ins Budget. Die Stufenfolge
        # beginnt von vorn, sonst bliebe der Wächter nach einem einmaligen
        # Ausreißer für immer auf der zuletzt gemeldeten Stufe stehen und
        # schwiege beim nächsten Anlauf bis 90 %.
        neu.pop("gemeldete_stufe", None)
        neu.pop("zuletzt_gemeldet", None)
        return "ruhig", neu
    bisher = neu.get("gemeldete_stufe")
    if bisher is not None and stufe_wert <= bisher:
        return "gemeldet", neu
    neu["gemeldete_stufe"] = stufe_wert
    return "alarm", neu


# ---------------------------------------------------------------------------
# Betrieb: Stand in GCS, Meldung per Mail
# ---------------------------------------------------------------------------
from notify_captcha import _send, ALERT_TO      # noqa: E402  (Transport, wie leerlauf.py)

STAND_KEY = "data/laufzeit.json"


def stand_key(lauf=None):
    """Je Lauf ein eigener Stand. Der Stundenlauf läuft seit 2026-09-23 in drei
    Gruppen nebeneinander; teilten sie sich einen Stand, setzte eine ruhige
    Gruppe die gemeldete Stufe einer knappen zurück, und die mailte jede Stunde."""
    return f"data/laufzeit-{lauf}.json" if lauf else STAND_KEY
# Das Task-Timeout des Jobs. Cloud Run reicht es NICHT in den Container durch
# (nur CLOUD_RUN_JOB/-EXECUTION/-TASK_*), es muss also von Hand gesetzt werden
# und mit `--task-timeout` Schritt halten. Eine Bremse gehört dauerhaft an den
# Job: ohne diese Var wacht hier niemand.
BUDGET_ENV = "LAUFZEIT_BUDGET_SEC"


def _jetzt():
    """Jetzt als aware datetime (Europe/Berlin). Monkeypatchbar in Tests."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Berlin"))
    except Exception:                                   # pragma: no cover
        return dt.datetime.now().astimezone()


def _budget():
    """Budget in Sekunden aus der Umgebung, oder None (nie werfend)."""
    import os
    try:
        return float(os.environ.get(BUDGET_ENV) or 0) or None
    except (TypeError, ValueError):
        return None


def _lade_stand(s3=None, key=STAND_KEY):
    import s3util
    s3 = s3 or s3util.get_client()
    return s3util.get_json(s3, key, default={}) or {}


def _speichere_stand(stand, s3=None, key=STAND_KEY):
    import json
    import s3util
    s3 = s3 or s3util.get_client()
    s3util.put_bytes(s3, key,
                     json.dumps(stand, ensure_ascii=False, indent=1).encode("utf-8"),
                     "application/json", cache_control="no-cache")


def _mm_ss(sekunden):
    return f"{int(sekunden) // 60} min {int(sekunden) % 60} s"


def _text(stufe_wert, dauer, budget, lauf=None):
    """Die Mail sagt die Zahl, um die es geht, und was ohne Handeln passiert."""
    reserve = budget - dauer
    return "\n".join([
        f"Der Lauf {lauf or 'incremental'} hat {100 * dauer / budget:.0f} % "
        "seines Zeitbudgets verbraucht.", "",
        f"  Gemessen    {int(dauer)} s ({_mm_ss(dauer)})",
        f"  Budget      {int(budget)} s ({_mm_ss(budget)}, --task-timeout)",
        f"  Reserve     {int(reserve)} s ({_mm_ss(reserve)})", "",
        "Reißt ein Lauf das Budget, passiert zweierlei, und beides leise:",
        "die Kommunen hinten in der Schleife fallen aus, und Cloud Run",
        "startet bei `max-retries 1` einen ZWEITEN kompletten Lauf — doppelter",
        "Traffic auf allen Quellen.", "",
        "Stellschrauben: eine weitere Gruppe abspalten (scrape_incremental.GRUPPEN),",
        "`--task-timeout` am Job anheben, oder die Ursache des Zuwachses suchen",
        "(meist eine neue Kommune — innerhalb einer Gruppe läuft die Schleife seriell).", "",
        "Zahlen je Phase stehen im Lauf-Log; der Befund von 2026-09-16 in",
        "docs/infra.md im Abschnitt zum Laufzeit-Budget des stündlichen Jobs.",
    ])


def _betreff(stufe_wert, dauer, budget, lauf=None):
    return (f"Ratsmonitor: {lauf or 'Stundenlauf'} bei {100 * dauer / budget:.0f} % "
            f"seines Zeitbudgets (Reserve {_mm_ss(budget - dauer)})")


def melden(*, dauer, budget=None, lauf=None, s3=None, to=None, jetzt=None):
    """Prüft die Laufzeit und mailt, wenn eine neue Stufe erreicht ist.

    Nie werfend — ein Wächter darf den Lauf nie kippen. Rückgabe: die gemeldete
    Stufe (Anteil am Budget) oder None, wenn nichts zu melden war.
    """
    try:
        budget = budget if budget is not None else _budget()
        if not budget:
            return None                     # kein Budget gesetzt -> nichts zu wachen
        jetzt = jetzt or _jetzt()
        key = stand_key(lauf)
        stand = _lade_stand(s3, key=key)
        stufe_wert = stufe(dauer=dauer, budget=budget)

        vorher = stand.get("gemeldete_stufe")
        aktion, eintrag = entscheide(stand, stufe_wert=stufe_wert, dauer=dauer, jetzt=jetzt)
        print(f"[laufzeit] {lauf or ''}{' ' if lauf else ''}{int(dauer)} s von {int(budget)} s "
              f"({100 * dauer / budget:.0f} %) -> {aktion}", flush=True)
        if aktion == "alarm":
            text = _text(stufe_wert, dauer, budget, lauf)
            if _send(to or ALERT_TO, _betreff(stufe_wert, dauer, budget, lauf),
                     "<pre>" + text + "</pre>", text):
                eintrag["zuletzt_gemeldet"] = jetzt.date().isoformat()
            else:
                # Stufe NICHT festschreiben: ein gescheiterter Versand soll es im
                # nächsten Lauf erneut versuchen (Muster leerlauf.melden_gesammelte).
                if vorher is None:
                    eintrag.pop("gemeldete_stufe", None)
                else:
                    eintrag["gemeldete_stufe"] = vorher
                aktion = "versand_fehlgeschlagen"
        _speichere_stand(eintrag, s3, key=key)
        return stufe_wert if aktion == "alarm" else None
    except Exception as ex:                             # noqa: BLE001
        print(f"[laufzeit] WARN melden(): {ex!r}", flush=True)
        return None


# Die Läufe, die heute einen eigenen Stand schreiben (seit 2026-09-23 je Lauf).
LAEUFE = ("incremental-a", "incremental-b", "incremental-c", "incremental-d", "incremental-alle", "nachlauf")


if __name__ == "__main__":                              # pragma: no cover
    import json
    print(json.dumps({n: _lade_stand(key=stand_key(n)) for n in LAEUFE},
                     ensure_ascii=False, indent=1))
