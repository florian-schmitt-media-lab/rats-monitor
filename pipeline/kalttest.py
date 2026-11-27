#!/usr/bin/env python3
"""Täglicher Kalttest der Live-Seite (Cloud-Run-Job ``ratsmonitor-kalttest``).

Misst jeden Morgen um 05:30 (Europe/Berlin) die Wege, an denen die Redaktion
eine kalte Instanz spürt, und vergleicht sie mit ``frontend/perf-budgets.json``.
Das Vorgehen ist der automatisierte Teil des Skills ``kaltstart-messen``.

**Warum die Reihenfolge Messtechnik ist.** Um 05:30 hat seit Stunden niemand
die Seite aufgerufen; die Vercel-Funktion ist kalt. Kalt bleibt sie aber nur
für genau EINE Anfrage: die erste, die eine Funktion erreicht. Deshalb kommt
zuerst die Vorlagen-Stichprobe. Die erste Vorlage mit ``x-vercel-cache: MISS``
ist die erste Erzeugung auf kalter Instanz, jede weitere MISS die auf warmer.
HIT/STALE/PRERENDER kommen aus dem CDN und sagen über die Funktion nichts,
sie zählen nicht; gezogen wird bis ``stichprobe.max_ziehungen``. Erst danach
folgen Heute, Gremium, Person und die beiden ISR-Endpunkte. Der Index für die
Stichprobe kommt vorher direkt aus GCS, nie über die Seite, sonst wärmte er die
Funktion an.

**Warum der Such-Dienst um 05:30 kalt ist.** ``ratsmonitor-search`` läuft
mit ``min-instances=0``; nach der Nacht ohne Nutzer ist er auf null. ``/warmup``
misst damit den echten Kaltstart (DB-Download), die folgende Suche den warmen
Weg.

**Warum kein Retry, weder hier noch am Job (``--max-retries 0``).** Ein zweiter
Versuch träfe warme Instanzen und meldete einen kalten Ausreißer als grün.
Genau der Ausreißer ist das, was dieser Test finden soll.

**Drei Ausgänge:**

- alles im Budget: Erfolgs-Ping mit der Messliste, Exit 0;
- Budget verletzt: Fail-Ping mit Zeilen ``key ist=… budget=…``, Exit 0 (der
  Lauf selbst war in Ordnung, die Seite ist zu langsam);
- nicht messbar (Messung fehlt, 401/Umleitung/5xx, zu wenige unbesuchte
  Vorlagen, Region nicht fra1, Index nicht ladbar): Fail-Ping mit Grund und
  Exit 1, denn dann wissen wir über die Ladezeit nichts.

Env: ``USER_SESSION_SECRET`` (dasselbe wie auf Vercel), ``HC_PING_KALTTEST``,
``SEARCH_URL``, optional ``KALTTEST_BASIS``, ``KALTTEST_EMAIL``,
``KALTTEST_BUDGETS``. Setup: ``setup_kalttest_job.sh``.

Lokal: ``USER_SESSION_SECRET=… ./.venv/bin/python kalttest.py`` (ohne
``HC_PING_KALTTEST`` sind die Pings No-ops).
"""
import base64
import hashlib
import hmac
import json
import os
import pathlib
import random
import re
import sys
import time
import urllib.parse
from dataclasses import dataclass

import healthcheck as hc


def _b64url(roh):
    return base64.urlsafe_b64encode(roh).rstrip(b"=").decode("ascii")


def cookie_token(email, secret, jetzt_ms):
    """Signiertes ``rm_user``-Token, byte-gleich mit ``signSession`` aus
    ``frontend/lib/user-session-core.ts``: ``base64url(JSON).base64url(HMAC)``.

    Die Schlüsselreihenfolge (email, name, iat) und die kompakte JSON-Form
    entsprechen ``JSON.stringify``; die Signatur deckt nur die Payload-Bytes.
    """
    payload = json.dumps({"email": email, "name": "Kalttest", "iat": int(jetzt_ms)},
                         separators=(",", ":"), ensure_ascii=False)
    payload_b64 = _b64url(payload.encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"),
                   hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url(sig)}"


def vorlage_pfad(id_):
    """``<slug>:<source_id>`` → ``/vorlage/<slug>/<source_id>`` wie
    ``idZuPfad`` in ``frontend/lib/id-pfad.ts``: geteilt am ERSTEN Doppelpunkt,
    jedes Segment wie ``encodeURIComponent``. None bei kaputter Id."""
    i = (id_ or "").find(":")
    if i <= 0 or i == len(id_) - 1:
        return None
    return f"/vorlage/{_uri_komponente(id_[:i])}/{_uri_komponente(id_[i + 1:])}"


