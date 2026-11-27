"""Taxonomie, Prompt und Schema für den Beschluss-Status einer Vorlage.

Zwilling zu `summary_prompt.py`: dort die Prompts der Kurzzusammenfassung, hier
die des Status-Klassifikators. Reine Daten und reine Funktionen, kein I/O.

Zwei Quellen, eine Taxonomie:
  * der Protokollauszug (belastbar, kennt das Abstimmungsverhältnis) — dafür
    der LLM-Klassifikator weiter unten;
  * das Ergebnis-Label der Beratungsfolge (`beratungen[].beschluss`, nur bei
    ALLRIS gefüllt) — dafür die deterministische Tabelle
    `LABEL_ZU_ERGEBNIS`, die KEINEN Modellaufruf braucht.
Beide münden in dieselben Werte, damit der Filter im Explorer eine einzige
Bedeutung hat.
"""

import hashlib
import re

import summary_prompt

# Ein Bump erzwingt die Neu-Klassifikation des gesamten Bestands (er geht in den
# Fingerprint ein). Das ist eine bewusste Kosten-Entscheidung — nur anfassen,
# wenn sich Prompt, Schema oder Taxonomie inhaltlich ändern.
SCHEMA_VERSION = "bs2"

# Für welche Vorlagenarten überhaupt ein Status erhoben wird. Bewusst nur die
# entscheidungsfähigen Arten: eine Mitteilungsvorlage oder eine Anfrage wird
# nicht beschlossen, sie würde die rund 2.500 übrigen Vorlagen als „offen"
# einreihen und die Facette wertlos machen.
#
# Gebunden an `summary_prompt.PROTOKOLL_INDEX_ARTEN` — dieselbe Frage („trägt
# dieses Papier eine Entscheidung?"), und aus genau dessen Fundstellen entsteht
# der Status. Bis v7 hing die Menge an `summary_prompt.PROMPTS`; seit dort auch
# Anfrage und Mitteilungsvorlage einen Prompt haben, wäre das die stille
# Ausweitung gewesen, die dieser Kommentar seit jeher ausschließt.
STATUS_ARTEN = frozenset(summary_prompt.PROTOKOLL_INDEX_ARTEN)

# --- Taxonomie -------------------------------------------------------------
# Maschinenwerte in ASCII (wie der Doktyp `beschlussuebersicht`); die Anzeige-
# Beschriftungen mit Umlauten leben im Frontend.
#
# `empfohlen` ist ein eigener Wert und wird NICHT mit `angenommen` verschmolzen:
# eine Vorberatung im Fachausschuss ist keine Entscheidung, und genau diese
# Unterscheidung („einstimmig empfohlen" vs. „einstimmig angenommen") war der
# Ausgangspunkt des Features. Weil immer nur die JÜNGSTE Station zählt, wird aus
# `empfohlen` von selbst `angenommen`, sobald das Ratsprotokoll eintrifft.
#
# `unklar` heißt „behandelt, aber kein lesbares Ergebnis" — der ehrliche Ausgang
# für einen Auszug ohne dokumentierte Entscheidung. Er ist im Filter nicht von
# „Protokoll noch nicht veröffentlicht" zu unterscheiden (für die Redaktion ist
# beides dieselbe Auskunft: wir wissen es nicht), im Artefakt dagegen schon.
ERGEBNISSE = ("angenommen", "abgelehnt", "empfohlen", "vertagt",
              "zurueckgezogen", "kenntnisnahme", "verwiesen", "unklar")

MEHRHEITEN = ("einstimmig", "mehrheitlich", "unklar")

