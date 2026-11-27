"""Vorfilter des Themen-Abos — reine Funktionen, kein Netz, keine Kosten.

Stufe 1 von 2: entscheidet, welche Dokumente überhaupt einem LLM-Urteil
vorgelegt werden. Bewusst auf Recall getrimmt — ein zu enger Vorfilter verliert
Dokumente lautlos, und genau das ist bei einem Frühwarn-Werkzeug der Fehler, den
niemand bemerkt. Das Aussieben ist Aufgabe des Urteils, nicht dieser Stufe.

Deutsche Komposita sind der kritische Fall: "Grundschule", "Grundschulneubau",
"Ersatzneubau der Grundschule" und "grundschulischen" meinen dasselbe. Deshalb
matcht ein Term als Teilzeichenkette im normalisierten Text, sobald er lang
genug ist (>= KOMPOSITUM_MINLEN); kurze Terme brauchen eine Wortgrenze am
Anfang, sonst würde "rat" in "Beratung", "Vorrat" und "Apparat" anschlagen.
"""

import re
import unicodedata

# Ab dieser Länge darf ein Term mitten in einem Wort sitzen (Komposita-Regel).
KOMPOSITUM_MINLEN = 6

_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}
_NICHT_WORT = re.compile(r"[^a-z0-9]+")


def normalize(text) -> str:
    """Kleinschreibung, Umlaut-Faltung, alles Nicht-Alphanumerische zu einem
    Leerzeichen. Ergebnis ist von Leerzeichen umschlossen, damit ein
    Wortgrenzen-Test ohne Regex auskommt."""
    if not text:
        return " "
    s = str(text).lower()
    for k, v in _UMLAUTE.items():
        s = s.replace(k, v)
    # Restliche Diakritika (é, à) auf den Grundbuchstaben ziehen.
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " " + _NICHT_WORT.sub(" ", s).strip() + " "


def term_trifft(term: str, haystack: str) -> bool:
    """`haystack` muss bereits normalisiert sein (von Leerzeichen umschlossen).

    Lange Terme matchen als Teilzeichenkette (Komposita), kurze nur am
    Wortanfang."""
    t = normalize(term).strip()
    if not t:
        return False
    if len(t) >= KOMPOSITUM_MINLEN:
        return t in haystack
    return (" " + t) in haystack


def ort_trifft(ort: str, haystack: str) -> bool:
    """Wie `term_trifft`, aber für Ortsnamen — und deutlich strenger.

    Ortsnamen sind oft kurz und stecken zufällig in Fremdwörtern. Am echten
    Bestand gemessen: der Ortsteil "Powe" traf "PowerPoint-Präsentation" und
    "powered by cardo map", "Belm" traf "Belmer Bach" und die Adresse eines
    Gutachterbüros in 49191 Belm. Solche Zufallstreffer holten Dokumente
    fremder Kommunen in die Vorschau und verdrängten die echten.

    Kurze Namen brauchen deshalb eine Wortgrenze auf BEIDEN Seiten. Längere
    dürfen vorn gebunden bleiben, damit "Glandorf" auch "Glandorfer" fängt -
    die Ableitungen deutscher Ortsnamen sind zu häufig, um sie zu verlieren.
    """
    o = normalize(ort).strip()
    if not o:
        return False
    if len(o) < 6:
        return f" {o} " in haystack
    return f" {o}" in haystack


def haystack(doc: dict, volltext: str = "") -> str:
    """Durchsuchbarer Text eines Dokuments: Metadaten plus (optional) Volltext."""
    teile = [doc.get("betreff"), doc.get("kommune"), doc.get("stadt"),
             doc.get("vorlagenart"), doc.get("gremium"), doc.get("label"),
             volltext]
    return normalize(" ".join(str(t) for t in teile if t))


def _rahmen_passt(regel: dict, doc: dict) -> bool:
    """Nur die Vorbedingung, die immer stimmt: die Dokumentart.

    Der Ortsbezug steckt bewusst NICHT hier - siehe `ortsbezug_ok`.
    """
    doktypen = regel.get("doktypen") or []
    return not (doktypen and doc.get("doktyp") not in doktypen)


