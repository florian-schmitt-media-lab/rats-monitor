#!/usr/bin/env python3
"""Kurzlebiges, signiertes Token für den Abo-Dienst (Paket C3).

**Das Problem, das es löst:** Die Themen-Seite ruft den Abo-Dienst direkt aus
dem Browser (eine Vorschau dauert 40 bis 90 Sekunden und liefe in das Zeitlimit
einer Vercel-Funktion). Der Dienst steht damit offen im Netz und hatte keinen
Begriff von Identität — `GET /abos?email=…` gab die Abos jeder Adresse heraus,
die jemand erriet. Die einzige Bremse war, die Adresse in der Antwort zu
maskieren. Das ist keine Zugriffskontrolle, das ist eine Krücke.

**Die Lösung:** Seit dem Login-Zwang kennt das Frontend die Adresse aus der
Anmeldung. Die Next-Route `/api/abo-token` (hinter dem Login) stellt daraus ein
Token aus, das genau diese Adresse trägt und nach `GUELTIG_SEK` verfällt. Der
Browser schickt es als `Authorization: Bearer`; der Dienst prüft Signatur und
Ablauf und liefert dann die Abos DIESER Adresse — unmaskiert.

Beide Seiten teilen `ABO_AUTH_SECRET`. Das Token-Format ist bewusst dasselbe
wie beim Session-Cookie (`frontend/lib/user-session-core.ts`):
`base64url(JSON-Nutzlast).base64url(HMAC-SHA256)`. Wer eine Seite ändert, muss
die andere nachziehen.
"""
import os
import json
import time
import base64
import hashlib
import hmac

# 15 Minuten. Lang genug für eine 90-Sekunden-Vorschau samt Nachdenkpause,
# kurz genug, dass ein aus dem Netzwerk-Tab kopiertes Token schnell wertlos ist.
GUELTIG_SEK = int(os.environ.get("ABO_TOKEN_GUELTIG_SEK", "900"))


def _b64e(roh: bytes) -> str:
    return base64.urlsafe_b64encode(roh).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(nutzlast_b64: str, secret: str) -> str:
    roh = hmac.new(secret.encode(), nutzlast_b64.encode(), hashlib.sha256).digest()
    return _b64e(roh)


def normiere(email) -> str:
    """Adressen vergleichen sich klein und ohne Rand-Leerzeichen.

    Dieselbe Regel wie `abo_service._normiert` — sonst fände ein Token für
    `A.Muster@redaktion.example` die Abos von `a.muster@redaktion.example` nicht."""
    return (email or "").strip().lower()


def signiere(email: str, ablauf_ts: float, secret: str) -> str:
    """Token für `email`, gültig bis `ablauf_ts` (Unix-Sekunden)."""
    nutzlast = _b64e(json.dumps(
        {"email": normiere(email), "exp": int(ablauf_ts)},
        separators=(",", ":")).encode())
    return f"{nutzlast}.{_sig(nutzlast, secret)}"


def pruefe(token, secret, jetzt: float = None):
    """Die geprüfte Adresse — oder None bei kaputt, gefälscht oder abgelaufen.

    Ohne `secret` gilt NICHTS. Das ist Absicht: läge die Env-Var am Dienst
    nicht an, würde ein „ohne Secret alles durchwinken" die Härtung genau dann
    abschalten, wenn die Konfiguration schiefliegt."""
    if not secret or not token or not isinstance(token, str):
        return None
    if token.count(".") != 1:
        return None
    nutzlast_b64, sig = token.split(".", 1)
    if not nutzlast_b64 or not sig:
        return None
    try:
        erwartet = _sig(nutzlast_b64, secret)
    except Exception:  # noqa: BLE001 — kaputte Eingabe ist kein Serverfehler
        return None
    if not hmac.compare_digest(sig, erwartet):
        return None
    try:
        daten = json.loads(_b64d(nutzlast_b64))
        email, exp = daten["email"], float(daten["exp"])
    except Exception:  # noqa: BLE001
        return None
    if (jetzt if jetzt is not None else time.time()) > exp:
        return None
    return normiere(email) or None


def aus_header(wert):
    """Das nackte Token aus einem `Authorization`-Header."""
    s = (wert or "").strip()
    if not s:
        return None
    if s.lower().startswith("bearer "):
        s = s[7:].strip()
    return s or None


def secret_aus_env() -> str:
    return os.environ.get("ABO_AUTH_SECRET", "").strip()


def adresse_aus_anfrage(anfrage, secret: str = None):
    """Bequemlichkeit für Flask: geprüfte Adresse aus dem Authorization-Header."""
    return pruefe(aus_header(anfrage.headers.get("Authorization")),
                  secret if secret is not None else secret_aus_env())
