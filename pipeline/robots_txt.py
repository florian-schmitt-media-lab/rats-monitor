"""robots.txt-Prüfung vor jedem Abruf eines Portals, für alle Adapter.

Ratsmonitor ruft Portale nur ab, wenn ihre robots.txt den Pfad für unseren
User-Agent erlaubt. Die Prüfung sitzt an einer Stelle: `bewachen(session)`
hängt sie an `session.send`, und `scrape_vorlagen.make_session` installiert sie
für jede Session vor dem Takt (außen liegen nur Riegel und Zeitbudget, die
nichts senden). Weil requests Redirects über `session.send` schickt, wird auch
jedes Redirect-Ziel geprüft.

User-Agent: `RatsMonitorBot/1.0`, per Env `RATSMONITOR_USER_AGENT`
überschreibbar (etwa mit einer Kontakt-URL des Betreibers). Ein Browser-String
oder der Name eines allgemeinen Abrufwerkzeugs wird abgelehnt
(`pruefe_user_agent`, schon beim Import). Abgeglichen wird das Produkt-Token,
also die führenden Buchstaben, `_` und `-` des User-Agents (vor `/`,
Leerzeichen oder Klammer), ohne Groß-/Kleinschreibung. Eine Gruppe meint uns,
wenn sie dieses Token, `RatsMonitorBot` oder einen Anfang davon ab fünf Zeichen
nennt (`RatsMonitor`): ein eigener User-Agent hebelt keine Sperre gegen
RatsMonitorBot aus.

Die robots.txt wird als UTF-8 gelesen (RFC 9309), gleich welchen charset der
Server nennt; ein führendes BOM fällt weg.

Auslegung nach RFC 9309:

- Gruppe: alle Gruppen, die uns nennen (s. o.); sonst die Gruppen für `*`;
  sonst ist alles erlaubt, mit zwei Ausnahmen:
- Werkzeug-Sperre: Sperrt eine Gruppe ein allgemeines Abrufwerkzeug
  (`WERKZEUGE`: python-requests, Scrapy, curl, wget …) für den Pfad, ist er für
  uns verboten, auch neben einer `*`-Gruppe. Wir sind ein Skript, gleich unter
  welchem Namen; nur eine Gruppe für uns geht vor.
- Geist der Datei: Gibt es weder eine Gruppe für uns noch eine für `*`, sperrt
  die Datei aber Googlebot oder Bingbot für den Pfad, ist er auch für uns
  verboten. Solche Dateien („alle gängigen Bots blockieren“) zählen die Crawler auf, die der Betreiber kennt;
  wer die beiden großen Suchmaschinen aussperrt, will keinen Crawler. Nach
  dem Buchstaben von RFC 9309 wären wir frei, gemeint ist es nicht.
- Regel: die längste passende `Allow`/`Disallow` gewinnt, bei Gleichstand
  `Allow`. `*` steht für beliebige Zeichen, `$` am Ende verankert. Geprüft wird
  Pfad plus Query. `/robots.txt` selbst ist immer erlaubt.
- Antwort auf die robots.txt:

  | Antwort                         | Urteil                                  |
  |---------------------------------|-----------------------------------------|
  | 200                             | Regeln lesen                            |
  | 200 mit Gate-Seite              | verboten (eine Sperrseite erlaubt nichts)|
  | 404, 410, übrige 4xx            | erlaubt (keine robots.txt)              |
  | 401, 403                        | verboten                                |
  | 408, 429                        | verboten, nur für 10 Minuten gemerkt    |
  | 5xx, Timeout, TLS-/Netzfehler   | verboten, nur für 10 Minuten gemerkt    |

`Crawl-delay` der geltenden Gruppe setzt den Takt des Hosts (`takt.setze`).
Der Abruf der robots.txt selbst hält den Takt ein; an einen gesperrten Host
(`portal_block`) geht auch er nicht. 429 oder eine Gate-Seite an der robots.txt
sperren den Host wie jede andere Sperre.

Bei Verbot wirft der Abruf `RobotsVerboten`, bevor etwas gesendet wird, und es
gibt eine Logzeile je Host (`[robots] VERBOTEN <host> <pfad>`). Gegen Adapter,
die Ausnahmen an Nebenwegen schlucken, merkt sich das Modul den Befund: die Jobs
rufen `vergessen()` vor einer Kommune und `pruefen(stadt)` danach, wie bei
`portal_block`.

`_holen` ist die einzige Netzstelle; Tests ersetzen sie (conftest.py).
"""
import os
import re
import threading
import time
from urllib.parse import unquote, urlsplit