# --- Deterministische Quelle: das Ergebnis-Label der Beratungsfolge ----------
# Zuordnung der Allowlist aus `summary_prompt.ERGEBNIS_LABELS` auf die Werte
# oben. Die Allowlist dort bleibt die eine Wahrheit darüber, WAS als Ergebnis
# zählt; hier steht nur, wie es heißt. Ein Kopplungstest hält beide zusammen.
#
# „ohne empfehlung" ist mit Absicht `unklar` und nicht `empfohlen`: das Gremium
# hat die Vorlage beraten und ausdrücklich KEINE Empfehlung ausgesprochen.
LABEL_ZU_ERGEBNIS = {
    "ungeändert beschlossen": "angenommen",
    "geändert beschlossen": "angenommen",
    "abgelehnt": "abgelehnt",
    "zur kenntnis genommen": "kenntnisnahme",
    "ungeänderte empfehlung": "empfohlen",
    "geänderte empfehlung": "empfohlen",
    "ohne empfehlung": "unklar",
    "an verwaltung zurück verwiesen": "verwiesen",
    "vertagt": "vertagt",
    "zurückgestellt": "vertagt",
    "zurückgezogen": "zurueckgezogen",
}


def aus_label(beschluss) -> str:
    """Ergebnis-Wert zu einem Label der Beratungsfolge, oder None.

    Whitespace-normalisiert und casefold verglichen, deckungsgleich mit
    `summary_prompt._ist_ergebnis` — sonst entschiede die Schreibweise der
    Quelle darüber, ob ein Label zählt."""
    return LABEL_ZU_ERGEBNIS.get(" ".join(str(beschluss or "").split()).casefold())


# --- Prüfung der Modellantwort ---------------------------------------------
# Höchstlänge des Belegs. Er soll der tragende Satz sein (Beschlusssatz oder
# Abstimmungsblock), nicht der halbe Auszug.
MAX_BELEG = 250

UNBEURTEILT = {"ergebnis": "unklar", "mehrheit": "unklar", "beleg": ""}


# Weiches Trennzeichen: damit trennen Protokoll-PDFs am Zeilenende, und die
# Extraktion setzt oft eine Leerstelle dahinter („Ober<U+00AD> bürgermeisterin").
_WEICHER_TRENNER = "\u00ad"
_TRENNHILFE = re.compile(_WEICHER_TRENNER + "\\s*")


def _geplaettet(text) -> str:
    """Whitespace-normalisiert, ohne Trennzeichen, casefold.

    Die Sidecars sind bereits geplättet, die Modellantwort ist es nicht
    zwangsläufig; ohne diese Normalisierung scheiterte ein wörtlich richtiges
    Zitat schon an einem einzelnen Zeilenumbruch. Das Trennzeichen fällt
    zusätzlich heraus, falls das Modell es mitzitiert hat."""
    return " ".join(str(text or "").split()).replace(
        _WEICHER_TRENNER, "").casefold()


def _vergleichsformen(auszug: str) -> tuple:
    """Die zwei Lesarten einer PDF-Trennstelle, gegen die ein Beleg zählt.

    Das Trennzeichen ist UNSICHTBAR: das Modell bekommt „ange<U+00AD> nommen"
    und liest daraus je nach Tokenisierung „angenommen" ODER „ange nommen".
    Welche der beiden es zitiert, ist nicht vorhersagbar, und beide zitieren
    dieselbe Stelle korrekt. Eine einzige Vergleichsform repariert deshalb nur
    die Hälfte der Fälle.

    Warum das zählt: die Substring-Prüfung verwarf daran nicht eine
    Halluzination, sondern ein korrektes Urteil, und `unklar` gilt als
    klassifiziert — die Vorlage wird nie erneut versucht und fehlt dauerhaft im
    Explorer-Filter. Gemessen am Bestand vom 2026-09-16: 17 der 132
    `unklar`-Fälle mit Abstimmungszeile tragen U+00AD genau in dieser Zeile.

    Das Ventil bleibt scharf. Flexibel ist allein die Trennstelle; jedes Wort
    muss weiter wörtlich dastehen, und ein erfundener Beleg fällt in beiden
    Formen durch."""
    flach = " ".join(str(auszug or "").split())
    return (_TRENNHILFE.sub("", flach).casefold(),
            flach.replace(_WEICHER_TRENNER, "").casefold())


def ist_woertlich(zitat, text: str) -> bool:
    """Steht `zitat` wörtlich in `text`? Whitespace-geplättet, casefold, beide
    Lesarten der weichen Trennstelle (s. `_vergleichsformen`). Ein leeres Zitat
    steht nirgends. Auch das Personen-Abo prüft seine Belege hierüber
    (abo_wortmeldung.pruefe_antwort)."""
    beleg = _geplaettet(zitat)
    return bool(beleg) and any(beleg in form for form in _vergleichsformen(text))


