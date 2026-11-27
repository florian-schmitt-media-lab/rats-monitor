"""Reine Klassifizierer für RIS-Dokumente (kommunen- und RIS-übergreifend).

Ordnet die heterogenen Dokument-Marker (Session: PR/NÖ/BÜ/PRO/VO ..., 
Allris-Labels) auf eine kleine Menge kanonischer Doktyp-Klassen ab, damit die
Adapter Protokolle, Beschlussübersichten und Tagesordnungen einheitlich
erfassen können. Außerdem: Protokoll-Status (vorläufig/genehmigt) und die
Kommune-Facette aus dem Dienststellen-Freitext (Samtgemeinde-Aufsplittung).

Nur Standardbibliothek, keine Seiteneffekte -> unit-testbar ohne Netz.
"""
import re

# Kanonische Doktyp-Klassen (Werte, die im Store landen):
#   vorlage | anlage | protokoll | protokollauszug | beschlussuebersicht |
#   tagesordnung | einladung | sonstige

# Marker-Codes (Symbol-Kürzel neben dem Dokument) -> Doktyp. Vorrang vor dem Label.
_MARKER_MAP = {
    "PR": "protokoll", "PRO": "protokoll",
    "NÖ": "protokoll", "NNÖ": "protokoll", "NO": "protokoll", "NNO": "protokoll",
    "N": "protokoll",
    "BÜ": "beschlussuebersicht", "BUE": "beschlussuebersicht", "BU": "beschlussuebersicht",
    "TO": "tagesordnung",
    "EL": "einladung", "EINL": "einladung", "EI": "einladung",
    "VO": "vorlage",
    "AL": "anlage",
}


# Der vorab veröffentlichte Auszug: das Protokoll EINES Tagesordnungspunkts
# bzw. EINER Vorlage, Wochen vor der vollständigen Niederschrift.
#
# Diese Erkennung läuft VOR dem Marker und schlägt ihn damit als einzige Regel
# im Modul. Der Grund ist gemessen: Bersenbrück hängt seinen 31 Auszügen
# denselben Marker 'PRO' an wie der Niederschrift, andere Portale liefern die
# Beschlusstexte ganz ohne Marker. Wer den Marker gewinnen liesse, bekäme einen
# Auszug, der systemweit als Vollprotokoll gilt: er löst die
# `pending_protocols`-Worklist auf (das echte Protokoll alarmiert danach nie
# mehr) und verdrängt in `protokollauszug._protokoll_dokumente` die
# Beschlussübersicht als Fundstellen-Quelle.
#
# Bewusst eng gefasst: nur die Wortpaare, die einen Auszug wirklich benennen.
# Ein blosses "Auszug" (Kartenauszug, Auszug aus dem Bebauungsplan) zählt NICHT.
# Beide ss/ß-Schreibweisen, weil manche Portale durchgehend "Beschlußtext"
# schreiben und andere "Beschlusstext" (live gegengeprüft).
_AUSZUG_RE = re.compile(
    r"protokoll\s*auszug"
    r"|niederschrift\w*\s*auszug"
    r"|auszug\s*(?:aus\s+(?:der|dem)\s+)?(?:protokoll|niederschrift)"
    r"|beschlu(?:ss|ß)\s*(?:text|auszug)",
    re.I)


def _from_marker(marker: str):
    m = (marker or "").strip().upper()
    if not m:
        return None
    return _MARKER_MAP.get(m)


def _from_label(label: str) -> str:
    l = (label or "").lower()
    if not l:
        return "sonstige"
    if "niederschrift" in l or "protokoll" in l:
        return "protokoll"
    # 'Beschlussvorlage'/'Mitteilungsvorlage' enthalten 'Beschluss'/'vorlage' -
    # zuerst als Vorlage abfangen, bevor die generischen Beschluss-Regeln greifen.
    if "beschlussvorlage" in l or "mitteilungsvorlage" in l or "informationsvorlage" in l:
        return "vorlage"
    if "beschlussüber" in l or "beschlussuber" in l:
        return "beschlussuebersicht"
    if "beschluss" in l:  # Beschlusstext, Beschluss
        return "beschlussuebersicht"
    if "tagesordnung" in l:
        return "tagesordnung"
    if "einladung" in l:
        return "einladung"
    if "präsentation" in l or "praesentation" in l or "anlage" in l:
        return "anlage"
    if "antrag" in l or "anfrage" in l or "vorlage" in l:
        return "vorlage"
    return "sonstige"


