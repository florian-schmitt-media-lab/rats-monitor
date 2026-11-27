"""Takt je Host: der kleinste Abstand zwischen zwei Abrufen desselben Portals.

Warum: Pausen in einem Adapter gelten je Schleife, nicht je Host; Worker und
Jobs addieren sich. Der Takt hier gilt für jeden Abruf einer Session und über
alle Threads eines Prozesses.

Wie es wirkt: Den Abstand setzt `robots_txt` aus dem `Crawl-delay` der
robots.txt eines Hosts (`setze(host, sekunden)`); ein Adapter kann einen
eigenen Mindestabstand anmelden, es gilt der größere. `scrape_vorlagen.
make_session` hängt `bewachen` an `session.send`.

Ab Werk gilt für jeden Host `MINDESTABSTAND` (1 s, Env
`RATSMONITOR_MINDESTABSTAND`, 0,5 bis 60 s): kommunale Portale laufen oft auf kleinen
Servern, und mehrere Worker sollen sich addieren, nicht vervielfachen. Ein
Crawl-delay kann den Abstand nur erhöhen.
"""
import os
import threading
import time
from urllib.parse import urlsplit


def _mindestabstand() -> float:
    """Aus der Env, auf 0,5 bis 60 s gedeckelt; Unlesbares heißt 1 s."""
    try:
        wert = float(os.environ.get("RATSMONITOR_MINDESTABSTAND", "1"))
    except ValueError:
        return 1.0
    if wert != wert:   # nan
        return 1.0
    return min(60.0, max(0.5, wert))


MINDESTABSTAND = _mindestabstand()

_ABSTAND = {}    # host -> Sekunden
_LETZTER = {}    # host -> Zeitpunkt des letzten Abrufs (monotonic)
_SPERRE = threading.Lock()
_HOST_SPERREN = {}
_jetzt = time.monotonic
_schlafen = time.sleep


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def setze(url_oder_host: str, sekunden: float) -> None:
    host = _host(url_oder_host) if "://" in url_oder_host else url_oder_host.lower()
    if host and sekunden:
        with _SPERRE:
            _ABSTAND[host] = max(float(sekunden), _ABSTAND.get(host, 0.0))


def abstand_fuer(url_oder_host: str) -> float:
    host = _host(url_oder_host) if "://" in url_oder_host else url_oder_host.lower()
    return max(_ABSTAND.get(host, 0.0), MINDESTABSTAND)


def warte(url: str) -> None:
    """Schläft, bis seit dem letzten Abruf dieses Hosts sein Abstand vergangen ist."""
    host = _host(url)
    abstand = max(_ABSTAND.get(host, 0.0), MINDESTABSTAND)
    if not host or not abstand:
        return
    with _SPERRE:
        sperre = _HOST_SPERREN.setdefault(host, threading.Lock())
    with sperre:
        letzter = _LETZTER.get(host)
        if letzter is not None:
            rest = letzter + abstand - _jetzt()
            if rest > 0:
                _schlafen(rest)
        _LETZTER[host] = _jetzt()


def bewachen(session):
    """Hängt den Takt vor jeden Abruf dieser Session."""
    senden = session.send

    def send(request, **kw):
        warte(getattr(request, "url", "") or "")
        return senden(request, **kw)

    session.send = send
    return session
