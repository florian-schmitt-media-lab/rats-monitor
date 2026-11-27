"""Speicher der Themen-Abos: lokale Datei (Prototyp) oder privater GCS-Bucket
(Cloud Run). Umgeschaltet über `ABO_STORE=lokal|gcs`, Default `lokal`.

Vier Entscheidungen, die man dem Code sonst nicht ansieht:

1. **Warum überhaupt GCS.** Cloud Run hat ein ephemeres Dateisystem: jede neue
   Instanz startet mit leerer Platte, und beim Skalieren laufen zwei Instanzen
   nebeneinander. Eine Datei unter `.abo-daten/` wäre dort kein Speicher,
   sondern ein Zwischenspeicher, der beim nächsten Deploy verschwindet — mit
   ihm die Abos der Beta-Redakteure.

2. **Warum der PRIVATE Bucket.** Abos tragen E-Mail-Adressen, also PII. Der
   Daten-Bucket ist `allUsers:objectViewer` (öffentliche RIS-Dokumente); ein
   Abo dort abgelegt wäre für jeden im Netz lesbar. Deshalb liegt alles im
   `FEEDBACK_GCS_BUCKET` (`example-ratsmonitor-private`,
   `public-access-prevention: enforced`), unter dem eigenen Prefix `abos/`.

3. **Warum Compare-and-Swap statt „lesen, ändern, schreiben".** Zwei Instanzen
   (`max-instances=2`) und acht Threads schreiben auf dasselbe Objekt. Ohne
   Precondition gewinnt der letzte Schreiber und löscht das Abo, das ein
   anderer Nutzer eine Sekunde vorher angelegt hat — ohne Fehlermeldung. Muster
   und Retry-Zahl folgen `build_summaries._write_entry`: mit
   `if_generation_match` schreiben, bei `PreconditionFailed` frisch lesen und
   die eigene Änderung erneut anwenden. Deshalb nimmt `_aendere` eine
   **Mutator-Funktion** und keine fertige Liste: nur so lässt sich die Änderung
   nach einem Konflikt auf dem neuen Stand wiederholen.

4. **Eine defekte JSON wird NIE überschrieben.** Liest sich das Objekt nicht
   als JSON, wirft der Lesepfad (`json.loads`) — und dieser Fehler bleibt
   stehen, statt auf „leere Liste" zurückzufallen. Der bequeme Fallback wäre
   hier der Datenverlust: ein halb geschriebenes Objekt gälte als „keine Abos",
   und der nächste Schreibvorgang machte diesen Verlust dauerhaft. Lieber ein
   lauter Fehler und ein Objekt, das man von Hand reparieren kann.

Der lokale Store bleibt bewusst nachsichtig (kaputte Datei = leere Liste): dort
ist der Bestand ein Wegwerf-Prototyp auf der eigenen Platte, und ein Redakteur,
der eine halb geschriebene Datei erwischt, soll den Prototyp weiter benutzen
können.
"""

import datetime
import json
import os
import pathlib

from google.api_core import exceptions as gexc

import s3util

ABOS_KEY = "abos/abos.json"
KONTINGENT_KEY = "abos/kontingent.json"
DEFAULT_DATEI = ".abo-daten/abos.json"
SCHREIBVERSUCHE = 6

# Kostendeckel. Der Dienst ist bewusst öffentlich (die Closed-Beta-Seite ruft
# ihn direkt aus dem Browser auf, ohne Login), also ist der Deckel die einzige
# Bremse zwischen einem neugierigen Skript und einer OpenAI-Rechnung.
MAX_VORSCHAU_PRO_TAG = int(os.environ.get("ABO_MAX_VORSCHAU_PRO_TAG") or "150")
MAX_VORSCHAU_PRO_IP_STUNDE = int(
    os.environ.get("ABO_MAX_VORSCHAU_PRO_IP_STUNDE") or "15")

MELDUNG_TAG = ("Das Tageskontingent für Vorschauen ist aufgebraucht. "
               "Morgen geht es weiter.")
MELDUNG_IP = ("Sie haben in dieser Stunde schon viele Vorschauen erzeugt. "
              "Bitte versuchen Sie es in der nächsten Stunde erneut.")


class SpeicherFehler(RuntimeError):
    """Der Abo-Speicher ist nicht schreibbar (Dauerkonflikt, GCS-Fehler)."""


# --------------------------------------------------------------------------
# Reine Funktionen (der testbare Kern)
# --------------------------------------------------------------------------

def zeitschluessel(jetzt: datetime.datetime) -> tuple:
    """(Tagesschlüssel, Stundenschlüssel) in UTC.

    UTC und nicht Europe/Berlin: der Tageswechsel des Kontingents darf nicht
    davon abhängen, in welcher Zone die Instanz gerade denkt, sonst zählt die
    eine Instanz noch auf gestern und die andere schon auf heute.
    """
    return jetzt.strftime("%Y-%m-%d"), jetzt.strftime("%Y-%m-%dT%H")


