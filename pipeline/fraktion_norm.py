"""Anzeigeschlüssel einer Fraktionsangabe: EINE Regel für alle Ausgabewege.

Im Personen-Index stehen 784 Schreibweisen (2026-10-07): „CDU", „CDU-Fraktion",
„Christlich Demokratische Union", „List, CDU", „Bündnis 90 / Die Grünen",
„B90/GRÜNE Testhausen" … Der Fraktionsfilter der Mandatsträger-Seite und die
Fraktionsblöcke der Ratsansicht (`raete.py`) brauchen je Partei einen Schlüssel.
Gespeist werden `personen-index.json` (`fraktionen_norm`,
`fraktion_norm_je_kommune`) und `raete.json` (`fraktion_key`) aus dieser Funktion,
das Frontend rechnet nichts nach.

Regeln:
- Eine Partei ergibt ihr kanonisches Label („CDU", „SPD", „Grüne", „FDP",
  „Linke", „AfD", „SSW", „Volt", „BSW", „Freie Wähler", „UWG" …). Die
  Parteiliste kommt aus `person_merge._PARTEIEN`, damit der Merge und die
  Anzeige dieselben Namen kennen; dazu Langformen und SSW, die nur die Anzeige
  braucht (`partei_wurzel` selbst bleibt unverändert, sonst merged der
  Personen-Merge plötzlich anders).
- Fraktionslos/Ohne Fraktionszuordnung/ohne Fraktion ergibt „fraktionslos".
- Gruppen und Bündnisse (zwei Parteien, Partei plus Nicht-Partei hinter einem
  Schrägstrich) bleiben roh: lieber eine eigene Pille als einer Partei
  zugeschlagen, der die Hälfte der Gruppe nicht angehört.
- Alles Übrige (Wählergemeinschaften, Beiräte) bleibt roh, nur ein
  vorangestelltes oder angehängtes Wort „Fraktion" fällt („WGP-Fraktion" →
  „WGP"). Es entsteht kein Name, der nicht in der Quelle steht.
"""
import re

import person_merge

#: Label je Partei-Vorzugsschreibweise aus `person_merge._PARTEIEN`, wo die
#: Anzeige kürzer sein soll.
_LABEL = {"Bündnis 90/Die Grünen": "Grüne", "Die Linke": "Linke"}

#: Parteischlüssel (normalisiert) -> Label. Länger zuerst, damit „die linke"
#: vor „linke" greift.
_SCHLUESSEL = {k: _LABEL.get(v, v) for k, v in person_merge._PARTEIEN.items()
               if v != "parteilos"}
_SCHLUESSEL.update({"ssw": "SSW", "gruene": "Grüne", "gruenen": "Grüne"})
_SCHLUESSEL_SORTIERT = sorted(_SCHLUESSEL, key=len, reverse=True)

#: Langformen, die nur die Anzeige braucht (normalisiert -> Kurzform).
_LANGFORMEN = (
    (r"sozialdemokratische partei deutschlands", "spd"),
    (r"christlich demokratische union(?: deutschlands)?", "cdu"),
    (r"alternative fuer deutschland", "afd"),
    (r"freie demokratische partei", "fdp"),
    (r"freie demokraten", "fdp"),
    (r"suedschleswigscher waehlerverband", "ssw"),
    (r"buendnis sahra wagenknecht", "bsw"),
)

# Alle Bündnis-90-Formen auf ein Wort: „b90/gruene", „buendnis 90/die gruenen",
# „b' 90/die gruenen". Der Schrägstrich darin ist kein Bündnis zweier Parteien.
_GRUENE = re.compile(r"\bb(?:uendnis)?\s*['`´]?\s*90\s*/\s*(?:die\s+)?gruen(?:e|en)?(?![a-z])")
_FRAKTIONSLOS = re.compile(r"fraktionslos|^ohne fraktion")
_GRUPPE = re.compile(r"\bgruppe")
_FRAKTION_VORN = re.compile(r"^fraktion\s+(?=\S)", re.I)
_FRAKTION_HINTEN = re.compile(r"(?<=\S)[\s-]+fraktion$", re.I)
# Listenverbindungen: „/", „&", „+" und „und" trennen Teile, von denen jeder
# eine Partei nennen muss („Wir und die Grünen für Musterdorf" ist keine Grünen-Liste).
_TEILE = re.compile(r"/|&|\+|\bund\b")