import requests

import portal_block
import takt
import zwischenzertifikate

STANDARD_USER_AGENT = "RatsMonitorBot/1.0"

TTL_ERGEBNIS = 24 * 3600
TTL_FEHLER = 10 * 60
TIMEOUT = (5, 15)

_jetzt = time.monotonic

_LOCK = threading.Lock()
_CACHE = {}          # origin -> (gueltig_bis, eintrag)
_HOST_LOCKS = {}     # origin -> Lock, damit parallele Worker einmal abrufen
_GESEHEN = {}        # host -> {"pfad", "anzahl", "grund"} seit `vergessen()`
_GELOGGT = set()     # Hosts mit Logzeile in diesem Prozess


class RobotsVerboten(RuntimeError):
    """Die robots.txt des Portals erlaubt diesen Abruf nicht. Kein
    Einzelfehler: die Kommune gilt als gescheitert, es gibt keinen Retry."""


_TOKEN = re.compile(r"[A-Za-z_-]+")

# Allgemeine Abrufwerkzeuge. Sperrt eine robots.txt sie, will der Betreiber
# keine Skripte, und ein Skript sind wir, gleich unter welchem Namen.
WERKZEUGE = (  # http-konvention: nur Namen, kein Abruf
    "python-requests", "python-urllib", "python-httpx", "httpx", "aiohttp",  # http-konvention: nur Namen
    "scrapy", "curl", "wget", "libwww-perl", "go-http-client", "okhttp",
    "java", "node-fetch", "axios", "httpclient")

_BROWSER_MERKMALE = ("mozilla/", "applewebkit/", "chrome/", "safari/", "firefox/",
                     "gecko/", "edg/", "opera/", "opr/")
_PRODUKTE = re.compile(r"([a-z][a-z0-9_-]*)/")


def produkt_token(ua: str = None) -> str:
    """`RatsMonitorBot/1.0 (+url)` und `RatsMonitorBot (+url)` -> `ratsmonitorbot`."""
    ua = (ua or USER_AGENT).strip()
    m = _TOKEN.match(ua)
    return (m.group(0) if m else ua.split("/", 1)[0].strip()).lower()


def pruefe_user_agent(ua: str) -> str:
    """Gibt `ua` zurück, wenn er einen eigenen Bot benennt. Ein Browser-String
    oder der Name eines allgemeinen Abrufwerkzeugs ist kein ehrlicher
    User-Agent und wirft `ValueError`."""
    low = (ua or "").strip().lower()
    if not low:
        raise ValueError("RATSMONITOR_USER_AGENT ist leer")
    if any(m in low for m in _BROWSER_MERKMALE):
        raise ValueError(f"RATSMONITOR_USER_AGENT gibt sich als Browser aus: {ua!r}")
    ohne_kommentar = re.sub(r"\([^)]*\)", " ", low)
    produkte = set(_PRODUKTE.findall(ohne_kommentar)) | {produkt_token(ua)}
    if any(p in WERKZEUGE or p.split("-")[0] in WERKZEUGE
           or any(p.endswith("-" + w) for w in WERKZEUGE) for p in produkte):
        raise ValueError(f"RATSMONITOR_USER_AGENT nennt kein eigenes Produkt: {ua!r}")
    return ua.strip()


USER_AGENT = pruefe_user_agent(
    os.environ.get("RATSMONITOR_USER_AGENT", "").strip() or STANDARD_USER_AGENT)


def _unsere_tokens(token: str = None) -> set:
    """Die Namen, unter denen eine robots.txt uns meint: das Token des
    gesendeten User-Agents und immer auch `ratsmonitorbot`, damit ein eigener
    User-Agent keine Sperre gegen RatsMonitorBot aushebelt."""
    if token:
        return {token.lower()}
    return {produkt_token(), produkt_token(STANDARD_USER_AGENT)}