def pruefe_antwort(antwort, auszug: str) -> dict:
    """Die Modellantwort, misstrauisch normalisiert. Nie None.

    Drei Ventile gegen falsche Zuversicht, in dieser Reihenfolge:

    1. **Unbekannte Werte fallen auf `unklar`.** Beim OpenAI-Backend schließt
       das strict-Schema sie aus, beim Claude-CLI ist das Schema nur eine
       Textanweisung — dort ist die Prüfung die einzige Sperre.
    2. **Der Beleg muss WÖRTLICH im Auszug stehen.** Steht er das nicht, hat das
       Modell zitiert, was es lesen wollte, statt was dasteht — dann ist auch
       sein Ergebnis nichts wert und die ganze Antwort wird zu `unklar`. Ein
       selbstberichteter Konfidenzwert wäre schwächer: Modelle sind schlecht
       kalibriert, ein Substring ist nachprüfbar.
       Das ist ein Schutz gegen HALLUZINATION, nicht gegen die Quelle: wer den
       Protokolltext schreibt, schreibt auch den Heuhaufen, gegen den geprüft
       wird. Ein präpariertes Protokoll kann also weiter eine falsche
       Klassifikation erzeugen — es kann nur keine Felder erfinden, keine URL
       setzen und nichts behaupten, was nicht wörtlich im Protokoll steht.
    3. **Ohne Ergebnis keine Mehrheit.** „unklar" + „einstimmig" wäre ein
       Widerspruch, der im Filter als belastbare Aussage erschiene.
    """
    antwort = antwort if isinstance(antwort, dict) else {}
    ergebnis = str(antwort.get("ergebnis") or "").strip()
    if ergebnis not in ERGEBNISSE or ergebnis == "unklar":
        return dict(UNBEURTEILT)

    beleg = " ".join(str(antwort.get("beleg") or "").split())[:MAX_BELEG]
    if not ist_woertlich(beleg, auszug):
        return dict(UNBEURTEILT)

    mehrheit = str(antwort.get("mehrheit") or "").strip()
    if mehrheit not in MEHRHEITEN:
        mehrheit = "unklar"
    return {"ergebnis": ergebnis, "mehrheit": mehrheit, "beleg": beleg}


# --- Wiedererkennung -------------------------------------------------------

def fingerprint(rec: dict, fundstellen: list) -> str:
    """Kurzform des Beratungsstands, mit dem der letzte Lauf gearbeitet hat.

    Bewusst KEINE eigene Ableitung, sondern `summary_prompt.ergebnis_finger-
    print` plus die Schema-Version. Zwei Gründe: die Regel „was ist überhaupt
    ein Ergebnis" darf nicht in zwei Fassungen leben (sie liefe beim nächsten
    neuen RIS-Dialekt auseinander), und der publizierte Status hängt an beiden
    Stufen — an den Protokollauszügen UND an den Ergebnis-Labels.

    Preis: eine zusätzliche Station lässt neu klassifizieren, auch wenn die
    jüngste Fundstelle dieselbe blieb. Das ist bei Nano-Preisen der günstigere
    Fehler als ein zweiter, driftender Fingerprint — nicht „optimieren".

    Leer = kein belegtes Ergebnis; für diese Vorlage wird nichts gespeichert,
    ihren Zustand („noch nicht beraten" bzw. „beraten, Ergebnis offen") leitet
    das Frontend aus den Sitzungsterminen ab.
    """
    basis = summary_prompt.ergebnis_fingerprint(rec, fundstellen)
    if not basis:
        return ""
    return hashlib.sha1(f"{SCHEMA_VERSION}|{basis}".encode("utf-8")).hexdigest()[:16]


# --- Modell-Input ----------------------------------------------------------