def aufgeraeumt(stand: dict, tag: str, stunde: str) -> dict:
    """Zähler auf das relevante Fenster eindampfen.

    Ohne das wüchse das Objekt mit jeder besuchenden IP dauerhaft weiter und
    jede Vorschau bezahlte den Download der gesamten Historie. Was vorbei ist,
    kann nichts mehr begrenzen.
    """
    tage = {k: int(v) for k, v in (stand.get("tag") or {}).items() if k == tag}
    ips = {k: int(v) for k, v in (stand.get("ip") or {}).items()
           if k.split("|", 1)[0] == stunde}
    return {"tag": tage, "ip": ips}


def kontingent_pruefen(stand: dict, ip: str, jetzt: datetime.datetime, *,
                       max_tag: int = None, max_ip_stunde: int = None) -> tuple:
    """Darf diese IP jetzt eine Vorschau starten? Rückgabe: (neuer Stand, Meldung).

    Leere Meldung = erlaubt, dann ist der Stand hochgezählt. Bei Ablehnung
    bleibt der Stand unverändert; ein abgelehnter Versuch soll das Kontingent
    nicht zusätzlich verbrauchen (sonst sperrt sich ein hämmernder Client
    selbst immer weiter aus, und der Zähler misst nicht mehr die Kosten).
    """
    max_tag = MAX_VORSCHAU_PRO_TAG if max_tag is None else int(max_tag)
    max_ip_stunde = (MAX_VORSCHAU_PRO_IP_STUNDE if max_ip_stunde is None
                     else int(max_ip_stunde))
    tag, stunde = zeitschluessel(jetzt)
    neu = aufgeraeumt(stand or {}, tag, stunde)
    ip_schluessel = f"{stunde}|{(ip or 'unbekannt').strip()}"
    if neu["tag"].get(tag, 0) >= max_tag:
        return neu, MELDUNG_TAG
    if neu["ip"].get(ip_schluessel, 0) >= max_ip_stunde:
        return neu, MELDUNG_IP
    neu["tag"][tag] = neu["tag"].get(tag, 0) + 1
    neu["ip"][ip_schluessel] = neu["ip"].get(ip_schluessel, 0) + 1
    return neu, ""


def _als_liste(daten) -> list:
    return daten if isinstance(daten, list) else []


# --------------------------------------------------------------------------
# Stores
# --------------------------------------------------------------------------

class _Store:
    """Gemeinsame Logik beider Speicher: Read-Modify-Write mit Wiederholung.

    Die Unterklassen liefern nur `_lese` (Daten + Version) und `_schreibe`
    (wirft `gexc.PreconditionFailed`, wenn die Version nicht mehr stimmt).
    """

    schreibversuche = SCHREIBVERSUCHE
    art = "?"

    def _lese(self, key: str, default):
        raise NotImplementedError

    def _schreibe(self, key: str, daten, version) -> None:
        raise NotImplementedError

    def _aendere(self, key: str, default, mutator):
        """`mutator(daten) -> (neue_daten, ergebnis)`.

        Gibt der Mutator `None` als neue Daten zurück, wird NICHT geschrieben
        (nichts zu tun, z.B. abgelehntes Kontingent oder unbekanntes Abo) —
        ein Schreibvorgang ohne Änderung würde nur Konflikte für andere
        erzeugen.
        """
        letzter = None
        for _ in range(self.schreibversuche):
            daten, version = self._lese(key, default)
            neu, ergebnis = mutator(daten)
            if neu is None:
                return ergebnis
            try:
                self._schreibe(key, neu, version)
                return ergebnis
            except gexc.PreconditionFailed as exc:
                letzter = exc
                print(f"[abo-store] {key} parallel geändert, erneut lesen+mergen")
        raise SpeicherFehler(
            f"{key}: Schreib-Konflikt nach {self.schreibversuche} Versuchen "
            f"nicht auflösbar") from letzter

    # --- Abos ---
    def lade_abos(self) -> list:
        return _als_liste(self._lese(ABOS_KEY, [])[0])

    def aendere_abos(self, mutator):
        def rein(daten):
            return mutator(_als_liste(daten))
        return self._aendere(ABOS_KEY, [], rein)

    def abo_anlegen(self, abo: dict) -> dict:
        def mutator(abos):
            return abos + [abo], abo
        return self.aendere_abos(mutator)

    def abo_loeschen(self, abo_id: str) -> bool:
        def mutator(abos):
            rest = [a for a in abos if a.get("id") != abo_id]
            if len(rest) == len(abos):
                return None, False
            return rest, True
        return self.aendere_abos(mutator)

    def abo_aendern(self, abo_id: str, aendere):
        """`aendere(abo)` bekommt eine Kopie des FRISCH gelesenen Abos.

        Wichtig für den Rückblick: der läuft Minuten, in denen nebenan Abos
        angelegt oder gelöscht werden. Geschrieben wird deshalb nie die alte
        Gesamtliste, sondern nur dieses eine Abo im aktuellen Bestand.
        """
        def mutator(abos):
            for i, a in enumerate(abos):
                if a.get("id") == abo_id:
                    neu = list(abos)
                    neu[i] = aendere(dict(a))
                    return neu, neu[i]
            return None, None
        return self.aendere_abos(mutator)

    # --- Kostendeckel ---
    def verbrauche_vorschau(self, ip: str, *, jetzt: datetime.datetime = None,
                            max_tag: int = None, max_ip_stunde: int = None) -> str:
        """Eine Vorschau anmelden. Rückgabe: leerer String = erlaubt, sonst die
        Meldung für den Nutzer (HTTP 429)."""
        jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)

        def mutator(stand):
            neu, meldung = kontingent_pruefen(
                stand if isinstance(stand, dict) else {}, ip, jetzt,
                max_tag=max_tag, max_ip_stunde=max_ip_stunde)
            return (None, meldung) if meldung else (neu, "")
        return self._aendere(KONTINGENT_KEY, {}, mutator)

    def verbrauche_empfaenger(self, besitzer: str, anzahl: int, *,
                              jetzt: datetime.datetime = None, max_tag: int = None) -> str:
        """Neue Zusatz-Empfänger eines Gremien-Abos anmelden. Rückgabe wie
        `verbrauche_vorschau`: leerer String = erlaubt.

        Ein EIGENES Objekt neben `kontingent.json`: `aufgeraeumt` dort kennt
        nur `tag` und `ip` und würfe einen dritten Zähler bei jeder Vorschau
        weg."""
        import abo_gremien
        jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
        if int(anzahl) <= 0:
            return ""

        def mutator(stand):
            neu, meldung = abo_gremien.empfaenger_kontingent_pruefen(
                stand if isinstance(stand, dict) else {}, besitzer, anzahl, jetzt,
                max_tag=max_tag)
            return (None, meldung) if meldung else (neu, "")
        return self._aendere(abo_gremien.EMPFAENGER_KONTINGENT_KEY, {}, mutator)


