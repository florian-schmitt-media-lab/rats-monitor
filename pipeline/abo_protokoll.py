"""Nutzungs-Protokoll des Themen-Abo-Dienstes: wer hat WAS eingegeben und WAS
kam dabei heraus.

Zweck ist nicht Buchhaltung, sondern Produktarbeit: Der Dienst ist eine Beta,
und die einzige Frage, die zählt, lautet „wofür benutzen die Redakteure das
und was bekommen sie zurück?". Vor diesem Modul war die Antwort nicht
rekonstruierbar — eine Vorschau lebte im RAM eines Requests und war danach
weg; dauerhaft blieb nur das ANGELEGTE Abo (also der seltene Erfolgsfall) und
ein anonymer Kostenzähler in `abos/kontingent.json`. Genau die interessanten
Fälle (jemand probiert drei Formulierungen und legt am Ende nichts an) hat
niemand je gesehen.

Vier Entscheidungen, die man dem Code sonst nicht ansieht:

1. **Prefix `abos/` ist Pflicht, nicht Geschmack.** Der Dienst läuft als
   `ratsmonitor-app` und hat auf dem privaten Bucket eine BEDINGTE
   IAM-Bindung: `objectAdmin` nur für Objekte unterhalb von `abos/`
   (`resource.name.startsWith(...)`), sonst nur Leserecht. Ein Protokoll unter
   `protokoll/` wäre kein Ablageort, sondern ein stiller 403 bei jedem
   Schreibversuch — und weil das Protokollieren bewusst fail-open ist (s. 3),
   fiele das nicht einmal auf. `test_abo_protokoll` hält den Prefix fest.

2. **Ein Objekt je Ereignis, kein Sammel-JSON.** Der Abo-Speicher nebenan
   schreibt per Compare-and-Swap in EIN Objekt, weil er einen Bestand pflegt,
   den man ändern und löschen können muss. Ein Protokoll ist das Gegenteil:
   nur Anhängen, nie Ändern. Zwei Instanzen mal acht Threads, die eine
   wachsende Liste per Read-Modify-Write fortschreiben, erzeugen genau die
   Konflikte und Verlust-Risiken, die hier ohne jeden Gegenwert wären; ein
   Vorschau-Eintrag mit voller Trefferliste ist zudem groß (~5-30 KB), und
   jeder Schreiber lüde erst den ganzen Tag herunter. Ein Objekt je Ereignis
   kann nicht kollidieren, kann nichts überschreiben, und der Tagesordner
   macht das Lesen eines Zeitraums zu einem Prefix-Listing.

3. **Protokollieren darf NIE den Request kippen (fail-open).** Der Nutzer hat
   40 bis 90 Sekunden auf seine Vorschau gewartet; sie ihm wegen eines
   GCS-Schluckaufs als Fehler zu zeigen, wäre der Bug, den dieses Modul
   verursacht statt behebt. `sicher_schreiben` schluckt daher jeden Fehler und
   meldet ihn nur ins Log. Umgekehrt heißt das: eine Lücke im Protokoll ist
   ein Betriebszustand, kein Alarm.

4. **Kein Klartext: nur Pseudonyme, keine Adressen, keine IPs.** Die Frage,
   für die das Protokoll existiert, lautet „eine Person zehnmal oder zehn
   Personen je einmal" — dafür genügt eine STABILE Kennung, der Name der
   Person gehört nicht dazu. Deshalb steht in jedem Eintrag das Pseudonym aus
   `analytics_pseudonym` (SPEC §6.3) und nicht mehr die Adresse; wer eine
   Kennung auflösen muss, tut das lokal über `analytics_aufloesung.py` und
   braucht dafür das Secret. Zwei Regeln hängen daran: Fehlt das Secret, steht
   `pseudonym: null` im Eintrag und NIE die Adresse als Rückfall (sonst
   schriebe die Anlage ausgerechnet dann Klartext, wenn ihre Konfiguration
   schiefliegt), und die Umsetzung sitzt HIER im Eintrags-Bau statt an den
   Aufrufstellen: ein `email=`, das ein künftiger Aufrufer durchreicht, wird
   damit unterwegs pseudonymisiert, statt unbemerkt im Bucket zu landen.
   Die frühere Besucher-Kennung aus dem Browser entfällt ersatzlos — sie
   verkettete Vorschau und angelegtes Abo zur Beta-Zeit, als die Vorschau noch
   ohne Anmeldung lief; seit dem Login-Zwang liegt die Adresse in jedem
   Schritt vor und das Pseudonym leistet dieselbe Verkettung besser.
"""

import datetime
import json
import os
import pathlib
import uuid

import analytics_pseudonym
import s3util

PREFIX = "abos/protokoll/"
DEFAULT_ORDNER = ".abo-daten/protokoll"

# Deckel gegen Ausreißer: ein einzelner Eintrag soll das Protokoll nicht
# sprengen (und die Statistik-Seite nicht unlesbar machen). Gemessen liegt eine
# volle Vorschau bei 5-30 KB; 400 KB ist großzügig und fängt nur den Unfall.
MAX_TREFFER = 60
MAX_TEXT = 2000


def _zeit(jetzt=None) -> datetime.datetime:
    return jetzt or datetime.datetime.now(datetime.timezone.utc)


def _gekuerzt(wert, grenze: int = MAX_TEXT) -> str:
    text = "" if wert is None else str(wert)
    return text if len(text) <= grenze else text[:grenze] + " […]"


