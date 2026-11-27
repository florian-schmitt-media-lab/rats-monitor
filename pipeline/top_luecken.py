"""Wächter über die TOP-Fälle, für die es bei der Abnahme kein Original gab.

**Warum es das gibt.** Die Soll-Ist-Abnahme der Tagesordnungen (11.08.2026,
`docs/b-recon-tops.md`) konnte die meisten Kommunen am Original
prüfen. Offen blieben Fälle, die es in keiner Quelle gab:

  1. eine **nichtöffentliche** TOP-Zeile der Session-Familie („N"-Badge),
  2. **überhaupt** eine Tagesordnung von regisafe und von ALLRIS classic
     (Landkreis Osnabrück).

Für beide steht der Parser also nur auf einem selbst gebauten Fixture. Ein
Fixture beweist, dass der Code tut, was der Autor erwartet hat — nicht, dass die
Quelle so aussieht.

**Nachtrag 2026-08-12: Fall 2 ist am Original geprüft**, nur eben an einer
VERGANGENEN Sitzung, die der Kalender-Job nie anfasst. ALLRIS lieferte für den
lkos-Kreistag vom 29.06. 56 TOPs (32 davon mit Vorlagen-Link), regisafe für
einen Gemeinderat 45 TOPs. Das Markup passt also. Offen bleibt
genau das, wofür dieser Wächter da ist: dass eine solche Tagesordnung auch im
LIVE-Index landet. Beide Quellen geben sie erst mit der Ladung frei (ein bis
zwei Wochen vorher), im Sommer also gar nicht — s. `docs/kommunen.md`, Abschnitt
„Wann eine Tagesordnung erscheint".

**Was der Wächter tut:** Er sieht bei jedem Kalenderlauf nach, ob inzwischen ein
echter Fall im Index steht, und meldet den ERSTEN je Fall per Mail, mit Kommune,
Gremium, Sitzungstag und Quell-Link. Danach schweigt er zu diesem Fall für immer
(Stand in GCS) — sonst mailte er dreimal täglich dasselbe.

Bewusst KEIN eigener Job und KEIN eigener Deadman: Er hängt an einem Lauf, der
ohnehin dreimal täglich die frischen Daten in der Hand hält, und der Ausfall des
Wächters ist folgenlos (er verzögert eine manuelle Nachprüfung, mehr nicht).
"""

import adapter_session as A
import adapter_regisafe as RG

GEMELDET_KEY = "data/top-luecken-gemeldet.json"

# Je Fall: Beschriftung für die Mail und die Frage, die ihn auslöst.
_LABELS = {
    "nichtoeffentlich_session": "Erste nichtöffentliche TOP-Zeile (Session)",
    "erste_regisafe_tagesordnung": "Erste regisafe-Tagesordnung",
    "erste_allris_tagesordnung": "Erste ALLRIS-Tagesordnung (Landkreis Osnabrück)",
}

# Aus den Registries gelesen, nicht abgeschrieben: eine neue Kommune der
# Familie ist damit automatisch mit im Blick.
_ALLRIS_SLUG = "lkos"


def _hat_nichtoeffentlichen_top(sitzung: dict) -> bool:
    """Trägt die Sitzung eine ausdrücklich nichtöffentliche TOP-Zeile?

    `None` zählt NICHT: es heißt „steht nicht in der Quelle", nicht
    „nichtöffentlich". Ohne diese Unterscheidung meldete der Wächter beim
    ersten Adapter, der das Feld gar nicht füllt.
    """
    return any((t or {}).get("oeffentlich") is False
               for t in sitzung.get("tops") or ())


def _fall(sitzung: dict) -> str:
    """Welchen offenen Fall belegt diese Sitzung — oder keinen?"""
    slug = sitzung.get("slug")
    tops = sitzung.get("tops") or []
    if not tops:
        return ""
    if slug in RG.CITIES:
        return "erste_regisafe_tagesordnung"
    if slug == _ALLRIS_SLUG:
        return "erste_allris_tagesordnung"
    if _hat_nichtoeffentlichen_top(sitzung):
        if slug in A.CITIES:
            return "nichtoeffentlich_session"
    return ""


def offene_faelle(sitzungen) -> dict:
    """Je Fall die ERSTE belegende Sitzung — oder None.

    Die erste genügt: der Wächter soll die Nachprüfung auslösen, nicht eine
    Statistik führen.
    """
    out = {k: None for k in _LABELS}
    for s in sitzungen or ():
        fall = _fall(s or {})
        if fall and out.get(fall) is None:
            out[fall] = s
    return out


def neue_faelle(gefunden: dict, gemeldet: dict) -> set:
    """Fälle, die jetzt belegt sind und noch nie gemeldet wurden."""
    gemeldet = gemeldet or {}
    return {k for k, s in (gefunden or {}).items() if s and k not in gemeldet}


def merke_gemeldet(gemeldet: dict, faelle, tag: str) -> dict:
    """Den Stand fortschreiben, ohne alte Einträge zu verlieren."""
    out = dict(gemeldet or {})
    for k in faelle or ():
        out.setdefault(k, tag)
    return out


def _zeilen(sitzung: dict) -> str:
    return "\n".join(filter(None, [
        f"  Kommune:  {sitzung.get('stadt') or sitzung.get('slug')}",
        f"  Gremium:  {sitzung.get('gremium') or '—'}",
        f"  Sitzung:  {sitzung.get('sitzungsdatum') or '—'}",
        f"  TOPs:     {len(sitzung.get('tops') or [])}",
        f"  Quelle:   {sitzung.get('detail_url')}" if sitzung.get("detail_url") else "",
    ]))


def bericht(gefunden: dict, faelle) -> tuple:
    """(Betreff, Text) für die Meldemail."""
    faelle = [k for k in _LABELS if k in set(faelle or ())]
    kopf = (_LABELS[faelle[0]] if len(faelle) == 1
            else f"{len(faelle)} ungeprüfte TOP-Fälle sind jetzt belegt")
    betreff = f"[Ratsmonitor] {kopf}"
    bloecke = [f"{_LABELS[k]}:\n{_zeilen(gefunden[k])}" for k in faelle]
    text = (
        "Die TOP-Abnahme vom 11.08.2026 konnte diese Fälle nur am Fixture\n"
        "belegen, weil es in keiner Quelle ein Beispiel gab. Jetzt gibt es eins:\n\n"
        + "\n\n".join(bloecke)
        + "\n\nBitte die Sitzungsseite gegen das Original vergleichen und das\n"
          "Ergebnis in docs/b-recon-tops.md nachtragen.\n"
          "Diese Meldung kommt je Fall genau einmal."
    )
    return betreff, text
