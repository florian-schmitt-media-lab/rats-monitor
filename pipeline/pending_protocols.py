"""Pending-Protocol-Worklist: Sitzungen, deren Protokoll noch aussteht.

Das Kernproblem: Protokolle/Niederschriften werden oft ERST WOCHEN nach der
Sitzung veröffentlicht. Ein rollierendes Vorlagen-Fenster verpasst sie. Diese
Worklist hält je Kommune die (jüngeren) Sitzungen fest, deren Protokoll noch
fehlt, und wird bei jedem Lauf nachgepollt, bis das Protokoll erscheint (resolve)
oder die Sitzung veraltet (expire).

Zwei Schichten:
- REINE ZUSTANDSLOGIK (add_pending/mark_checked/record_found/resolve/expire/due)
  auf einem einfachen dict {key -> entry}. Datum wird injiziert -> deterministisch
  und ohne Netz unit-testbar.
- GCS-PERSISTENZ (load/save) als dünne Hülle über s3util. Der State liegt je
  Kommune unter <slug>/pending_protocols.json (klein, read-merge-write).

entry = {
    "slug", "source_id", "gremium", "sitzungsdatum", "detail_url",
    "added":        ISO-Datum, an dem die Sitzung in die Worklist kam,
    "last_checked": ISO-Datum des letzten Poll-Versuchs (oder None),
    "found":        Liste bereits gefundener Doktypen (z.B. ["beschlussuebersicht"]),
}
"""
from datetime import date

_META_FIELDS = ("slug", "source_id", "gremium", "sitzungsdatum", "detail_url")


def add_pending(state: dict, key: str, meta: dict, today: str) -> bool:
    """Nimmt eine Sitzung in die Worklist auf. Idempotent.

    Rückgabe True, wenn neu hinzugefügt; False, wenn schon vorhanden (added bleibt
    dann unverändert -> das Alter der Sitzung wird nicht zurückgesetzt).
    """
    if key in state:
        return False
    state[key] = {**{f: meta.get(f) for f in _META_FIELDS},
                  "added": today, "last_checked": None, "found": []}
    return True


def mark_checked(state: dict, key: str, today: str) -> None:
    """Vermerkt, dass die Sitzung heute gepollt wurde (bounded Re-Poll je Tag)."""
    if key in state:
        state[key]["last_checked"] = today


def record_found(state: dict, key: str, doktyp: str, today: str) -> None:
    """Merkt einen für die Sitzung gefundenen Doktyp (idempotent) + last_checked."""
    if key not in state:
        return
    entry = state[key]
    if doktyp not in entry["found"]:
        entry["found"].append(doktyp)
    entry["last_checked"] = today


def resolve(state: dict, key: str):
    """Entfernt eine Sitzung aus der Worklist (Protokoll vollständig erfasst).

    Rückgabe: der entfernte Eintrag oder None, falls unbekannt.
    """
    return state.pop(key, None)


def due(state: dict, today: str):
    """Fällige Sitzungen: alle offenen, die heute noch nicht gepollt wurden.

    So wird je Sitzung höchstens EIN Poll pro Tag ausgelöst (schont v.a. den
    burst-empfindlichen Host), auch wenn der Job stündlich läuft.
    """
    return [k for k, e in state.items() if e.get("last_checked") != today]


def _days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


PROTOKOLL_DOKTYP = "protokoll"

# Ab welchem Sitzungsalter eine Sitzung gar nicht erst in die Worklist kommt.
# Bewusst DERSELBE Wert wie der expire-Horizont unten: beide beschreiben die
# Grenze, ab der ein Protokoll als „kommt nicht mehr" gilt. Zwei driftende
# Zahlen ergäben den absurden Zustand, dass ein Eintrag aufgenommen und beim
# selben Lauf wieder verworfen wird (Kopplungstest in test_pending_alter.py).
#
# Warum es die Grenze überhaupt braucht: ohne sie nimmt ein Lauf mit weitem
# Fenster (Archiv-Backfill) JEDE protokolllose Alt-Sitzung auf und pollt sie
# 120 Tage lang täglich nach. Bei einer großen Kommune wären das Hunderte
# Sitzungen, deren Ausschüsse ohnehin nur Protokollauszüge statt Vollprotokolle veröffentlichen
# — also täglich hunderte Abrufe für ein Protokoll, das es nie geben wird.
# Im Regelbetrieb (PROTO_LOOKBACK_DAYS=60) greift die Regel nie.
VERFOLGUNG_MAX_TAGE = 120


def _zu_alt(sitzungsdatum, today: str, max_alter_tage) -> bool:
    """Liegt der Sitzungstermin weiter zurück als `max_alter_tage`?

    Ohne Datum ist die Frage nicht zu beantworten -> False (aufnehmen). Raten
    wäre hier teuer: ein nichtöffentlicher Verwaltungsausschuss bekommt oft
    von der Quelle nie einen Termin, und der veröffentlicht sehr wohl noch."""
    if max_alter_tage is None or not sitzungsdatum:
        return False
    try:
        return _days_between(str(sitzungsdatum)[:10], today) > max_alter_tage
    except ValueError:            # unlesbares Datum ist kein Beleg für „alt"
        return False