def _uri_komponente(s):
    return urllib.parse.quote(s, safe="-_.!~*'()")


def stichprobe(records, n, rng):
    """Bis zu ``n`` zufällige, verschiedene Vorlagen-Pfade aus dem Index.

    Zufällig, damit jeder Tag andere, sehr wahrscheinlich nie besuchte
    Vorlagen trifft: nur deren Erzeugung misst die Funktion statt des CDN.
    """
    pfade = [p for p in (vorlage_pfad(r.get("id")) for r in records) if p]
    return rng.sample(pfade, min(n, len(pfade)))


KALT, WARM = "vorlage_erste_erzeugung_kalt", "vorlage_erste_erzeugung_warm"
VORLAGE_KEYS = (KALT, WARM)


@dataclass
class Ergebnis:
    """``status`` ∈ {"ok", "verletzt", "nicht_messbar"}; ``zeilen`` ist der
    Text für Log und Ping, eine Zeile je Befund."""
    status: str
    zeilen: list


def _zeile(key, ist, budget):
    return f"{key} ist={ist:.2f} budget={budget:.2f}"


def _grund(m, region):
    """Warum diese eine Messung keine Ladezeit ist, oder None.

    Jede Antwort außer 200 zählt: 401 (Cookie abgewiesen), 307 (Umleitung
    auf /anmelden), 404 (tote Id im Index), 5xx (Fehler). Ihre Zeit misst
    etwas anderes als den Weg, den die Redaktion geht.
    """
    if m.get("status") is None or m.get("sekunden") is None:
        return f"keine Antwort ({m.get('fehler') or 'unbekannt'}) {m.get('pfad', '')}".rstrip()
    if m["status"] != 200:
        return f"HTTP {m['status']} {m.get('pfad', '')}".rstrip()
    vercel_id = m.get("region")
    if vercel_id is not None:
        # x-vercel-id: `<edge>::<funktion>::<id>`, aus dem CDN nur
        # `<edge>::<id>`. Gepinnt ist allein die Funktion (vercel.json); den
        # Edge-PoP wählt Vercel nach Netznähe des Absenders, er zählt nicht.
        teile = vercel_id.split("::")
        funktion = teile[1:-1]
        if len(teile) < 2 or any(o != region for o in funktion):
            return f"Funktion nicht in {region} (x-vercel-id={vercel_id!r}) {m.get('pfad', '')}".rstrip()
    return None


def bewerte(messungen, budgets):
    """Vergleicht die Messungen mit ``perf-budgets.json`` (rein, kein Netz).

    ``messungen``: Budget-Schlüssel → Liste von Messungen (dict mit ``pfad``,
    ``status``, ``sekunden``, ``cache``, ``region``; ``region`` ist der rohe
    ``x-vercel-id``-Header und None beim Such-Dienst). Maßgeblich ist je
    Schlüssel die langsamste Messung.
    """
    alle, verletzt, gruende = [], [], []
    for key, spec in budgets["budgets"].items():
        liste = messungen.get(key) or []
        if not liste:
            gruende.append(f"{key}: Messung fehlt")
            continue
        kaputt = [g for g in (_grund(m, budgets["region"]) for m in liste) if g]
        if kaputt:
            gruende.extend(f"{key}: {g}" for g in kaputt)
            continue
        ist = max(m["sekunden"] for m in liste)
        zeile = _zeile(key, ist, spec["budget_s"])
        alle.append(zeile)
        if ist > spec["budget_s"]:
            verletzt.append(zeile)
    unbesucht = sum(1 for key in VORLAGE_KEYS for m in messungen.get(key) or ()
                    if m.get("cache") == "MISS")
    mindestens = budgets["stichprobe"]["mindestens_unbesucht"]
    if unbesucht < mindestens:
        gruende.append(f"stichprobe: nur {unbesucht} unbesuchte Vorlagen (MISS), "
                       f"mindestens {mindestens}")
    if gruende:
        # Verletzte Zeilen gehen mit: nicht messbar schlägt verletzt, aber
        # was gemessen wurde, soll im Ping nicht verloren gehen.
        return Ergebnis("nicht_messbar", gruende + verletzt)
    if verletzt:
        return Ergebnis("verletzt", verletzt)
    return Ergebnis("ok", alle)


