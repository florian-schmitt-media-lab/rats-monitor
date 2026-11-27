#!/usr/bin/env python3
"""Der Python-Schreiber des Roh-Event-Journals (SPEC §4.4).

**Warum ein Journal und kein Tages-Aggregat.** Die Vorgänger-Fassung zählte
Enum-Ereignisse direkt in `analytics/daily/<tag>.json` hoch — per CAS-Merge bei
jedem Request. Das war billig und ist an genau einer Stelle teuer geworden: an
jeder Frage, die niemand vorher bedacht hatte. Ein Aggregat beantwortet nur die
Fragen, für die es gebaut wurde; „welche Kommunen hat diese Person nie
angesehen" war aus Zählern nicht mehr zu holen. Seit dem Umbau wandern die
Rohereignisse unverändert in den Bucket, und der nächtliche Rollup
(`analytics_rollup.py`) leitet daraus die bequeme Tagesansicht ab. Ist eine
Ableitung falsch, wird sie korrigiert und neu gefahren; die Rohdaten bleiben.

**Ein Objekt je Batch, kein CAS.** Genau das Muster von `abo_protokoll.py`:
append-only, ein Schreibvorgang je Ereignis, kein Lesen davor. Die Batch-Id
steht im Objektnamen, ein doppelt geliefertes Beacon überschreibt also sein
eigenes Objekt. Kommt das Duplikat über eine Sekunden- oder Tagesgrenze,
entstehen zwei Objekte — deshalb dedupt der Rollup ZUSÄTZLICH über das Feld
`batch`. Gürtel und Hosenträger, beide billig.

**Fail-open, immer.** Telemetrie darf nie einen Nutzer-Request, einen
Mailversand oder eine Suche kippen. `sicher_schreibe` schluckt jeden Fehler und
loggt ihn nur. Eine Lücke im Journal ist Betriebszustand, kein Alarm; der
Deadman im Rollup (`_lauf_gesund`) fängt den Totalausfall.

**IAM:** Der App-SA hat auf dem privaten Bucket eine bedingte Schreib-Bindung
auf `analytics/` (zweite Bindung neben `abos/`, s. `docs/infra.md`). Wer `PREFIX`
verschiebt, verliert das Schreibrecht — und merkt es wegen fail-open nicht.
Deshalb nagelt ein Test den Prefix fest.
"""
import json
import uuid
import traceback

import s3util

#: Siehe IAM-Hinweis im Modul-Docstring. Ein Test hält diesen Wert fest.
PREFIX = "analytics/journal/"

#: Schema-Version des Journal-Objekts. Der Rollup liest offen (unbekannte
#: Schlüssel werden toleriert); die Version ist der Notausgang, falls sich die
#: BEDEUTUNG eines Feldes je ändert.
VERSION = 1


def _jetzt():
    """Aware `datetime` in UTC. In Tests monkeypatchbar (Muster `leerlauf._jetzt`)."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def schluessel(batch: str, empfangen) -> str:
    """`analytics/journal/<tag>/<HHMMSS>-<batch>.json`.

    Tag UND Uhrzeit in Europe/Berlin — sonst sortierte ein Objekt von 01:30
    Berliner Zeit vor eines von 23:30 des Vortags, obwohl es später ankam.
    Zeit vor Batch-Id, damit das Prefix-Listing schon chronologisch ist
    (identisches Warum wie `abo_protokoll.schluessel`)."""
    from zoneinfo import ZoneInfo
    lokal = empfangen.astimezone(ZoneInfo("Europe/Berlin"))
    return f"{PREFIX}{lokal.date().isoformat()}/{lokal.strftime('%H%M%S')}-{batch}.json"


def objekt(quelle: str, nutzer, events, *, batch: str = None, empfangen=None) -> dict:
    """Das Journal-Objekt in der Form aus SPEC §4.4.

    `empfangen` ist die SERVER-Zeit und damit die Wahrheit; eine mitgelieferte
    Client-Zeit steht nur als Detail an den einzelnen Events. Client-Uhren gehen
    falsch, und eine falsch gestellte Uhr darf keine Tagesauswertung verschieben."""
    e = empfangen if empfangen is not None else _jetzt()
    return {
        "v": VERSION,
        "batch": batch or uuid.uuid4().hex,
        "empfangen": e.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "quelle": quelle,
        "nutzer": nutzer or None,
        "events": list(events or []),
    }


class GcsJournal:
    """Schreibt Journal-Objekte in den privaten Bucket."""

    def __init__(self, bucket=None):
        self._bucket = bucket

    def bucket(self):
        if self._bucket is None:
            name = (s3util._ENV.get("FEEDBACK_GCS_BUCKET") or "").strip()
            if not name:
                raise RuntimeError("FEEDBACK_GCS_BUCKET fehlt")
            self._bucket = s3util.get_bucket(name)
        return self._bucket

    def schreibe(self, obj: dict, empfangen=None) -> str:
        """Ein Objekt ablegen; gibt den Key zurück."""
        from datetime import datetime, timezone
        e = empfangen
        if e is None:
            e = datetime.strptime(obj["empfangen"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)
        key = schluessel(obj["batch"], e)
        s3util.put_bytes(
            self.bucket(), key,
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(),
            content_type="application/json; charset=utf-8",
            cache_control="no-store")
        return key


_STANDARD = GcsJournal()


def sicher_schreibe(quelle: str, nutzer, events, *, journal=None,
                    batch: str = None, empfangen=None) -> bool:
    """Ein Journal-Objekt schreiben und dabei NIEMALS werfen.

    Rückgabe nur zur Information (Tests, Logs). Der Aufrufer soll sie ignorieren
    dürfen: die Suche, der Mailversand und der Nutzer-Request laufen weiter,
    egal was GCS gerade tut."""
    try:
        j = journal if journal is not None else _STANDARD
        e = empfangen if empfangen is not None else _jetzt()
        j.schreibe(objekt(quelle, nutzer, events, batch=batch, empfangen=e), empfangen=e)
        return True
    except Exception as exc:  # noqa: BLE001 — Telemetrie kippt nie den Aufrufer
        print(f"[analytics-journal] {quelle} nicht geschrieben: {exc}")
        if s3util._ENV.get("ANALYTICS_DEBUG"):
            traceback.print_exc()
        return False