def _nennt_uns(agents: set, tokens: set) -> bool:
    """Eine Gruppe meint uns, wenn sie unser Token nennt oder einen Anfang davon
    (`RatsMonitor` für `ratsmonitorbot`), mindestens fünf Zeichen lang."""
    return any(a != "*" and (a == t or (len(a) >= 5 and t.startswith(a)))
               for a in agents for t in tokens)


# ---------------------------------------------------------------------------
# Parsen und Auslegen (rein, ohne Netz)
# ---------------------------------------------------------------------------
def parsen(text: str) -> list:
    """Gruppen einer robots.txt: [{"agents": set, "regeln": [(allow, muster)],
    "delay": float|None}]. Unbekannte Zeilen (Sitemap, Host) fallen weg."""
    gruppen = []
    aktuell = None
    in_regeln = False
    for zeile in (text or "").lstrip("\ufeff").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if ":" not in zeile:
            continue
        schluessel, wert = zeile.split(":", 1)
        schluessel = schluessel.strip().lower()
        wert = wert.strip()
        if schluessel == "user-agent":
            if aktuell is None or in_regeln:
                aktuell = {"agents": set(), "regeln": [], "delay": None}
                gruppen.append(aktuell)
                in_regeln = False
            aktuell["agents"].add(wert.split("/", 1)[0].strip().lower())
        elif schluessel in ("allow", "disallow"):
            if aktuell is None:
                continue
            in_regeln = True
            if wert:
                aktuell["regeln"].append((schluessel == "allow", wert))
        elif schluessel == "crawl-delay":
            if aktuell is None:
                continue
            in_regeln = True
            try:
                aktuell["delay"] = float(wert)
            except ValueError:
                pass
    return gruppen


def gruppe_fuer(gruppen: list, token: str = None):
    """(regeln, delay) der für `token` geltenden Gruppen, zusammengeführt."""
    tokens = _unsere_tokens(token)
    treffer = [g for g in gruppen if _nennt_uns(g["agents"], tokens)]
    if not treffer:
        treffer = [g for g in gruppen if "*" in g["agents"]]
    regeln = [r for g in treffer for r in g["regeln"]]
    delays = [g["delay"] for g in treffer if g["delay"]]
    return regeln, (max(delays) if delays else None)


# Stellvertreter für „alle Crawler“, wenn eine Datei weder uns noch `*` nennt.
STELLVERTRETER = ("googlebot", "bingbot")


def stellvertreter_sperre(gruppen: list, pfad: str, token: str = None):
    """Die Sperre eines Stellvertreters für `pfad` als (agent, muster), sonst
    None. Greift nur, wenn keine Gruppe für `token` und keine für `*` da ist."""
    tokens = _unsere_tokens(token)
    if any(_nennt_uns(g["agents"], tokens) or "*" in g["agents"] for g in gruppen):
        return None
    for agent in STELLVERTRETER:
        regeln = [r for g in gruppen if agent in g["agents"] for r in g["regeln"]]
        regel = regel_fuer(regeln, pfad)
        if regel is not None and not regel[0]:
            return agent, regel[1]
    return None


def werkzeug_sperre(gruppen: list, pfad: str, token: str = None):
    """Die Sperre eines allgemeinen Abrufwerkzeugs für `pfad` als (agent,
    muster), sonst None. Greift auch neben einer `*`-Gruppe, nur eine Gruppe für
    uns geht vor."""
    if any(_nennt_uns(g["agents"], _unsere_tokens(token)) for g in gruppen):
        return None
    for agent in WERKZEUGE:
        regeln = [r for g in gruppen if agent in g["agents"] for r in g["regeln"]]
        regel = regel_fuer(regeln, pfad)
        if regel is not None and not regel[0]:
            return agent, regel[1]
    return None


def _muster_regex(muster: str):
    ende = muster.endswith("$")
    kern = muster[:-1] if ende else muster
    rx = ".*".join(re.escape(teil) for teil in _norm(kern).split("*"))
    return re.compile(rx + ("$" if ende else ""))


