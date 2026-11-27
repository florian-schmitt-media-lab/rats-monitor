"""Der geordnete Pool der LLM-Pässe: parallel rufen, seriell verbuchen.

Kurzzusammenfassungen (`build_summaries`), Beschluss-Status
(`build_beschluss_status`) und Sitzungsvorschau (`build_sitzungs_summaries`)
riefen das Modell bis 2026-09-28 Item für Item nacheinander. Die Aufrufe sind
voneinander unabhängig und warten fast nur auf OpenAI, also laufen sie hier in
einem kleinen Thread-Pool.

Parallel läuft NUR die Arbeit je Item (Sidecar lesen, Modell rufen). Alles
andere bleibt im Hauptthread und in Eingabereihenfolge: Zähler, Log-Zeilen und
vor allem das Schreiben. Die Schreibwege der drei Pässe sind zwar CAS-sicher
(Generation-Precondition, read-merge-write), aber sie schreiben alle das GANZE
Artefakt neu, und GCS nimmt je Objekt etwa einen Schreibvorgang pro Sekunde an.
Sechs Threads am selben Objekt verbrauchten sich gegenseitig die fünf
Konflikt-Runden (`STORE_WRITE_RETRIES`) und liefen ins 429, das keiner der
Schreibwege abfängt. Seriell geschrieben gibt es diesen Konflikt nicht, und das
Ergebnis eines Laufs ist byte-gleich zum seriellen Lauf.

Schalter: `LLM_WORKERS`, sonst `WORKERS` (wie `scrape_incremental`), Default 6,
höchstens `OBERGRENZE` (Rate-Limit von OpenAI). `LLM_WORKERS=1` ist exakt der
alte serielle Lauf.
"""
import contextlib
import os
from concurrent.futures import ThreadPoolExecutor

# Mehr als sechs gleichzeitige Aufrufe bringen bei 25 bzw. 40 Items je Lauf
# kaum noch Zeit, belasten aber das Rate-Limit beider Keys (ein 429 schwenkt
# still auf den Backup-Key, s. openai_client). build_entities fährt ebenfalls 6.
OBERGRENZE = 6
DEFAULT = 6


def workers_aus(env=None) -> int:
    """Poolgröße aus der Umgebung: LLM_WORKERS vor WORKERS, auf 1..OBERGRENZE
    begrenzt. Ein unlesbarer Wert fällt auf den Default, statt den Pass mit
    einem ValueError beim Import zu töten."""
    env = os.environ if env is None else env
    roh = env.get("LLM_WORKERS") or env.get("WORKERS") or str(DEFAULT)
    try:
        n = int(roh)
    except ValueError:
        n = DEFAULT
    return max(1, min(n, OBERGRENZE))


WORKERS = workers_aus()


@contextlib.contextmanager
def geordnet(fn, items, *, workers=None):
    """`fn` auf jedes Item anwenden; liefert (item, ergebnis) in Eingabereihenfolge.

    Ausnahmen aus `fn` kommen beim Abholen GENAU an der Position ihres Items im
    Hauptthread an, also dort, wo die alte for-Schleife sie auch geworfen hätte.
    Was ein Aufrufer als Item-Fehler zählen will (OpenAIError, LLMError), fängt
    er deshalb schon in `fn` ab und gibt es als Wert zurück.

    Endet der Block vorzeitig (Ausnahme, break), werden noch wartende Items
    nicht mehr gestartet; laufende dürfen zu Ende laufen. Mit `workers=1` wird
    nichts vorgezogen: `fn` läuft erst, wenn der Aufrufer das vorige Item
    verarbeitet hat.
    """
    items = list(items)
    n = WORKERS if workers is None else max(1, int(workers))
    if n <= 1 or len(items) <= 1:
        yield ((item, fn(item)) for item in items)
        return
    pool = ThreadPoolExecutor(max_workers=min(n, len(items)))
    try:
        futures = [pool.submit(fn, item) for item in items]
        yield ((item, fut.result()) for item, fut in zip(items, futures))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