# ---------------------------------------------------------------------------
# Betrieb: messen, bewerten, pingen
# ---------------------------------------------------------------------------
DEADMAN_SLUG = "kalttest"
BASIS_DEFAULT = "https://ratsmonitor.example.org"
SEARCH_URL_DEFAULT = "https://ratsmonitor-search-000000000000.europe-west3.run.app"
EMAIL_DEFAULT = "abnahme-kalttest@redaktion.example"
GCS_DATEN = "https://storage.googleapis.com/{bucket}/data"
BUCKET_DEFAULT = "example-ratsmonitor-data"
# Ein typischer Redaktions-Begriff mit echten Treffern (nicht den Leerweg
# messen). Nicht „Bebauungsplan": der trifft fast jedes Dokument und braucht
# warm konstant ~0,85 s (gemessen 2026-09-24; Kita, Windpark, Radweg,
# Feuerwehr 0,13–0,25 s), er stünde dauerhaft knapp unter dem Budget.
SUCHBEGRIFF = "Windpark"
# Weit über jedem Budget: ein Timeout ist „keine Antwort" (nicht messbar),
# keine Zeit. Der Warmup darf länger, er wartet ggf. auf einen DB-Tausch.
TIMEOUT_SEITE = 60
TIMEOUT_SUCHE = 120

_HIER = pathlib.Path(__file__).resolve().parent


def budget_datei():
    """Im Image liegt die Datei neben den .py (Dockerfile), im Repo unter
    frontend/. ``KALTTEST_BUDGETS`` überschreibt beides."""
    if os.environ.get("KALTTEST_BUDGETS"):
        return pathlib.Path(os.environ["KALTTEST_BUDGETS"])
    neben = _HIER / "perf-budgets.json"
    return neben if neben.exists() else _HIER.parent / "frontend" / "perf-budgets.json"


def _messe(http, url, pfad, *, headers=None, vercel=True, timeout=TIMEOUT_SEITE):
    """Eine Anfrage, Zeit bis zu den Antwort-Headern (``stream=True``: der
    Rumpf wird nie geladen). ``elapsed`` von requests läuft vom Absenden bis
    die Header da sind, Verbindungsaufbau inklusive, wie curls
    ``time_starttransfer`` in den Skill-Skripten. Umleitungen werden nicht
    verfolgt: eine 307 auf /anmelden ist ein Befund, keine Ladezeit."""
    try:
        r = http.get(url, headers=headers or {}, stream=True,
                     allow_redirects=False, timeout=timeout)
    except Exception as ex:                         # noqa: BLE001
        return {"pfad": pfad, "status": None, "sekunden": None, "cache": None,
                "region": None, "fehler": type(ex).__name__}
    try:
        return {"pfad": pfad, "status": r.status_code,
                "sekunden": r.elapsed.total_seconds(),
                "cache": r.headers.get("x-vercel-cache"),
                "region": r.headers.get("x-vercel-id", "") if vercel else None}
    finally:
        r.close()


def _lade_json(http, url):
    r = http.get(url, timeout=TIMEOUT_SEITE)
    try:
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {url}")
        return r.json()
    finally:
        r.close()


def _gremium_pfad(gremien, rng):
    """Ein bestehendes Gremium mit Mitgliedern, zufällig. Aus dem Index, nie
    hart kodiert: eine tote Id mäße eine 404."""
    kandidaten = [g["id"] for liste in gremien.values() for g in liste or ()
                  if not g.get("aufgeloest") and g.get("mitglieder") and ":" in g.get("id", "")]
    if not kandidaten:
        return None
    slug, sid = rng.choice(sorted(kandidaten)).split(":", 1)
    return f"/gremium/{_uri_komponente(slug)}/{_uri_komponente(sid)}"


def _person_pfad(personen, rng):
    """Eine amtierende Person aus Melle, wie ``routen.sh`` sie wählt."""
    kandidaten = sorted(p["canonical_id"] for p in personen
                        if p.get("aktuell", True) and p.get("canonical_id")  # fehlt = amtierend
                        and any("Melle" in k for k in p.get("kommunen") or ()))
    if not kandidaten:
        return None
    return f"/person/{_uri_komponente(rng.choice(kandidaten))}"


