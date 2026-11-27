"""Gremiumsnamen zuordnen: Python-Port von `frontend/lib/gremien.ts`.

Die Gremiumseite im Browser ordnet eine Sitzung über `matchGremium` einem
Gremium aus `data/gremien.json` zu. Der Gremien-Abo-Lauf muss GENAU dieselbe
Zuordnung treffen: abonniert wird, was die Redakteurin auf der Seite sieht,
und eine zweite, leicht andere Regel in Python schickte ihr Mails zu den
Sitzungen eines anderen Gremiums (oder verschwiege die eigenen).

Deshalb ist dieses Modul ein Port und keine Neuschöpfung, und die Golden-
Fixture `tests/fixtures/gremien-namen.json` wird aus der TypeScript-Fassung
ERZEUGT (nicht abgeschrieben). Wer eine Regel in `gremien.ts` ändert, erzeugt
die Fixture neu, und pytest wie vitest müssen grün bleiben.

Bewusst NICHT verwendet: `beratungstermine.gremium_key`. Das ist eine andere
Normalform für einen anderen Zweck (Termin-Join der Pipeline) und weicht ab.

Die Regel des ganzen Projekts gilt auch hier: bei Mehrdeutigkeit KEIN
Treffer. Eine falsche Zuordnung ist schlimmer als keine, sie sieht richtig aus.
"""
import re

_UND = re.compile(r"\s+&\s+")
_LEER = re.compile(r"\s+")
_ZAEHLER = re.compile(r",?\s+\d{1,2}/\d{4}\Z")
_KLAMMER = re.compile(r"\s*\([^)]*\)\Z")
_PRAEFIX_ARTIKEL = re.compile(r"^\s*sitzung\s+(?:des|der)\s+", re.IGNORECASE)
_PRAEFIX = re.compile(r"^\s*sitzung\s+", re.IGNORECASE)
_TRAEGER = re.compile(r"^(\S+) (?:der|des) (.*)\Z")


def normalize(name) -> str:
    """Zwilling von `normalizeGremiumName`: klein, ein alleinstehendes „&"
    fällt weg, Leerraum zusammengezogen und getrimmt."""
    s = str(name or "").lower()
    s = _UND.sub(" ", s)
    return _LEER.sub(" ", s).strip()


def _ohne_genitiv(text: str) -> list:
    """Je Wort auf -es/-s eine gekürzte Form (Zwilling von `ohneGenitiv`)."""
    formen = []
    woerter = text.split(" ")
    for i, w in enumerate(woerter):
        for endung in ("es", "s"):
            if not w.endswith(endung) or len(w) - len(endung) < 3:
                continue
            variante = list(woerter)
            variante[i] = w[: -len(endung)]
            formen.append(" ".join(variante))
    return formen


def kandidaten(name) -> list:
    """Schreibweisen desselben Gremiums, in der Reihenfolge des Frontends
    (Zwilling von `gremiumKandidaten`). Der erste ist immer der unveränderte
    Name; jede Regel greift nur als Rückfall."""
    name = str(name or "")
    out = []

    def merke(n):
        k = normalize(n)
        if k and k not in out:
            out.append(k)

    merke(name)
    ohne_zaehler = _ZAEHLER.sub("", name, count=1)
    if ohne_zaehler != name:
        merke(ohne_zaehler)
    ohne_klammer = _KLAMMER.sub("", ohne_zaehler, count=1)
    if ohne_klammer != ohne_zaehler:
        merke(ohne_klammer)
    ohne_praefix = _PRAEFIX.sub("", _PRAEFIX_ARTIKEL.sub("", ohne_klammer, count=1),
                                count=1)
    if ohne_praefix == ohne_klammer:
        return out
    merke(ohne_praefix)
    for form in _ohne_genitiv(ohne_praefix):
        merke(form)
    for form in [ohne_praefix, *_ohne_genitiv(ohne_praefix)]:
        m = _TRAEGER.match(form)
        if not m:
            continue
        amt, traeger = m.group(1), m.group(2)
        for t in [traeger, *_ohne_genitiv(traeger)]:
            merke(f"{t} - {amt}")
            merke(f"{amt} {t}")
    return out


def baue_lookup(gremien) -> dict:
    """Normalisierter Name -> LISTE der Gremien (Zwilling von
    `buildGremiumLookup`). Eine Liste, weil ein Amtsportal denselben Namen in
    mehreren Gemeinden führt; entschieden wird erst in `waehle`."""
    lookup = {}
    for g in gremien or ():
        lookup.setdefault(normalize((g or {}).get("name")), []).append(g)
    return lookup


def gleiche_kommune(a, b) -> bool:
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def _besetzt_zuerst(liste: list) -> dict:
    return next((g for g in liste if (g.get("mitglieder") or [])), liste[0])


def waehle(liste, kommune=None):
    """Welches der gleichnamigen Gremien ist gemeint? None = keines sicher
    (Zwilling von `waehleGremium`)."""
    liste = list(liste or ())
    if not liste:
        return None
    if len(liste) == 1:
        g = liste[0]
        if g.get("kommune") and kommune and not gleiche_kommune(g["kommune"], kommune):
            return None
        return g
    mit_kommune = [g for g in liste if g.get("kommune")]
    if not mit_kommune:
        return _besetzt_zuerst(liste)
    if not kommune:
        return None
    treffer = [g for g in mit_kommune if gleiche_kommune(g["kommune"], kommune)]
    return _besetzt_zuerst(treffer) if treffer else None


def match(lookup: dict, name, kommune=None):
    """Das Gremium zu einem Freitext-Namen (Zwilling von `matchGremium`)."""
    if not name:
        return None
    for k in kandidaten(name):
        treffer = waehle(lookup.get(k) or [], kommune)
        if treffer:
            return treffer
    return None
