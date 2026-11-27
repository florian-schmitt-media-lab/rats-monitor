"""Gemeinsamer OpenAI-Chat-Completions-POST mit transparentem Key-Failover.

Genutzt von openai_summary.py und openai_entities.py. Wenn der primäre Key sein
Monats-Budget erreicht, widerrufen/gesperrt wird oder der Request sonst nicht
durchgeht, wird derselbe Request still mit dem nächsten konfigurierten Key
wiederholt. Erst wenn ALLE Keys ausfallen, propagiert der Fehler zum Aufrufer
(der bestehende Deadman/Zähler alarmiert).

Failover-Philosophie: JEDER Fehlschlag eines Keys (Transportfehler ODER jeder
Nicht-200-Status) löst den Wechsel auf den nächsten Key aus — nicht nur die
key-typischen 401/403/429. Begründung: ein 5xx kann account-/edge-spezifisch
sein (der Backup hat ein eigenes Kontingent/Routing), und selbst ein
deterministischer 400 schadet beim Zweit-Key nicht (ein Extra-Request, die echte
Ursache bleibt im letzten Fehler-Body sichtbar). Nur der 200-Erfolg beendet die
Schleife; ein 200 mit inhaltlichem Problem (finish_reason/refusal/leer) ist KEIN
Key-Problem und wird vom Aufrufer geprüft, nicht hier gefailovert.

Failover ist still (nur knappe Log-Zeilen, keine Mail). Fehler-Bodies werden vor
dem Einbetten in Exception/Log um key-förmige Zeichenketten bereinigt (OpenAIs
401-Body echot ein maskiertes Key-Fragment zurück).
"""

import re

import requests

import s3util

# Priorität: erst der primäre Key, dann der Backup-Key.
KEY_ENV_NAMES = ("OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP")
API_URL = "https://api.openai.com/v1/chat/completions"
# Responses-API: nötig, wo ein Reasoning-Modell Werkzeuge nutzt (gpt-6-sol nimmt
# Function Tools mit `reasoning_effort` nur hier an, Messung 2026-10-12).
RESPONSES_URL = "https://api.openai.com/v1/responses"

# Key-förmige Zeichenketten (auch OpenAIs maskiertes 401-Echo wie
# "sk-proj-…***…abcd") aus Fehler-Bodies scrubben, bevor sie in Log/Mail landen.
_KEY_RE = re.compile(r"sk-[A-Za-z0-9_\-]{6,}")


def api_keys(env=None) -> list:
    """Liest KEY_ENV_NAMES in Prioritätsreihenfolge aus `env` (Default
    s3util._ENV), strippt, verwirft Leerwerte und dedupt unter Erhalt der
    Reihenfolge (identische Keys nur einmal versuchen)."""
    env = s3util._ENV if env is None else env
    out = []
    seen = set()
    for name in KEY_ENV_NAMES:
        v = (env.get(name) or "").strip()
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def _scrub(text: str, keys) -> str:
    """Key-Material aus einem (Fehler-)Body entfernen: erst die echten Keys
    selbst, dann jedes sk-…-Muster (fängt OpenAIs maskiertes 401-Echo)."""
    if not text:
        return text
    for k in keys:
        if k:
            text = text.replace(k, "sk-***")
    return _KEY_RE.sub("sk-***", text)


def post_chat(payload: dict, *, timeout: int, error_cls, keys=None,
              post=None, log=print, url=None) -> dict:
    """Einzelner Chat-Completions-POST mit Key-Failover; gibt die geparste
    JSON-Antwort (dict) zurück.

    keys default = api_keys() (bereits dedupt); leer ->
    error_cls("OPENAI_API_KEY not set"). post default = `requests.post`, zur
    Aufrufzeit aufgelöst, damit ein per Monkeypatch ersetztes requests.post der
    Aufrufer-Module gilt. Jeder Fehlschlag (Transport oder Nicht-200) schaltet
    auf den nächsten Key; sind alle durch, wird error_cls mit dem letzten
    (gescrubbten) Grund geworfen. Das Parsen der 200-Antwort bleibt Sache des
    Aufrufers. `url` (Default `API_URL`) erlaubt denselben Failover für die
    Responses-API (`RESPONSES_URL`).
    """
    url = url or API_URL
    keys = api_keys() if keys is None else keys
    post = post or requests.post
    if not keys:
        raise error_cls("OPENAI_API_KEY not set")
    n = len(keys)
    last = "kein Versuch"
    for i, key in enumerate(keys, start=1):
        try:
            resp = post(
                url, json=payload, timeout=timeout,
                headers={"Authorization": f"Bearer {key}",
                         "Content-Type": "application/json"},
            )
        except requests.RequestException as exc:
            last = f"Transportfehler: {exc}"
            log(f"[openai] Key {i}/{n}: Transportfehler -> naechster Key")
            continue
        status = resp.status_code
        if status == 200:
            try:
                return resp.json()
            except ValueError as exc:
                # 200 mit Nicht-JSON-Body (z.B. HTML-Fehlerseite eines Proxys):
                # wrappen, damit der Aufrufer zählen/erneut versuchen kann.
                raise error_cls(
                    f"non-JSON response body: "
                    f"{_scrub(resp.text[:300], keys)!r}") from exc
        # Jeder Nicht-200 = dieser Key/Request ging nicht durch -> nächsten Key.
        last = f"HTTP {status}: {_scrub(resp.text[:300], keys)}"
        log(f"[openai] Key {i}/{n} ohne Erfolg (HTTP {status}) -> naechster Key")
    raise error_cls(f"alle OpenAI-Keys erschoepft; letzter: {last}")
