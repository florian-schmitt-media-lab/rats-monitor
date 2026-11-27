#!/usr/bin/env python3
"""Ping-Wächter: meldet Pässe, die pingen wollen, aber keine Ping-URL haben.

Warum überhaupt: `healthcheck.ping_success(name)` überspringt den Ping **still**,
wenn `HC_PING_<NAME>` nicht gesetzt ist. Das ist Absicht und richtig so, damit
lokale Läufe einen kaputten Cloud-Job nicht maskieren (s. `healthcheck.py`).
Es hat aber eine zweite Seite: fehlt die Var am Cloud-Job, sieht der Pass im
Code überwacht aus und ist es nicht. Genau das ist `build_beschluss_status`
passiert — die Ping-Zeile stand seit dem Einbau da, die Var fehlte, und
aufgefallen ist es erst Wochen später beim Lesen der Doku (docs/alarme.md).

Dieses Modul dreht das Schweigen nicht um, es macht es sichtbar: einmal je Lauf
wird geprüft, ob für jeden Namen, den dieser Lauf pingen wird, auch eine URL in
der Umgebung steht. Fehlt eine, geht eine Mail raus — einmal je Lücke, nicht je
Lauf, denn die Lücke ändert sich beim Deployen und nicht stündlich.

Nur im Cloud-Lauf (`CLOUD_RUN_JOB` gesetzt). Lokal ist die fehlende Var der
Normalfall und keine Meldung wert.

Wie `leerlauf` und `laufzeit` wacht er nur: er wirft nie,
rührt den Deadman nicht an und schluckt auch einen geplatzten GCS-Zugriff.

CLI:
  ./.venv/bin/python pingwache.py           # Stand aus GCS nachsehen
"""
import datetime as dt

# Die Pings, die der stündliche Lauf selbst absetzt (neben einem je Kommune).
# `test_pingwache` hält diese Liste gegen die `ping_success`-Literale in
# `scrape_incremental.py` — ein neuer Pass ohne Eintrag hier wäre sonst wieder
# unbemerkt unüberwacht.
PASS_PINGS = ("fulltext_index", "markup", "summaries",
              "beschluss_status", "sitzungs_summaries")

# Die Pings des NÄCHTLICHEN Rebuild-Jobs. Eigene Liste, weil Env-Vars am Job
# hängen: `HC_PING_BERATUNGSFOLGE` am Stundenlauf zu prüfen sagt nichts über den
# Rebuild-Job aus, in dem dieser Ping tatsächlich abgesetzt wird.
REBUILD_PINGS = ("fulltext_rebuild", "beratungsfolge", "planzeiten", "storyalarm")
# Der Nachlese-Job der Beratungsfolge (`beratung_nachlesen.py`, Job
# `ratsmonitor-beratungen`, nachts vor dem Rebuild).
NACHLESEN_PINGS = ("beratung_nachlesen",)


def env_name(name: str) -> str:
    """Die Env-Var, aus der `healthcheck.ping_success(name)` seine URL liest."""
    return f"HC_PING_{name.upper()}"


def fehlende(namen, *, env) -> list:
    """Die Namen ohne brauchbare Ping-URL, sortiert und ohne Doppelte.

    Rein (kein Netz). Eine leere Var zählt als fehlend: `ping_success` strippt
    und prüft auf Wahrheit, sie ist also exakt so stumm wie eine fehlende.
    """
    return sorted({n for n in namen if not (env.get(env_name(n)) or "").strip()})


def entscheide(eintrag, *, fehlend, jetzt):
    """Reine Entscheidung (kein Netz): folgt aus dieser Lücke eine Mail?

    Rückgabe: (aktion, neuer_eintrag) mit aktion ∈ {"ruhig","alarm","gemeldet"}.
    Gemeldet wird nur, was NEU fehlt. Eine kleiner gewordene Lücke ist eine
    Verbesserung und keine Nachricht wert, wird aber fortgeschrieben, damit ein
    späterer Rückfall wieder als neu gilt. Die Tagesmarke `zuletzt_gemeldet`
    schreibt erst der Aufrufer nach erfolgreichem Versand (Muster
    `laufzeit.entscheide`).
    """
    neu = dict(eintrag or {})
    neu["geprueft"] = jetzt.isoformat()
    if not fehlend:
        # Lücke geschlossen: die Drossel zurücksetzen, sonst schwiege der
        # Wächter, wenn dieselbe Var später erneut verschwindet.
        neu.pop("gemeldet", None)
        neu.pop("zuletzt_gemeldet", None)
        return "ruhig", neu
    bisher = set(neu.get("gemeldet") or ())
    neu["gemeldet"] = list(fehlend)
    if set(fehlend) <= bisher:
        return "gemeldet", neu
    return "alarm", neu