def reconcile(state: dict, sitzung: dict, found_doktypen, today: str,
              protokoll_doktyp: str = PROTOKOLL_DOKTYP,
              max_alter_tage: int | None = VERFOLGUNG_MAX_TAGE) -> str:
    """Aktualisiert die Worklist anhand des aktuellen Fundes einer Sitzung.

    - Protokoll vorhanden (protokoll_doktyp in found_doktypen): resolve -> die
      Sitzung fällt aus der Worklist (fertig, nichts mehr nachzupollen).
    - Protokoll fehlt: add_pending (idempotent) + record_found je bereits
      vorhandenem Teil-Doktyp (z.B. nur Einladung/Beschlussübersicht) und
      mark_checked. Die Sitzung bleibt fällig, bis das Protokoll erscheint oder sie
      per expire() veraltet.
    - NEUZUGANG älter als `max_alter_tage` (s. VERFOLGUNG_MAX_TAGE): gar nicht
      erst aufnehmen -> 'zu_alt'. Gefiltert wird ausschließlich der Neuzugang;
      eine bereits verfolgte Sitzung wird weitergepflegt, auch wenn sie
      inzwischen über die Grenze gealtert ist — sonst bliebe sie mit veraltetem
      `found`-Stand liegen, bis `expire` sie holt, und `alerts_due` meldete beim
      nächsten Fund einen Übergang, den es so nie gab.

    `sitzung` liefert die _META_FIELDS (mind. source_id); source_id ist der Key.
    Rückgabe: 'resolved' | 'pending' | 'zu_alt'. Reine Funktion (kein Netz)."""
    key = sitzung["source_id"]
    if protokoll_doktyp in set(found_doktypen):
        resolve(state, key)
        return "resolved"
    if key not in state and _zu_alt(sitzung.get("sitzungsdatum"), today, max_alter_tage):
        return "zu_alt"
    add_pending(state, key, sitzung, today)
    for dt in found_doktypen:
        record_found(state, key, dt, today)
    mark_checked(state, key, today)
    return "pending"


def alerts_due(state: dict, sitzung: dict, found_doktypen, *,
               suppress: bool, alarm_doktypen) -> set:
    """Alarm-relevante Doktypen, die für DIESEN Lauf zu melden sind.

    Anker ist der *Fund-Übergang* auf einer bereits VERFOLGTEN Sitzung: ein
    Doktyp, der im persistierten Worklist-Stand (`entry["found"]`) fehlte und
    jetzt da ist. Das fängt die OParl-Spät-Protokolle, die das 60-Tage-Sitzungs-
    termin-Gate verpasste (die Worklist pollt bis 120 Tage nach).

    Erstsichtung (Sitzung noch NICHT in der Worklist) alarmiert NIE:
    - Sie hat keinen Übergangs-Verlauf -> frische Veröffentlichung ist nicht von
      „lag schon immer vor" unterscheidbar. Beim Backfill ist die Worklist leer,
      also alles Erstsichtung -> kein Cold-Start-Flood.
    - Genauso verhindert es den Re-Alarm NACH resolve: eine aufgelöste Sitzung
      fällt aus der Worklist, wird also wieder zur Erstsichtung; ohne diese Regel
      würde ein weiterhin gelistetes (in GCS liegendes) Protokoll stündlich neu
      alarmieren, solange der Sitzungstermin jung ist.
    Im Normalbetrieb wird eine neue Sitzung stets erst OHNE Protokoll gesehen
    (-> pending), die Doku-Stufen erscheinen später auf der dann verfolgten
    Sitzung -> Zwei-Stufen-Alarm läuft vollständig über den Übergangs-Pfad.

    `suppress` (ALERT_SUPPRESS) schaltet zusätzlich hart ab (Archiv-Import).
    Reine Funktion, VOR reconcile() aufzurufen (reconcile mutiert `found`).
    """
    if suppress:
        return set()
    entry = state.get(sitzung["source_id"])
    if entry is None:
        return set()
    prior = set(entry["found"])
    return {d for d in found_doktypen if d in set(alarm_doktypen) and d not in prior}


def expire(state: dict, today: str, max_age_days: int = 120):
    """Entfernt Sitzungen, deren Aufnahme länger als max_age_days zurückliegt.

    Rückgabe: Liste der entfernten Keys (deren Protokoll vermutlich nie öffentlich
    wird). Bounded die Worklist -> der Poll-Aufwand bleibt klein.
    """
    expired = [k for k, e in state.items()
               if _days_between(e["added"], today) > max_age_days]
    for k in expired:
        del state[k]
    return expired


# ---------------------------------------------------------------------------
# GCS-Persistenz (dünne Hülle; nicht Teil der reinen Logik-Tests)
# ---------------------------------------------------------------------------
def state_key(slug: str) -> str:
    return f"{slug}/pending_protocols.json"


def load(s3, slug: str) -> dict:
    """Liest die Worklist einer Kommune aus GCS (leer, falls noch keine da)."""
    import s3util
    return s3util.get_json(s3, state_key(slug), default={}) or {}


def save(s3, slug: str, state: dict) -> None:
    """Schreibt die Worklist einer Kommune nach GCS (fehlertolerant)."""
    import json
    import s3util
    try:
        s3util.put_bytes(s3, state_key(slug),
                         json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"),
                         content_type="application/json")
    except Exception as ex:  # Persistenz darf den Lauf nie abbrechen
        print(f"[pending_protocols] WARN save {slug}: {ex!r}", flush=True)