SYSTEM_PROMPT = """\
Du wertest einen Auszug aus dem Protokoll einer kommunalen Rats- oder \
Ausschusssitzung aus. Der Auszug betrifft genau EINE Vorlage. Bestimme, wie die \
Beratung dieser Vorlage ausging.

Regeln:
- Es zählt allein, was das Gremium laut Auszug mit der Vorlage GEMACHT hat.
- Ein abgedruckter Beschlussvorschlag ist NICHT das Ergebnis. Protokolle drucken \
den Vorschlag der Verwaltung wörtlich ab, BEVOR sie die Beratung festhalten. \
Lies bis zum Ende des Auszugs.
- "empfohlen" ist der Fall, in dem das Gremium nicht abschließend entscheidet, \
sondern einem anderen Gremium eine Empfehlung gibt (Vorberatung im Fachausschuss, \
Ortsrat). Das ist KEINE Annahme.
- "angenommen" auch bei geänderter Fassung. "verwiesen" = an die Verwaltung oder \
ein anderes Gremium zurück- bzw. weiterverwiesen. "kenntnisnahme" = nur zur \
Kenntnis genommen, keine Abstimmung in der Sache. "vertagt" deckt auch \
zurückgestellt ab.
- Steht kein Ergebnis im Auszug, antworte "unklar". Rate nie.

mehrheit:
- "einstimmig" nur, wenn das Protokoll es so nennt oder null Gegenstimmen \
ausweist. Enthaltungen sind keine Gegenstimmen: "einstimmig bei 2 Enthaltungen" \
ist einstimmig.
- "mehrheitlich" bei Gegenstimmen oder wenn das Protokoll es so nennt. Ein \
Stimmenblock wie "Ja-Stimmen: 9 Nein-Stimmen: 4" ist mehrheitlich.
- sonst "unklar". Nennt das Protokoll nur den Beschluss ohne Abstimmung, ist die \
Mehrheit "unklar" - das ist der Normalfall und kein Fehler.

beleg:
- EIN zusammenhängender Ausschnitt aus dem Auszug, Zeichen für Zeichen \
abgeschrieben - in der Regel der Abstimmungsblock oder der Satz, mit dem das \
Gremium beschliesst. Höchstens 250 Zeichen.
- Der Ausschnitt muss AM STÜCK im Auszug stehen. Verboten sind Auslassungen \
jeder Art ("...", "[...]", "…"), das Zusammensetzen entfernter Stellen, \
Umformulieren, Kürzen innerhalb des Satzes und jede Ergänzung.
- Ist der tragende Satz länger als 250 Zeichen, nimm seinen ANFANG, nicht eine \
gekürzte Fassung.
- Das Zitat wird maschinell gegen den Auszug geprüft. Stimmt es nicht Zeichen \
für Zeichen, wird deine gesamte Antwort verworfen und die Vorlage gilt als \
unbeurteilt - auch wenn dein Ergebnis richtig war.
- NUR bei "unklar" bleibt der Beleg leer. Bei jedem anderen Ergebnis ist ein \
leerer Beleg dasselbe wie ein falscher: die Antwort wird verworfen.
"""


SCHEMA = {
    "name": "beschluss_status",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "ergebnis": {"type": "string", "enum": list(ERGEBNISSE)},
            "mehrheit": {"type": "string", "enum": list(MEHRHEITEN)},
            "beleg": {"type": "string"},
        },
        "required": ["ergebnis", "mehrheit", "beleg"],
        "additionalProperties": False,
    },
}


def build_user_input(rec: dict, fundstelle: dict) -> str:
    """Kopfzeile plus der eine Protokollauszug der jüngsten Station.

    Der Betreff steht mit im Kopf, damit das Modell merkt, wenn der Auszug von
    einer anderen Vorlage handelt — die Segmentierung im `protokollauszug` ist
    treffsicher, aber nicht unfehlbar (bekannter Rest-Defekt: eine im Fliesstext
    erwähnte TOP-Marke schneidet zu früh)."""
    kopf = (f"Vorlage {rec.get('vorlagennummer') or '?'} — "
            f"{rec.get('betreff') or ''}\n"
            f"Station: {fundstelle.get('gremium') or '?'}, "
            f"{fundstelle.get('sitzungsdatum') or '?'}\n")
    return (f"{kopf}\n=== PROTOKOLLAUSZUG START ===\n"
            f"{(fundstelle.get('auszug') or '').strip()}\n"
            f"=== PROTOKOLLAUSZUG ENDE ===")
