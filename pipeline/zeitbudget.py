"""Zeitbudget je Kommune im Stundenlauf.

Die drei Gruppen des Stundenlaufs arbeiten ihre Kommunen seriell ab und haben
zusammen 3000 s Task-Timeout. Antwortet ein Portal mit 20 bis 115 s je
Seite, reißt seine Gruppe das Timeout, und keines der Portale dahinter läuft
oder pingt. Eine Frist je Kommune hält ein langsames
Portal von den übrigen fern.

Wie sie wirkt: `kommune(sekunden)` setzt die Frist für die Dauer einer
Kommune, `bewachen(session)` hängt an `session.send` eine Prüfung, die nach
Fristablauf jeden weiteren Abruf mit `ZeitbudgetErreicht` abweist, bevor er
rausgeht. Damit laufen die Schleifen aller Adapter schnell leer, ohne dass ein
Adapter die Frist kennen muss. `scrape_incremental._run_passes` wertet sie aus:
kein Deadman-Ping, kein Retry, bis dahin Gesichertes bleibt im Index.

Die Frist ist ein Modul-Global, kein thread-lokaler Wert: die Fetch-Worker
eines Passes laufen in eigenen Threads und müssen sie sehen. Gesetzt wird sie
nur aus dem Hauptthread, und die Kommunen laufen dort nacheinander.
"""
import time
from contextlib import contextmanager

_jetzt = time.monotonic
_frist = None   # Ende der laufenden Frist (monotonic) oder None


class ZeitbudgetErreicht(RuntimeError):
    def __init__(self, stelle: str = ""):
        super().__init__(f"Zeitbudget erreicht (bei {stelle})" if stelle
                         else "Zeitbudget erreicht")
        self.stelle = stelle


@contextmanager
def kommune(sekunden):
    """Frist für eine Kommune. `None` heißt ohne Frist (Backfill, Einzellauf)."""
    global _frist
    if sekunden is None:
        yield
        return
    _frist = _jetzt() + max(0.0, float(sekunden))
    try:
        yield
    finally:
        _frist = None


def abgelaufen() -> bool:
    return _frist is not None and _jetzt() >= _frist


def pruefen(stelle: str = "") -> None:
    if abgelaufen():
        raise ZeitbudgetErreicht(stelle)


def bewachen(session):
    """Hängt die Fristprüfung vor jeden Abruf dieser Session."""
    senden = session.send

    def send(request, **kw):
        pruefen(getattr(request, "url", "") or "")
        return senden(request, **kw)

    session.send = send
    return session