def _norm(pfad: str) -> str:
    # Prozent-Kodierung vergleichbar machen, ohne `*` und `$` zu verändern.
    return unquote(pfad)


def regel_fuer(regeln: list, pfad: str):
    """Die geltende Regel (allow, muster) für `pfad`, sonst None."""
    pfad = _norm(pfad or "/")
    beste = None
    for allow, muster in regeln:
        if not _muster_regex(muster).match(pfad):
            continue
        laenge = len(muster)
        if beste is None or laenge > beste[0] or (laenge == beste[0] and allow):
            beste = (laenge, allow, muster)
    return (beste[1], beste[2]) if beste else None


def _pfad(url: str) -> str:
    teile = urlsplit(url)
    pfad = teile.path or "/"
    return pfad + ("?" + teile.query if teile.query else "")


def _origin(url: str) -> str:
    teile = urlsplit(url)
    return f"{teile.scheme.lower()}://{teile.netloc.lower()}"


# ---------------------------------------------------------------------------
# Abruf und Cache
# ---------------------------------------------------------------------------
def _holen(url: str):  # http-konvention: liest die robots.txt selbst
    """(status, text) der robots.txt. Einzige Netzstelle dieses Moduls.

    Immer UTF-8 (RFC 9309): `r.text` dekodierte text/plain ohne charset als
    ISO-8859-1, ein BOM klebte dann an der ersten Zeile und machte aus
    `User-agent: *` + `Disallow: /` ein „alles erlaubt"."""
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT,
                     verify=zwischenzertifikate.ca_bundle(), allow_redirects=True)
    return r.status_code, r.content.decode("utf-8-sig", "replace")


def _laden(origin: str):
    """Eintrag für einen Origin: ("regeln", gruppen) oder ("pauschal", erlaubt,
    grund) samt Gültigkeit in Sekunden."""
    try:
        status, text = _holen(origin + "/robots.txt")
    except Exception as ex:  # noqa: BLE001 - jeder Abruffehler heißt „nicht erreichbar"
        return ("pauschal", False, f"robots.txt nicht erreichbar ({type(ex).__name__})"), TTL_FEHLER
    if status == 200:
        import gate
        kopf = (text or "")[:1024].lower()
        if ("<html" in kopf or "<!doctype" in kopf) and gate.is_gate(text):
            return ("pauschal", False, "robots.txt hinter Gate-Seite"), TTL_ERGEBNIS
        return ("regeln", parsen(text)), TTL_ERGEBNIS
    if status in (401, 403):
        return ("pauschal", False, f"robots.txt antwortet {status}"), TTL_ERGEBNIS
    if status in (408, 429):
        # „Nicht jetzt", nicht „keine robots.txt": wie ein Serverfehler.
        return ("pauschal", False, f"robots.txt nicht erreichbar ({status})"), TTL_FEHLER
    if 400 <= status < 500:
        return ("pauschal", True, f"keine robots.txt ({status})"), TTL_ERGEBNIS
    return ("pauschal", False, f"robots.txt nicht erreichbar ({status})"), TTL_FEHLER


def _eintrag(origin: str):
    with _LOCK:
        treffer = _CACHE.get(origin)
        if treffer and treffer[0] > _jetzt():
            return treffer[1]
        host_lock = _HOST_LOCKS.setdefault(origin, threading.Lock())
    with host_lock:
        with _LOCK:
            treffer = _CACHE.get(origin)
            if treffer and treffer[0] > _jetzt():
                return treffer[1]
        host = urlsplit(origin).hostname or ""
        if portal_block.gesperrt(host):
            eintrag, ttl = ("pauschal", False, "Host sperrt uns"), TTL_FEHLER
        else:
            takt.warte(origin + "/robots.txt")
            eintrag, ttl = _laden(origin)
            if eintrag[0] == "pauschal" and eintrag[2].startswith(("robots.txt hinter Gate",
                                                                    "robots.txt nicht erreichbar (429")):
                # Eine Sperre schon an der robots.txt: der Host bekommt keinen
                # weiteren Abruf, und die Jobs pausieren ihn wie jede Sperre.
                portal_block.merken(host, eintrag[2])
        if eintrag[0] == "regeln":
            _, delay = gruppe_fuer(eintrag[1])
            if delay:
                takt.setze(urlsplit(origin).hostname or "", delay)
        with _LOCK:
            _CACHE[origin] = (_jetzt() + ttl, eintrag)
        return eintrag