def messe_alles(http, *, basis, search_url, cookie, budgets, rng):
    """Alle Messungen in der Reihenfolge, die der Modul-Docstring begründet.

    Rückgabe: Budget-Schlüssel → Liste von Messungen (Form s. ``bewerte``).
    """
    gcs = GCS_DATEN.format(bucket=os.environ.get("GCS_BUCKET") or BUCKET_DEFAULT)
    # Erst alle Indexe aus GCS, dann die erste Anfrage an die Seite.
    records = _lade_json(http, f"{gcs}/explorer-aktuell.json")["records"]
    gremien = _lade_json(http, f"{gcs}/gremien.json")
    personen = _lade_json(http, f"{gcs}/personen-index.json")
    gremium = _gremium_pfad(gremien, rng)
    person = _person_pfad(personen, rng)

    # Das Cookie geht nur an die Live-Seite, nie an GCS oder den Such-Dienst.
    seite = {"Cookie": f"rm_user={cookie}"}
    messungen = {}

    def merke(key, m):
        messungen.setdefault(key, []).append(m)
        print(f"[kalttest] {key:<30} {m['status']} {m.get('cache') or '-':<9} "
              f"{m['sekunden'] if m['sekunden'] is not None else '-'} {m['pfad']}", flush=True)

    s = budgets["stichprobe"]
    miss = 0
    for pfad in stichprobe(records, s["max_ziehungen"], rng):
        m = _messe(http, basis + pfad, pfad, headers=seite)
        if m["status"] == 200 and m["cache"] != "MISS":
            print(f"[kalttest] übersprungen ({m['cache']}) {pfad}", flush=True)
            continue
        merke(KALT if KALT not in messungen else WARM, m)
        if m["status"] != 200:
            break           # Zugang oder Seite kaputt: weitere Ziehungen messen dasselbe
        miss += 1
        if miss >= s["vorlagen"]:
            break

    for key, pfad in (("heute_ttfb", "/"), ("gremium", gremium), ("person", person),
                      ("explorer_teil_ttfb", "/api/explorer-aktuell/osnabrueck/0"),
                      ("gebiet_daten_ttfb", "/api/gebiet-daten")):
        if pfad is None:
            print(f"[kalttest] {key}: kein Pfad im Index gefunden", flush=True)
            continue
        merke(key, _messe(http, basis + pfad, pfad, headers=seite))

    merke("suche_warmup_kalt", _messe(http, f"{search_url}/warmup", "/warmup",
                                      vercel=False, timeout=TIMEOUT_SUCHE))
    q = f"/search?q={urllib.parse.quote(SUCHBEGRIFF)}"
    merke("suche_warm", _messe(http, search_url + q, q, vercel=False,
                               timeout=TIMEOUT_SUCHE))
    return messungen


def main(argv=None, *, http=None, rng=None, jetzt_ms=None):
    """Ein Kalttest-Lauf. Rückgabe: Exit-Code (s. Modul-Docstring)."""
    basis = (os.environ.get("KALTTEST_BASIS") or BASIS_DEFAULT).rstrip("/")
    search_url = (os.environ.get("SEARCH_URL") or SEARCH_URL_DEFAULT).rstrip("/")
    email = os.environ.get("KALTTEST_EMAIL") or EMAIL_DEFAULT
    secret = (os.environ.get("USER_SESSION_SECRET") or "").strip()
    try:
        if not secret:
            raise RuntimeError("USER_SESSION_SECRET fehlt: ohne Cookie misst jede "
                               "Seite nur die Umleitung auf /anmelden")
        if not re.fullmatch(r"abnahme-[^@]*@[^@]+", email):
            raise RuntimeError(f"KALTTEST_EMAIL={email!r}: nur Test-Identitäten "
                               "(abnahme-…@), wie frontend/scripts/abnahme-cookie.mjs")
        budgets = json.loads(budget_datei().read_text(encoding="utf-8"))
        if http is None:
            import requests
            http = requests.Session()  # http-konvention: misst die eigene Web-App
        cookie = cookie_token(email, secret,
                              jetzt_ms if jetzt_ms is not None else time.time() * 1000)
        messungen = messe_alles(http, basis=basis, search_url=search_url,
                                cookie=cookie, budgets=budgets,
                                rng=rng or random.Random())
        erg = bewerte(messungen, budgets)
    except Exception as ex:                         # noqa: BLE001
        erg = Ergebnis("nicht_messbar", [f"Abbruch: {ex!r}"])

    kopf = {"ok": "Kalttest grün", "verletzt": "Kalttest: Budget verletzt",
            "nicht_messbar": "Kalttest: nicht messbar"}[erg.status]
    text = "\n".join([f"{kopf} ({basis})", *erg.zeilen])
    print(text, flush=True)
    if erg.status == "ok":
        hc.ping_success(DEADMAN_SLUG, body=text)
        return 0
    hc.ping_fail(DEADMAN_SLUG, text)
    return 1 if erg.status == "nicht_messbar" else 0


if __name__ == "__main__":                          # pragma: no cover
    sys.exit(main(sys.argv[1:]))