def classify_doktyp(label: str, marker: str = "") -> str:
    """Kanonischer Doktyp eines RIS-Dokuments.

    Marker (Symbol-Kürzel) haben Vorrang; sonst wird der Label-Text ausgewertet.
    Einzige Ausnahme ist der Protokollauszug — das Warum steht an `_AUSZUG_RE`.
    """
    if _AUSZUG_RE.search(label or ""):
        return "protokollauszug"
    return _from_marker(marker) or _from_label(label)


# An der SITZUNG ist die „Bekanntmachung" die Ladung (die amtliche
# Bekanntmachung der Sitzung, mit Uhrzeit und Tagesordnung; manches Portal hat vor
# der Sitzung kein anderes Dokument). SessionNet markiert sie meist mit „BM"
# (2026-09-24 an je zwei PDFs geprüft; ein Portal nennt sie „Aushang"). Allgemein bleibt sie „sonstige": eine „Öffentliche Bekanntmachung"
# ist anderswo die Auslegung eines Bebauungsplans. Deshalb eine eigene Funktion
# für die Dokumente der Sitzungsseite, nicht `classify_doktyp`.
_BEKANNTMACHUNG = re.compile(r"\bbekanntmachung\b", re.I)
# Unter demselben Marker: Absagen (Belm „Sitzungsausfall") und Pressemitteilungen
# (Fürstenau). Als Einladung behauptete die Ansicht eine Sitzung, die so nicht
# stattfindet. Nur die Absage der SITZUNG: „TOP 5 entfällt" ist eine geänderte
# Ladung und bleibt eine.
_KEINE_LADUNG = re.compile(
    r"sitzungsausfall|ausfall\s+der\s+sitzung|\babsage\b|\babgesagt\b"
    r"|sitzung\s+entf[äa]llt|pressemitteilung", re.I)


def classify_sitzungsdoktyp(label: str, marker: str = "") -> str:
    """Doktyp eines Dokuments, das an der Sitzungsseite hängt (ALLRIS classic
    und net, SessionNet). Dazu die Abkürzungen der Niederschrift: „Nied.
    öffentl." und „Nie. öffentlich"."""
    doktyp = classify_doktyp(re.sub(r"^\s*Nied?\.", "Niederschrift", label or ""), marker)
    if (doktyp == "sonstige"
            and ((marker or "").strip().upper() == "BM" or _BEKANNTMACHUNG.search(label or ""))
            and not _KEINE_LADUNG.search(label or "")):
        return "einladung"
    return doktyp


# Wo ein Portal eine Sammelart führt, die nachweislich immer ein Beschluss ist,
# deutet die Registry sie um (`vorlagenart_karte`). Entschieden von Florian:
# „Vorlage" bzw. „Sitzungsvorlage" je nach Portal (2026-10; im Volltext
# durchgehend mit Beschlussvorschlag). Damit greifen Beschluss-Status und Protokoll-Prompt;
# Bestand nachziehen mit `repair_vorlagenart.py`.
def vorlagenart_nach_karte(cfg, vorlagenart):
    return ((cfg or {}).get("vorlagenart_karte") or {}).get(vorlagenart, vorlagenart)


def refine_vorlagenart(vorlagenart: str, betreff: str) -> str:
    """Verfeinert die (strukturierte) Vorlagenart um den Titel-Marker.

    Änderungsanträge werden von den RIS nicht nativ typisiert (sie landen als
    generischer 'Antrag'), tragen den Hinweis aber im Titel. Steht das Wort
    'Änderungsantrag' im Betreff, gewinnt es und ersetzt die Art.
    """
    if "änderungsantrag" in (betreff or "").lower():
        return "Änderungsantrag"
    return vorlagenart


