"""Speicher des Zustands je Gremien-/Sitzungs-Abo: `abos/gremien-stand/<id>.json`.

Warum ein eigenes Objekt je Abo und nicht ein Feld am Abo (wie beim Themen-
und Personen-Abo): der Zustand eines Gremien-Abos hält Sitzungen, Dokument-
Kennungen und den Vermerk je Ereignis und Adresse, also ein Vielfaches eines
Themen-Abos. In `abos/abos.json` liefe das bei jedem Laden der Abo-Liste
mit, und der stündliche Lauf schriebe dieses eine Objekt für alle anderen
Abos mit um (mehr Konflikte mit dem Dienst). Je Abo ein Objekt heißt: der
Lauf schreibt nur, was er bearbeitet, und `GET /abos` liest es nur für die
eigenen Gremien-Abos dazu.

Drei Regeln, die man dem Code nicht ansieht:

1. **Der Prefix MUSS unter `abos/` liegen.** Der App-SA hat im privaten
   Bucket eine BEDINGTE Schreib-Bindung auf `abos/`. Ein Zustand anderswo
   wäre ein stiller 403 bei jedem Schreibversuch (`test_abo_gremien_stand`
   hält den Prefix fest).
2. **Wer schreibt was.** Der Dienst legt den Zustand beim Anlegen an
   (create-only, `if_generation_match=0`) und löscht ihn beim Löschen. Der
   Lauf ändert ihn per Compare-and-Swap (`s3util.cas_update`). Ein Anlegen
   überschreibt nie einen vorhandenen Zustand, ein Ändern belebt nie einen
   gelöschten wieder.
3. **Lesen ist im Dienst fail-open** (`GET /abos` zeigt dann `stand: null`),
   im Lauf nicht: dort heißt ein unlesbarer Zustand, dass dieses Abo nicht
   bearbeitet wird, statt still einen neuen Erststand zu bauen.

Lokal liegen die Objekte als Dateien neben `.abo-daten/abos.json` (Ordner
`gremien-stand/`), damit `ABO_STORE=lokal` den ganzen Weg ohne GCS spielt.
"""
import json
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

from google.api_core import exceptions as gexc

import s3util

PREFIX = "abos/gremien-stand/"
LESE_WORKERS = 8


def schluessel(abo_id: str) -> str:
    return f"{PREFIX}{abo_id}.json"


class _Stand:
    def lese_viele(self, abo_ids) -> dict:
        """{abo_id: zustand} für die vorhandenen; parallel, weil `GET /abos`
        darauf wartet."""
        ids = [a for a in dict.fromkeys(abo_ids or ()) if a]
        if not ids:
            return {}
        with ThreadPoolExecutor(max_workers=min(LESE_WORKERS, len(ids))) as ex:
            werte = list(ex.map(self.lese, ids))
        return {a: w for a, w in zip(ids, werte) if w is not None}


class GcsStand(_Stand):
    art = "gcs"

    def __init__(self, bucket=None, bucket_name: str = None):
        self._bucket = bucket
        self._name = bucket_name or s3util._ENV.get("FEEDBACK_GCS_BUCKET")

    def bucket(self):
        if self._bucket is None:
            if not self._name:
                raise RuntimeError("FEEDBACK_GCS_BUCKET ist nicht gesetzt; der "
                                   "Zustand der Gremien-Abos gehört in den privaten "
                                   "Bucket.")
            self._bucket = s3util.get_bucket(self._name)
        return self._bucket

    def lese(self, abo_id: str):
        return s3util.get_json(self.bucket(), schluessel(abo_id), default=None)

    def anlegen(self, abo_id: str, stand: dict) -> bool:
        try:
            s3util.put_bytes(self.bucket(), schluessel(abo_id),
                             json.dumps(stand, ensure_ascii=False).encode("utf-8"),
                             content_type="application/json; charset=utf-8",
                             cache_control="no-store", if_generation_match=0)
            return True
        except gexc.PreconditionFailed:
            return False

    def aendere(self, abo_id: str, mutator):
        def rein(alt):
            if alt is None:
                return None
            return mutator(alt)
        return s3util.cas_update(self.bucket(), schluessel(abo_id), rein,
                                 default=None, cache_control="no-store")

    def loesche(self, abo_id: str) -> None:
        try:
            blob = self.bucket().get_blob(schluessel(abo_id))
            if blob is not None:
                blob.delete()
        except Exception as exc:  # noqa: BLE001 - fail-open, s. Modul
            print(f"[gremien-stand] Löschen von {abo_id} gescheitert: {exc!r}",
                  flush=True)


class LokalerStand(_Stand):
    art = "lokal"

    def __init__(self, ordner):
        self.ordner = pathlib.Path(ordner)

    def _pfad(self, abo_id: str) -> pathlib.Path:
        return self.ordner / pathlib.Path(schluessel(abo_id)).name

    def lese(self, abo_id: str):
        p = self._pfad(abo_id)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - lokal nachsichtig wie abo_store
            return None

    def _schreibe(self, abo_id: str, stand: dict) -> None:
        p = self._pfad(abo_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(stand, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(p)

    def anlegen(self, abo_id: str, stand: dict) -> bool:
        if self._pfad(abo_id).exists():
            return False
        self._schreibe(abo_id, stand)
        return True

    def aendere(self, abo_id: str, mutator):
        alt = self.lese(abo_id)
        if alt is None:
            return None
        neu = mutator(alt)
        if neu is None:
            return None
        self._schreibe(abo_id, neu)
        return neu

    def loesche(self, abo_id: str) -> None:
        try:
            self._pfad(abo_id).unlink()
        except FileNotFoundError:
            pass


def aus_env(datei=None, art: str = None):
    """Gleiche Umschaltung wie `abo_store.aus_env` (`ABO_STORE=lokal|gcs`).
    Lokal liegt der Ordner neben der Abo-Datei."""
    name = ((art or "").strip() or (os.environ.get("ABO_STORE") or "").strip()
            or s3util._ENV.get("ABO_STORE") or "lokal").lower()
    if name in ("lokal", "local", "datei"):
        basis = pathlib.Path(datei or os.environ.get("ABO_DATEN")
                             or ".abo-daten/abos.json")
        return LokalerStand(basis.parent / "gremien-stand")
    if name == "gcs":
        return GcsStand()
    raise RuntimeError(f"unbekannter ABO_STORE {name!r} (erlaubt: lokal, gcs)")
