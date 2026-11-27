"""Anwesenheits-Heuristik für Namenstreffer im Volltext.

Ein Treffer auf einen Nachnamen ist entweder eine echte inhaltliche Nennung
(„Frau Probst weist darauf hin …") oder nur ein Name in einer
Anwesenheits-/Teilnehmerliste. Für das Personen-Abo entscheidet das über die
Mail: reine Anwesenheitstreffer werden nur im Rückblick gesammelt, nicht
gemeldet. Im Zweifel „inhalt" — eine verschluckte Wortmeldung wiegt schwerer
als eine Mail zu viel.

ACHTUNG — Zwillings-Implementierung: dieselbe Heuristik steht als
`klassifiziereFund`/`teileFunde` in `frontend/lib/fundstellen.ts` (Dossier
„Wo der Name im Volltext auftaucht"). Bei jeder Änderung hier die andere Seite
nachziehen, sonst sortiert der Abo-Dienst anders ein als die Oberfläche.
Wächter ist die geteilte Falldatei `tests/fixtures/fundstellen_faelle.json`:
Sie wird von `test_fundstellen_py.py` UND von `frontend/lib/fundstellen.test.ts`
(describe „Gleichstand mit der Python-Seite") gegen beide Ports geprüft.

Portiert sind bewusst nur `klassifiziere_fund`/`teile_funde` samt Helfern.
`filtereNachKommunen`/`nachnameFuerSuche` bleiben Frontend-only — der
Abo-Dienst hat Kommunen und Nachname schon aus dem Abo-Datensatz.
"""
import re
import unicodedata

# Schlüsselwörter, die eine Anwesenheits-/Teilnehmerliste anzeigen.
LISTEN_WOERTER = (
    "anwesend",
    "anwesende",
    "anwesenheit",
    "entschuldigt",
    "teilnehmer",
    "es fehlen",
)

# Rollen- und Funktionsbezeichnungen, die es PRAKTISCH NUR in Sitzungslisten
# gibt. Sie schließen die Lücke, die reine Zeichen-Statistik offen lässt:
# „Karin Weber Ortsratsmitglied SPD Lukas Brandt Ortsratsmitglied Grüne"
# ist ohne jedes Komma und ohne Schlüsselwort wie „anwesend"
# gebaut, blieb damit unter der Schwelle und landete fälschlich bei „inhalt".

# Bewusst NICHT dabei: „bürgermeister", „verwaltung", „vorsitzende" — die
# stehen genauso in Fließtext („der Bürgermeister berichtet …").
ROLLEN_WOERTER = (
    "ortsratsmitglied",
    "ratsmitglied",
    "ratsmitglieder",
    "ausschussmitglied",
    "ausschussmitglieder",
    "kreistagsmitglied",
    "schriftführer",
    "protokollführer",
    "sitzungsleitung",
    "stimmberechtigt",
    "gast/gäste",
    "abwesend",
    "vertretung für",
)

# Indiz für einen echten Satz statt einer Aufzählung. Kurze finite Verben stehen
# als Liste; alles Weitere fängt eine Endungs-Regel: deutsche Substantive sind
# großgeschrieben, ein KLEIN geschriebenes Wort auf -t/-te/-ten ist deshalb fast
# immer eine Verbform („berichtet", „bemängelt", „erklärte"). In einer
# Namensliste kommen kleingeschriebene Wörter praktisch nur als Namenszusatz vor
# („Meyer zu Altenhof") und sind dafür zu kurz.
VERB_LISTE = frozenset({
    "ist", "sind", "war", "waren", "wird", "werden", "wurde", "wurden",
    "hat", "haben", "hatte", "kann", "könne", "können", "soll", "sollen",
    "muss", "müsse", "müssen", "sei", "seien", "gibt", "gab", "bleibt",
    "weist", "schlägt", "nimmt", "sagt", "regt", "greift", "trägt", "hält",
    "sieht", "gilt", "spricht", "beschließt", "verweist", "heißt",
})

# Kleingeschriebene Wörter auf -t/-te/-ten, die keine Verben sind.
KEINE_VERBEN = frozenset({
    "nicht", "jetzt", "zuletzt", "insgesamt", "gesamt", "bereit", "direkt",
    "exakt", "konkret", "sofort", "damit", "somit", "seit", "statt", "erste",
    "beste", "letzte", "gute", "heute", "ehemalige", "weitere", "meiste",
})

_VERB_ENDUNG = re.compile(r"[a-zäöüß]{4,}(t|te|ten)")


def _ist_wortzeichen(zeichen: str) -> bool:
    """Buchstabe oder kombinierendes Zeichen — das Python-Gegenstück zu \\p{L}\\p{M}."""
    return unicodedata.category(zeichen)[0] in ("L", "M")


def _woerter(text: str) -> list:
    """Zerlegt den Text an allem, was kein Wortzeichen ist."""
    teile, aktuell = [], []
    for zeichen in text:
        if _ist_wortzeichen(zeichen):
            aktuell.append(zeichen)
        elif aktuell:
            teile.append("".join(aktuell))
            aktuell = []
    if aktuell:
        teile.append("".join(aktuell))
    return teile