def _parteien(segment: str) -> set:
    treffer = set()
    for key in _SCHLUESSEL_SORTIERT:
        muster = r"(?<![a-z])" + re.escape(key) + r"(?![a-z])"
        if re.search(muster, segment):
            treffer.add(_SCHLUESSEL[key])
            segment = re.sub(muster, " ", segment)
    return treffer


def _roh(wert: str) -> str:
    ohne = _FRAKTION_HINTEN.sub("", _FRAKTION_VORN.sub("", wert)).strip()
    return ohne or wert


def schluessel(fraktion):
    """Der Anzeigeschlüssel einer Fraktionsangabe, `None` ohne Angabe."""
    if not fraktion or not str(fraktion).strip():
        return None
    wert = " ".join(str(fraktion).split())
    s = person_merge._norm_frak(wert)
    if _FRAKTIONSLOS.search(s):
        return "fraktionslos"
    if _GRUPPE.search(s):
        return wert
    s = _GRUENE.sub("gruene", s)
    for lang, kurz in _LANGFORMEN:
        s = re.sub(lang, kurz, s)
    gefunden = set()
    teile = _TEILE.split(s)
    for segment in teile:
        p = _parteien(segment)
        if not p:
            # Ein Teil ohne Partei: Bündnis mit einer Wählergemeinschaft oder
            # einer Person, keine Partei-Fraktion.
            return wert if len(teile) > 1 else _roh(wert)
        gefunden |= p
    return next(iter(gefunden)) if len(gefunden) == 1 else wert


def parteien_in(fraktion) -> list:
    """Die Parteien, die eine Fraktionsangabe nennt, in der Reihenfolge ihres
    Auftretens („Gruppe Grüne/Volt" -> ["Grüne", "Volt"]). Anders als
    `schluessel` auch für Gruppen und Bündnisse: die Ratsansicht färbt eine
    Gruppe nach den Parteien ihres Namens (`raete.py`)."""
    if not fraktion or not str(fraktion).strip():
        return []
    s = _GRUENE.sub("gruene", person_merge._norm_frak(" ".join(str(fraktion).split())))
    for lang, kurz in _LANGFORMEN:
        s = re.sub(lang, kurz, s)
    erste = {}
    for key in _SCHLUESSEL_SORTIERT:
        t = re.search(r"(?<![a-z])" + re.escape(key) + r"(?![a-z])", s)
        if t:
            label = _SCHLUESSEL[key]
            erste[label] = min(erste.get(label, t.start()), t.start())
    return sorted(erste, key=erste.get)


def nur_parteien(fraktion) -> bool:
    """Besteht die Angabe nur aus Parteien? Jeder Teil („/", „&", „+", „und")
    muss eine nennen; „GRÜNE/FDP/CDW-Gruppe" hat mit CDW eine Wählerliste,
    deren Mitglieder `parteien_in` nicht sieht."""
    if not fraktion or not str(fraktion).strip():
        return False
    s = _GRUENE.sub("gruene", person_merge._norm_frak(" ".join(str(fraktion).split())))
    for lang, kurz in _LANGFORMEN:
        s = re.sub(lang, kurz, s)
    teile = [t for t in _TEILE.split(s) if t.strip(" -")]
    return bool(teile) and all(_parteien(t) for t in teile)


def liste(fraktionen) -> list:
    """Schlüssel einer Fraktionsliste, dedupliziert in Eingabereihenfolge."""
    out = []
    for f in fraktionen or ():
        k = schluessel(f)
        if k and k not in out:
            out.append(k)
    return out