class LokalerStore(_Store):
    """Prototyp-Speicher: eine JSON-Datei je Schlüssel, atomar geschrieben."""

    art = "lokal"

    def __init__(self, datei=None):
        self.datei = pathlib.Path(datei or DEFAULT_DATEI)

    def _pfad(self, key: str) -> pathlib.Path:
        # Der Abo-Schlüssel bleibt die übergebene Datei (Bestandsverhalten und
        # der Vertrag der bestehenden Tests); alles andere landet daneben.
        if key == ABOS_KEY:
            return self.datei
        return self.datei.parent / pathlib.Path(key).name

    def _lese(self, key: str, default):
        p = self._pfad(key)
        if not p.exists():
            return default, None
        try:
            return json.loads(p.read_text(encoding="utf-8")), None
        except Exception:
            # Lokal bewusst nachsichtig, s. Modul-Docstring.
            return default, None

    def _schreibe(self, key: str, daten, version) -> None:
        p = self._pfad(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(p)


class GcsStore(_Store):
    """Betriebs-Speicher: privater Bucket, Prefix `abos/`, CAS-Schreiben."""

    art = "gcs"

    def __init__(self, bucket=None, bucket_name: str = None):
        self._bucket = bucket
        self._name = bucket_name or s3util._ENV.get("FEEDBACK_GCS_BUCKET")

    def bucket(self):
        """Bucket-Handle, erst beim ersten Zugriff. Der Import des Moduls (und
        damit der Start des Dienstes samt `/health`) darf nie an GCS hängen."""
        if self._bucket is None:
            if not self._name:
                raise SpeicherFehler(
                    "FEEDBACK_GCS_BUCKET ist nicht gesetzt — ohne den privaten "
                    "Bucket gibt es keinen Ablageort für Abos (E-Mail-Adressen "
                    "gehören nicht in den öffentlichen Daten-Bucket).")
            self._bucket = s3util.get_bucket(self._name)
        return self._bucket

    def _lese(self, key: str, default):
        # json.loads wirft bei defektem Objekt — bewusst, s. Modul-Docstring.
        return s3util.get_json_with_generation(self.bucket(), key, default=default)

    def _schreibe(self, key: str, daten, version) -> None:
        s3util.put_bytes(
            self.bucket(), key,
            json.dumps(daten, ensure_ascii=False, indent=2).encode("utf-8"),
            content_type="application/json; charset=utf-8",
            cache_control="no-store",
            if_generation_match=0 if version is None else version)


def aus_env(datei=None, art: str = None) -> _Store:
    """Store nach `ABO_STORE` (Default lokal, damit der Prototyp weiterläuft).

    Ein unbekannter Wert wirft, statt still lokal zu speichern: ein Tippfehler
    in `ABO_STORE=gsc` auf Cloud Run hieße, dass alle Abos in einer Datei
    landen, die beim nächsten Deploy verschwindet — und das würde niemandem
    auffallen, bis die Abos weg sind.
    """
    name = ((art or "").strip() or (os.environ.get("ABO_STORE") or "").strip()
            or s3util._ENV.get("ABO_STORE") or "lokal").lower()
    if name in ("lokal", "local", "datei"):
        return LokalerStore(datei)
    if name == "gcs":
        return GcsStore()
    raise SpeicherFehler(f"unbekannter ABO_STORE {name!r} (erlaubt: lokal, gcs)")
