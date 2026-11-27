"""Reihenfolge der Kandidaten — welche 60 werden geurteilt, wenn 750 anstehen?

Nach der großzügigen Kandidatur bleiben bei breiten Themen ("Ganztagsanspruch
für Grundschüler") mehrere hundert Dokumente übrig, von denen nur ein Bruchteil
wirklich passt. Alle zu beurteilen ist teuer und obendrein schädlich: Bei 750
Urteilen erzeugt selbst eine sehr gute Fehlerquote von 3 Prozent rund 20
Fehltreffer - genug, um dem Redakteur das Abo zu verleiden.

Also wird sortiert und gedeckelt. Der Score ist bewusst simpel und
deterministisch (keine Modellkosten, in Tests nachvollziehbar). Er misst, wie
zentral das Thema für das Dokument ist, statt nur ob es vorkommt:

- Ein Begriff in der BETREFFZEILE wiegt schwer. Betreffzeilen sind kurz und
  benennen den Gegenstand; ein Thema, das dort steht, ist das Thema des
  Dokuments.
- Ein ORTSNAME im Betreff wiegt ebenfalls schwer - er unterscheidet das eigene
  Vorhaben vom gleichnamigen in der Nachbargemeinde.
- Im Volltext zählt die DICHTE, nicht die absolute Zahl: ein 80-seitiges
  Protokoll nennt "Grundschule" beiläufig öfter als eine dreiseitige Vorlage,
  die von nichts anderem handelt.
- Erfüllt das Dokument die VOLLE Regel (alle Begriffsgruppen), ist das ein
  starkes Signal - der Redakteur hat den Vorgang ja mit eingegrenzt.
"""

import abo_regel

GEWICHT_BETREFF = 10.0
GEWICHT_ORT_BETREFF = 6.0
# Liegt das Dokument im gesuchten Portal, ist es fast immer relevanter als ein
# gleich betiteltes aus einer fremden Kommune. Ohne dieses Gewicht verdrängten
# Fremd-Dokumente mit zwei Themenbegriffen im Betreff die echten: bei "Neues
# Baugebiet in Belm" fielen ausgerechnet die beiden passenden Belmer Vorlagen
# auf Rang 9 und 13 und damit hinter den Deckel.
GEWICHT_EIGENES_PORTAL = 12.0
GEWICHT_DICHTE = 4.0
GEWICHT_VOLLE_REGEL = 5.0
DICHTE_DECKEL = 3.0


def _treffer_zahl(terme, hay: str) -> int:
    return sum(1 for t in terme if abo_regel.term_trifft(t, hay))


def _dichte(terme, volltext_hay: str) -> float:
    """Nennungen je 1000 Zeichen, gedeckelt."""
    if not volltext_hay.strip():
        return 0.0
    treffer = sum(volltext_hay.count(abo_regel.normalize(t).strip())
                  for t in terme)
    pro_tausend = treffer / max(1.0, len(volltext_hay) / 1000.0)
    return min(pro_tausend, DICHTE_DECKEL)


def score(regel: dict, kandidat: dict, volltext: str = "") -> float:
    """Je höher, desto eher gehört das Dokument wirklich zum Thema."""
    gruppen = regel.get("any_of") or []
    thema_terme = list(gruppen[0]) if gruppen else []
    betreff_hay = abo_regel.normalize(kandidat.get("betreff"))
    voll_hay = abo_regel.haystack(kandidat, volltext)

    punkte = GEWICHT_BETREFF * _treffer_zahl(thema_terme, betreff_hay)
    punkte += GEWICHT_ORT_BETREFF * sum(
        1 for o in regel.get("orte") or []
        if abo_regel.ort_trifft(o, betreff_hay))
    if kandidat.get("slug") in (regel.get("slugs") or []):
        punkte += GEWICHT_EIGENES_PORTAL
    punkte += GEWICHT_DICHTE * _dichte(thema_terme, voll_hay)
    if len(gruppen) > 1 and abo_regel.matches(regel, kandidat, volltext):
        punkte += GEWICHT_VOLLE_REGEL
    return punkte


def vorsortiere(regel: dict, kandidaten: list) -> list:
    """Reihenfolge OHNE Volltext — für den Deckel, bevor Volltexte geladen werden.

    Es gibt ein Henne-Ei-Problem: Die gute Sortierung braucht den Volltext, aber
    bei 900 Kandidaten will man nicht 900 Volltexte holen. Vorher wurde deshalb
    nach Datum gedeckelt, und das ist falsch: Am echten Bestand fiel dabei ein
    Dokument heraus, das die Vorschau hätte melden müssen (die Ganztagsschul-
    Vorlage der Grundschule Glandorf), nur weil es älter war als 400 andere
    Kandidaten. Ein Deckel darf das Unwichtigste abschneiden, nicht das Älteste.

    Diese Vorstufe bewertet, was ohne Volltext bekannt ist: Begriffe und
    Ortsnamen im Betreff. Das genügt, um offensichtlich Unbeteiligtes nach
    hinten zu schieben; die Feinsortierung macht danach `sortiere`.
    """
    punkte = {k["id"]: score(regel, k) for k in kandidaten}
    nach_datum = sorted(kandidaten, key=lambda k: str(k.get("datum") or ""),
                        reverse=True)
    return sorted(nach_datum, key=lambda k: -punkte[k["id"]])


def sortiere(regel: dict, kandidaten: list, volltexte: dict) -> list:
    """Kandidaten nach Relevanz, bei Gleichstand das Neuere zuerst.

    Zwei stabile Durchgänge statt eines zusammengesetzten Schlüssels: Datum
    ist ein String und lässt sich nicht negieren, und der Score soll nur
    einmal je Dokument berechnet werden (er liest den Volltext).
    """
    punkte = {k["id"]: score(regel, k, volltexte.get(k["id"], ""))
              for k in kandidaten}
    nach_datum = sorted(kandidaten, key=lambda k: str(k.get("datum") or ""),
                        reverse=True)
    return sorted(nach_datum, key=lambda k: -punkte[k["id"]])