def ortsbezug_ok(regel: dict, doc: dict, hay: str) -> bool:
    """Passt das Dokument örtlich - Portal ODER Ortsname im Text?

    Das ODER ist am echten Bestand teuer erkauft. Ein hart filterndes Portal
    kostete im Goldstandard 13 von 141 Treffern, und zwar nicht zufällig:

    - "Feuerwehrhaus Herringhausen" -> das Modell tippte auf das Portal
      Bramsche, die Dokumente liegen in Bohmte. Herringhausen ist ein
      Ortsteil, und den gibt es im Landkreis mehrfach. Ergebnis: 0 von 6.
    - die Grundschule einer Mitgliedsgemeinde -> die meisten Vorlagen liegen im
      Portal der SAMTGEMEINDE, weil die Schulträgerin ist, nicht die
      Mitgliedsgemeinde. Kein Modell errät diese Zuständigkeit verlässlich,
      und ein Redakteur sollte sie nicht kennen müssen.

    Deshalb genügt eines von beidem: das Dokument liegt im genannten Portal,
    oder der Ortsname kommt im Text vor.

    Und wenn das Modell KEINE Ortsnamen liefert, filtert das geratene Portal
    allein gar nicht mehr. Das ist die Lehre aus einer Messung über fünf Läufe
    je Thema: Bei "Wo sollen im Osnabrücker Land neue Windräder gebaut werden?"
    riet das Modell mal das Portal des Landkreises, mal keines. Mit Portal
    blieben 0 bis 2 Dokumente übrig, ohne Portal 130 bis 147 - drei von fünf
    Regeln fanden überhaupt nichts, und zwar lautlos. Die Vorgänge liegen eben
    in den Gemeinden, nicht beim Landkreis. Ein geratenes Portal darf deshalb
    nichts ausschließen; für die Reihenfolge zählt es weiterhin
    (abo_ranking.GEWICHT_EIGENES_PORTAL).
    """
    orte = regel.get("orte") or []
    if not orte:
        return True
    if doc.get("slug") in (regel.get("slugs") or []):
        return True
    return any(ort_trifft(o, hay) for o in orte)


def _treffer_pro_gruppe(regel: dict, hay: str) -> list:
    return [any(term_trifft(t, hay) for t in gruppe)
            for gruppe in regel.get("any_of") or []]


def matches(regel: dict, doc: dict, volltext: str = "") -> bool:
    """Volle Regel: aus JEDER Begriffsgruppe muss etwas vorkommen.

    Gedacht für den Moment, in dem der Volltext vorliegt."""
    if not _rahmen_passt(regel, doc):
        return False
    hay = haystack(doc, volltext)
    if not ortsbezug_ok(regel, doc, hay):
        return False
    if not all(_treffer_pro_gruppe(regel, hay)):
        return False
    # Ausschlüsse zuletzt: sie stechen jeden Treffer.
    return not any(term_trifft(t, hay) for t in regel.get("not") or [])


def trifft_grob(regel: dict, doc: dict, volltext: str = "") -> bool:
    """Kandidatur-Stufe: das Sachthema muss vorkommen, der Vorgang noch nicht.

    Die erste Begriffsgruppe ist laut Prompt das Sachthema und bleibt zwingend.
    Alle weiteren Gruppen grenzen nur den Vorgang ein (Neubau, Sanierung) und
    werden hier NICHT verlangt.

    Der Grund für beide Hälften dieser Regel, gemessen am echten Bestand:
    - Verlangte man alle Gruppen, verlöre man Betreffzeilen wie "Raumprogramm
      Am Lindenhof; hier: Kostenschätzung" - sie nennen den Vorgang, aber
      nicht die Sache, obwohl das Dokument genau darum geht.
    - Genügte irgendeine Gruppe, kandidierte für ein Schul-Abo jede
      Straßenwidmung, in deren Betreff das Wort "Neubaugebiet" steht.

    Rahmen und Ausschlüsse gelten weiterhin - großzügig heißt nicht wahllos,
    sonst urteilt das teure Modell über den halben Landkreis.
    """
    if not _rahmen_passt(regel, doc):
        return False
    hay = haystack(doc, volltext)
    if any(term_trifft(t, hay) for t in regel.get("not") or []):
        return False
    gruppen = regel.get("any_of") or []
    if not gruppen:
        return True
    return any(term_trifft(t, hay) for t in gruppen[0])