def urteil(url: str):
    """(erlaubt, grund) für einen Abruf von `url`."""
    teile = urlsplit(url or "")
    if teile.scheme not in ("http", "https") or not teile.netloc:
        return True, "keine Web-URL"
    if teile.path == "/robots.txt":
        return True, "robots.txt selbst"
    eintrag = _eintrag(_origin(url))
    if eintrag[0] == "pauschal":
        return eintrag[1], eintrag[2]
    werkzeug = werkzeug_sperre(eintrag[1], _pfad(url))
    if werkzeug:
        agent, muster = werkzeug
        return False, f"Abrufwerkzeug {agent} gesperrt (Disallow: {muster})"
    regeln, _ = gruppe_fuer(eintrag[1])
    regel = regel_fuer(regeln, _pfad(url))
    if regel is None:
        sperre = stellvertreter_sperre(eintrag[1], _pfad(url))
        if sperre:
            agent, muster = sperre
            name = {"googlebot": "Googlebot", "bingbot": "Bingbot"}.get(agent, agent)
            return False, f"keine Gruppe für uns oder *, {name} gesperrt (Disallow: {muster})"
        return True, "keine Regel"
    allow, muster = regel
    return allow, f"{'Allow' if allow else 'Disallow'}: {muster}"


def erlaubt(url: str) -> bool:
    return urteil(url)[0]


# ---------------------------------------------------------------------------
# Merker und Session-Wächter
# ---------------------------------------------------------------------------
def _merken(host: str, pfad: str, grund: str) -> bool:
    """Merkt den Befund; True, wenn der Host in diesem Prozess neu ist."""
    with _LOCK:
        b = _GESEHEN.setdefault(host, {"pfad": pfad, "anzahl": 0, "grund": grund})
        b["anzahl"] += 1
        neu = host not in _GELOGGT
        _GELOGGT.add(host)
    return neu


def befunde() -> dict:
    with _LOCK:
        return {h: dict(b) for h, b in _GESEHEN.items()}


def vergessen() -> None:
    with _LOCK:
        _GESEHEN.clear()


def zuruecksetzen() -> None:
    """Cache, Merker und Log-Gedächtnis leeren (Tests, Befund-Skript)."""
    with _LOCK:
        _CACHE.clear()
        _HOST_LOCKS.clear()
        _GESEHEN.clear()
        _GELOGGT.clear()


def pruefen(stadt: str = "") -> None:
    """Wirft `RobotsVerboten`, wenn seit `vergessen()` ein Abruf verboten war,
    auch wenn der Adapter die Ausnahme selbst geschluckt hat."""
    with _LOCK:
        gesehen = next(iter(_GESEHEN.items()), None)
    if gesehen:
        host, b = gesehen
        raise RobotsVerboten(f"[{stadt or host}] robots.txt verbietet {host}{b['pfad']} "
                             f"({b['grund']}, {b['anzahl']} Abruf(e) unterlassen)")


def bewachen(session):
    """Prüft jeden Abruf dieser Session gegen die robots.txt seines Hosts und
    setzt den ehrlichen User-Agent."""
    session.headers["User-Agent"] = USER_AGENT
    senden = session.send

    def send(request, **kw):
        url = getattr(request, "url", "") or ""
        ok, grund = urteil(url)
        if not ok:
            teile = urlsplit(url)
            host = teile.hostname or "?"
            pfad = _pfad(url)
            if _merken(host, pfad, grund):
                print(f"[robots] VERBOTEN {host} {pfad}", flush=True)
            raise RobotsVerboten(f"[{host}] robots.txt verbietet {pfad} ({grund})")
        return senden(request, **kw)

    session.send = send
    return session