def _hat_satz_indiz(text: str) -> bool:
    """ACHTUNG: braucht den Text in ORIGINAL-Schreibung.

    Die Endungs-Regel lebt davon, dass Substantive großgeschrieben sind — auf
    kleingeschriebenem Text hielte sie jeden Namen auf -t („Probst") für ein
    Verb.
    """
    for wort in _woerter(text):
        if wort.lower() in VERB_LISTE:
            return True
        if _VERB_ENDUNG.fullmatch(wort) and wort not in KEINE_VERBEN:
            return True
    return False


# Unter dieser Wortzahl ist die Dichte nicht aussagekräftig (ein Zwei-Wort-
# Fragment ist kein Beleg für eine Liste).
MIN_WOERTER = 5
DICHTE_HOCH = 0.6
DICHTE_SEHR_HOCH = 0.85


def _beginnt_gross(wort: str) -> bool:
    """Erster Buchstabe des Wortes ist ein Großbuchstabe (\\p{Lu})."""
    for zeichen in wort:
        kategorie = unicodedata.category(zeichen)
        if kategorie[0] == "L":
            return kategorie == "Lu"
    return False


def _namensdichte_punkte(text: str) -> int:
    """Punkte für „sieht aus wie eine Namensliste".

    Viele großgeschriebene Wörter, wenig Kleingeschriebenes. Kommas verstärken
    das Signal, weil eine Aufzählung die Namen typischerweise trennt.
    """
    woerter = [w for w in text.split()
               if any(unicodedata.category(z)[0] == "L" for z in w)]
    if len(woerter) < MIN_WOERTER:
        return 0
    anteil = sum(1 for w in woerter if _beginnt_gross(w)) / len(woerter)
    kommas = text.count(",")
    if anteil >= DICHTE_HOCH and kommas >= 2:
        return 2
    if anteil >= DICHTE_SEHR_HOCH:
        return 2
    if anteil >= DICHTE_HOCH:
        return 1
    return 0


def _bereinige(snippet: str) -> str:
    """Marker-Steuerzeichen und Auslassungspunkte raus.

    Der Such-Service klammert den Treffer in \\x01/\\x02 und setzt an den
    Schnittkanten „…". Beides gehört nicht zum Text und würde beim Zählen der
    Wörter mitlaufen — die Auslassungspunkte kleben sonst zwei Namen zu einem
    Wort zusammen.
    """
    ohne_marker = snippet.replace("\x01", "").replace("\x02", "")
    return ohne_marker.replace("…", " ").strip()


# Der Such-Service schneidet seine Snippets mit 12 Token Breite (snippet(...,12)) —
# ein Fenster von 6 Wörtern je Seite entspricht dieser Größenordnung.
FENSTER = 6


def _fenster(text: str, nachname: str) -> str:
    """Der Text UM den Namen herum.

    Entscheidend ist die nächste Umgebung: In einem Protokoll folgt auf die
    Anwesenheitsliste sofort der Fließtext, und dessen Verben dürfen den Namen
    in der Liste nicht zur inhaltlichen Nennung machen. Ohne Fundstelle bleibt
    der ganze Text stehen.
    """
    name = nachname.strip().lower()
    if not name:
        return text
    woerter = text.split()
    for i, wort in enumerate(woerter):
        if name in wort.lower():
            return " ".join(woerter[max(0, i - FENSTER):i + FENSTER + 1])
    return text


def klassifiziere_fund(snippet: str, nachname: str) -> str:
    """Sagt für ein Treffer-Snippet 'inhalt' oder 'anwesenheit'."""
    roh = _fenster(_bereinige(snippet), nachname)
    text = roh.lower()
    punkte = 0
    if any(w in text for w in LISTEN_WOERTER):
        punkte += 2
    if any(w in text for w in ROLLEN_WOERTER):
        punkte += 2
    if _hat_satz_indiz(roh):
        punkte -= 2
    punkte += _namensdichte_punkte(roh)
    return "anwesenheit" if punkte >= 2 else "inhalt"


def teile_funde(treffer: list, nachname: str) -> tuple:
    """Teilt die Treffer in (inhalt, anwesenheit).

    Die Treffer sind die Dicts des Such-Service (`list[dict]`); das Snippet
    steht in `snip` und darf fehlen.
    Rückgabe ist bewusst ein Paar in der Lesereihenfolge der Oberfläche
    (Inhalt zuerst, Anwesenheit im eingeklappten Bereich). Die
    Relevanz-Sortierung des Dienstes bleibt in beiden Listen erhalten.
    """
    inhalt, anwesenheit = [], []
    for t in treffer:
        art = klassifiziere_fund(t.get("snip") or "", nachname)
        (anwesenheit if art == "anwesenheit" else inhalt).append(t)
    return inhalt, anwesenheit