def protokoll_status(text: str):
    """Reifegrad eines Protokolls aus dem Label/Text.

    'genehmigt' (bestätigte Niederschrift, i.d.R. nach der Folgesitzung),
    'vorlaeufig' (Entwurf/vorläufig) oder None (kein Hinweis).
    """
    t = (text or "").lower()
    if "genehmigt" in t:
        return "genehmigt"
    if "vorläufig" in t or "vorlaeufig" in t or "entwurf" in t:
        return "vorlaeufig"
    return None


# Kommune-Präfix aus dem Dienststellen-Freitext (Samtgemeinde-Aufsplittung):
# "Stadt Bersenbrück", "Gemeinde Alfhausen", "Samtgemeinde Bersenbrück", "Flecken …".
#
# Der Inselzusatz am Ende ist bewusst ENG gefasst: das Zwei-Wort-Limit davor
# endete vor dem kleingeschriebenen „auf", das die Regex stoppt: aus
# „Stadt Mustersiel auf Probeinsel" wurde „Stadt Mustersiel". Bei Inselgemeinden
# ist der Zusatz Teil des amtlichen Namens.
#
# Zwei Einschränkungen halten die Erweiterung klein, denn diese Regex trägt 15
# Bestandskommunen UND die Index-Heilung (`s3index.heal_kommune`), die sie auf
# Fachbereichs-Freitext loslässt: nur das Bindewort „auf" (nicht „an der",
# „im", „am" — dafür gibt es keinen belegten Fall), und der Zusatz muss das
# ENDE des Textes sein. Ein Mandantenwert ist immer der ganze Text; mitten im
# Freitext ist „auf <Wort>" dagegen eher ein Satzteil („… auf Antrag der
# Fraktion") als ein Ortsname.
_KOMMUNE_RE = re.compile(
    r"\b(Samtgemeinde|Stadt|Gemeinde|Flecken)\s+"
    r"([A-ZÄÖÜ][\wÄÖÜäöüß.\-]*(?:\s+[A-ZÄÖÜ][\wÄÖÜäöüß.\-]*)?"
    r"(?:\s+auf\s+[A-ZÄÖÜ][\wÄÖÜäöüß.\-]*(?=\s*$))?)"
)


def kommune_from_dienststelle(dienststelle: str, fallback: str = None,
                              nur_mandant: bool = False):
    """Zieht die eigentliche Kommune aus dem Dienststellen-Freitext.

    Für Samtgemeinde-Portale (etwa Bersenbrück) trägt die Dienststelle die
    Mitgliedskommune ("Stadt Bersenbrück", "Gemeinde Alfhausen", ...). Ist kein
    Kommune-Präfix erkennbar, wird `fallback` (i.d.R. der Portal-Stadtname)
    zurückgegeben.

    `nur_mandant=True` verschärft das: der Treffer zählt nur, wenn er den GANZEN
    Freitext ausmacht. Die Adapter rufen die Funktion auf dem Mandanten-Feld der
    Session-Portale auf, wo genau das gilt; die Index-Heilung (`s3index`) sieht
    dagegen `dienststelle` aller RIS-Familien — und dort steht im selben Feld
    das Gremium bzw. ein Fachbereichs-Freitext, in dem eine FREMDE Kommune
    vorkommen kann ("FD 8 Gesundheitsdienst für Landkreis und Stadt Osnabrück"
    an einer Landkreis-Vorlage, "Rat der Gemeinde Musterdorf"). Ohne die
    Verschärfung machte die Heilung aus einer Kreis-Vorlage eine städtische.
    """
    m = _KOMMUNE_RE.search(dienststelle or "")
    if m and not (nur_mandant and m.group(0).strip() != (dienststelle or "").strip()):
        return f"{m.group(1)} {m.group(2)}".strip()
    return fallback


# Amtsausschuss, Schul-, Zweck- und Feuerlöschverbände gehören dem AMT, nicht
# einer Gemeinde, auch wenn ihr Name auf einem Gemeindenamen endet
# ("Schulverbandsausschuss Musterdorf", "Hauptausschuss des Amtes Probeland").
# Gilt NUR im Suffix-Stil: dort ist der Ortsname am Zeilenende der einzige
# Anhaltspunkt und deshalb verwechselbar. Wo die Quelle die Kommune ausdrücklich
# nennt ("… der Gemeinde Musterdorf"), ist diese Angabe stärker.
_AMTSEIGEN_RE = re.compile(
    r"Amtsausschuss|Schulverband|Zweckverband|Feuerlöschverband|\bAmt(?:e?s)?\b", re.I)