# ---------------------------------------------------------------------------
# Betrieb: Stand in GCS, Meldung per Mail
# ---------------------------------------------------------------------------
from notify_captcha import _send, ALERT_TO      # noqa: E402  (Transport, wie leerlauf.py)

STAND_KEY = "data/pingwache.json"


def stand_key(bereich=None):
    """Je Bereich ein eigener Stand (Gruppen des Stundenlaufs, Nachlauf,
    Rebuild): mit einem gemeinsamen setzte ein lückenloser Bereich die Drossel
    eines anderen zurück, und der mailte jede Stunde neu."""
    return f"data/pingwache-{bereich}.json" if bereich else STAND_KEY


def _jetzt():
    """Jetzt als aware datetime (Europe/Berlin). Monkeypatchbar in Tests."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Berlin"))
    except Exception:                                   # pragma: no cover
        return dt.datetime.now().astimezone()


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


def _text(fehlend):
    """Die Mail nennt die Namen, die Vars und den Weg, sie zu füllen."""
    zeilen = [f"  {n:<22} {env_name(n)}" for n in fehlend]
    return "\n".join([
        f"{len(fehlend)} Pass/Pässe setzen einen Deadman-Ping ab, für den am Job "
        "keine Ping-URL steht:", "",
        *zeilen, "",
        "Ohne die Env-Var überspringt healthcheck.ping_success den Ping WORTLOS.",
        "Diese Pässe sehen im Code überwacht aus und sind es nicht: sie könnten",
        "dauerhaft ausfallen, ohne dass irgendwo etwas aufleuchtet.",
        "",
        "Zu tun: Check in der healthchecks-Instanz anlegen",
        "(Projekt Ratsmonitor, Schedule 0 8-18 * * *, Grace 6 h), dann die",
        "Ping-URL additiv als obige Env-Var an den Job hängen.",
        "",
        "Hintergrund und der Fall, der das ausgeloest hat (build_beschluss_status,",
        "wochenlang unbemerkt unüberwacht): docs/alarme.md.",
    ])


def _betreff(fehlend):
    if len(fehlend) == 1:
        return f"Ratsmonitor: Pass ohne Deadman-Ping ({fehlend[0]})"
    return f"Ratsmonitor: {len(fehlend)} Pässe ohne Deadman-Ping"


def melden(*, namen, bereich=None, s3=None, to=None, jetzt=None, env=None):
    """Prüft die Ping-Verdrahtung und mailt, wenn eine neue Lücke auftaucht.

    Nie werfend — ein Wächter darf den Lauf nie kippen. Rückgabe: die gemeldeten
    Namen oder None, wenn nichts zu melden war.
    """
    import os
    try:
        env = env if env is not None else os.environ
        if not env.get("CLOUD_RUN_JOB"):
            return None         # lokal ist die fehlende Var der Normalfall
        jetzt = jetzt or _jetzt()
        fehlend = fehlende(namen, env=env)
        key = stand_key(bereich)
        stand = _lade_stand(s3, key=key)
        vorher = stand.get("gemeldet")
        aktion, eintrag = entscheide(stand, fehlend=fehlend, jetzt=jetzt)
        print(f"[pingwache] {len(namen)} Pings geprüft, "
              f"{len(fehlend)} ohne URL -> {aktion}", flush=True)
        if aktion == "alarm":
            text = _text(fehlend)
            if _send(to or ALERT_TO, _betreff(fehlend), "<pre>" + text + "</pre>", text):
                eintrag["zuletzt_gemeldet"] = jetzt.date().isoformat()
            else:
                # Die Lücke NICHT festschreiben: ein gescheiterter Versand soll
                # es im nächsten Lauf erneut versuchen (Muster laufzeit.melden).
                if vorher is None:
                    eintrag.pop("gemeldet", None)
                else:
                    eintrag["gemeldet"] = vorher
                aktion = "versand_fehlgeschlagen"
        _speichere_stand(eintrag, s3, key=key)
        return fehlend if aktion == "alarm" else None
    except Exception as ex:                             # noqa: BLE001
        print(f"[pingwache] WARN melden(): {ex!r}", flush=True)
        return None


# Die Läufe, die heute einen eigenen Stand schreiben (seit 2026-09-23 je Lauf).
LAEUFE = ("incremental-a", "incremental-b", "incremental-c", "incremental-d", "incremental-alle", "nachlauf", "rebuild", "nachlesen")


if __name__ == "__main__":                              # pragma: no cover
    import json
    print(json.dumps({n: _lade_stand(key=stand_key(n)) for n in LAEUFE},
                     ensure_ascii=False, indent=1))