def zeitstempel(jetzt: datetime.datetime) -> str:
    """Sekundengenaue UTC-Zeit als `2026-08-07T09:15:30Z`.

    Das `Z` statt des `+00:00`, das `isoformat()` liefert, ist kein Geschmack:
    dasselbe Protokoll wird vom Frontend beschrieben (`lib/protokoll/store.ts`,
    JS kennt nur die Z-Form). Zwei Schreibweisen im selben Ordner hießen zwei
    Schlüssel-Formate, die sich nicht mehr sauber gegeneinander sortieren, und
    ein `+` mitten im Objektnamen.
    """
    return jetzt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def eintrag(art: str, *, jetzt: datetime.datetime = None, **felder) -> dict:
    """Baut einen Protokoll-Eintrag. Rein, damit der Inhalt testbar ist, ohne
    einen Bucket zu brauchen.

    `email=` ist der einzige Sonderfall: das Feld heißt im Eintrag `pseudonym`
    und trägt den HMAC der Adresse, nie die Adresse (s. Docstring 4)."""
    daten = {
        "id": uuid.uuid4().hex[:12],
        "zeit": zeitstempel(_zeit(jetzt)),
        "art": art,
    }
    for name, wert in felder.items():
        # Die Adresse wird an dieser einen Stelle zum Pseudonym (s. Docstring 4),
        # die Besucher-Kennung fällt weg. Beides hier statt an den Aufrufstellen:
        # ein durchgereichtes `email=` soll nie im Bucket landen, auch nicht aus
        # einer Aufrufstelle, die es in einem Jahr erst gibt.
        if name == "besucher":
            continue
        if name == "email":
            name, wert = "pseudonym", analytics_pseudonym.pseudonym(wert)
        if isinstance(wert, str):
            wert = _gekuerzt(wert)
        elif isinstance(wert, list) and name in ("treffer", "knapp_daneben"):
            wert = wert[:MAX_TREFFER]
        daten[name] = wert
    return daten


def tagesordner(eintrag_: dict) -> str:
    """`abos/protokoll/<YYYY-MM-DD>/` — der Tag steckt im Zeitstempel."""
    return f"{PREFIX}{(eintrag_.get('zeit') or '')[:10]}/"


def schluessel(eintrag_: dict) -> str:
    """Zeit VOR Zufalls-Id: so sortiert das Prefix-Listing von GCS die
    Ereignisse bereits chronologisch, und das Lesen eines Zeitraums braucht
    keine Sortierung über heruntergeladene Inhalte."""
    zeit = (eintrag_.get("zeit") or "").replace(":", "").replace("-", "")
    return f"{tagesordner(eintrag_)}{zeit}-{eintrag_.get('id') or 'x'}.json"


class _Protokoll:
    art = "?"

    def schreibe(self, eintrag_: dict) -> None:
        raise NotImplementedError

    def sicher_schreibe(self, art: str, **felder) -> None:
        """Fail-open (s. Modul-Docstring Punkt 3): protokollieren, aber nie auf
        Kosten des laufenden Requests."""
        try:
            self.schreibe(eintrag(art, **felder))
        except Exception as exc:  # noqa: BLE001 - bewusst breit, s. Docstring
            print(f"[abo-protokoll] {art} nicht geschrieben: {exc}")


class GcsProtokoll(_Protokoll):
    """Betriebs-Protokoll: privater Bucket, ein Objekt je Ereignis."""

    art = "gcs"

    def __init__(self, bucket=None, bucket_name: str = None):
        self._bucket = bucket
        self._name = bucket_name or s3util._ENV.get("FEEDBACK_GCS_BUCKET")

    def bucket(self):
        if self._bucket is None:
            if not self._name:
                raise RuntimeError("FEEDBACK_GCS_BUCKET ist nicht gesetzt")
            self._bucket = s3util.get_bucket(self._name)
        return self._bucket

    def schreibe(self, eintrag_: dict) -> None:
        s3util.put_bytes(
            self.bucket(), schluessel(eintrag_),
            json.dumps(eintrag_, ensure_ascii=False).encode("utf-8"),
            content_type="application/json; charset=utf-8",
            cache_control="no-store")


class LokalesProtokoll(_Protokoll):
    """Prototyp-Protokoll: dieselbe Ordnerstruktur auf der eigenen Platte."""

    art = "lokal"

    def __init__(self, ordner=None):
        self.ordner = pathlib.Path(ordner or DEFAULT_ORDNER)

    def schreibe(self, eintrag_: dict) -> None:
        pfad = self.ordner / schluessel(eintrag_)[len(PREFIX):]
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(eintrag_, ensure_ascii=False, indent=2),
                        encoding="utf-8")


def aus_env(art: str = None) -> _Protokoll:
    """Folgt `ABO_STORE` (lokal/gcs), damit Speicher und Protokoll nie
    auseinanderlaufen: ein Dienst, der Abos in die Cloud schreibt und sein
    Protokoll auf eine ephemere Container-Platte, verlöre genau das
    Protokoll."""
    name = ((art or "").strip() or (os.environ.get("ABO_STORE") or "").strip()
            or "lokal").lower()
    if name == "gcs":
        return GcsProtokoll()
    if name == "lokal":
        return LokalesProtokoll()
    raise ValueError(f"Unbekanntes ABO_STORE: {name!r}")