_ORTSZUSATZ_RE = re.compile(r"\s+(?:\([^)]*\)|[a-zäöü]{1,3}\.\s?[A-ZÄÖÜ][\wäöüß]*\.?)$")


def kommune_aus_suffix(gremium: str, namen, fallback: str = None, amtseigen=()):
    """Die Gemeinde, auf deren blanken Ortsnamen der Gremiumname endet.

    Für Amtsportale, die den Ort ohne Präfix ans Ende schreiben
    ("Gemeindevertretung Musterdorf", "Bauausschusses Beispielstadt"). `namen` ist die
    ausdrückliche Liste der Mitglieder mit Präfix ("Gemeinde Musterdorf",
    "Stadt Beispielstadt") aus der Registry; geraten wird nicht. Verglichen wird
    tokenweise, der längste Treffer gewinnt, damit "Nord-Musterfeld" nicht auf
    "Süd-Musterfeld" hereinfällt. Amtseigenes und alles ohne Treffer fällt auf
    `fallback` (die Portal-Stadt): eine falsche Kommune ist schlimmer als eine
    grobe. Ebenso, was die Registry unter `amtseigen` nennt: ein Verband, dessen
    Name auf einer Gemeinde endet („Schulverband der Grundschule Musterdorf").
    """
    g = re.sub(r"\s+", " ", (gremium or "")).strip()
    if (not g or not namen or _AMTSEIGEN_RE.search(g)
            or any(m in g for m in amtseigen or ())):
        return fallback
    # Der amtliche Ortszusatz („Musterkoppel (Holstein)", „Probedorf b.M.") steht nur
    # im Gremiumsnamen, die Registry führt den Kurznamen.
    worte = _ORTSZUSATZ_RE.sub("", g).split(" ")
    treffer = None
    for voll in namen:
        kurz = voll.split(" ", 1)[1] if " " in voll else voll
        teile = kurz.split(" ")
        if len(teile) <= len(worte) and worte[-len(teile):] == teile:
            if treffer is None or len(teile) > treffer[0]:
                treffer = (len(teile), voll)
    return treffer[1] if treffer else fallback


def kommune_from_mandant(mandant: str, mandanten: dict = None, fallback: str = None):
    """Die Kommune aus dem Mandanten-Feld eines SessionNet-Portals.

    Regulär trägt der Mandant sein Präfix mit ("Gemeinde Alfhausen", "Stadt
    Bersenbrück") und `kommune_from_dienststelle` genügt. Manche Amtsportale
    schreiben ihre Mandanten dagegen BLANK ("Musterdorf", "Beispielstadt",
    "Schulverband Probeland"). Ohne Präfix greift die Regel nicht, alle Vorlagen
    fielen auf das Amt zurück, und die Gemeinden wären im Explorer nicht filterbar.

    Geraten wird deshalb NICHT. Die Zuordnung steht als ausdrückliche Karte in
    der Registry der betroffenen Kommune (`cfg["mandanten"]`). Eine globale
    Heuristik „blanker Wert = Gemeinde <Wert>" machte aus dem Schulverband eine
    Gemeinde und aus der STADT Beispielstadt ebenfalls eine — und eine falsche
    Kommune ist schlimmer als keine (Lehre aus `s3index.heal_kommune`). Was
    nicht in der Karte steht (Zweck-/Schulverbände, das Amt selbst, ein neu
    hinzugekommener Mandant), gehört zum Amt und fällt auf `fallback`.

    Ohne Karte ist die Funktion zeichengleich `kommune_from_dienststelle` —
    die 15 Bestandskommunen sehen keinen Unterschied.
    """
    roh = (mandant or "").strip()
    if mandanten and roh in mandanten:
        return mandanten[roh]
    return kommune_from_dienststelle(roh, fallback)
