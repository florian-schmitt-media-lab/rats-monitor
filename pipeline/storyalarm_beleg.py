"""Beleg-Parser des Storyalarms (docs/storyalarm.md).

Rein, ohne I/O. Liest den wörtlichen Abstimmungssatz `beleg` aus
`data/beschluss-status.json` und zerlegt ihn in Segmente je Ziffer mit den
Akteuren im Gegen- und Enthaltungsteil (Akteursform) oder den
Stimmenzahlen (Zahlenform, fast alle anderen Kommunen).

Was der Parser NICHT tut: Fraktionsnamen auf Fraktionen abbilden. Das ist eine
Eigenschaft der Kommune und steht in `storyalarm_gruppen` (Registry je Slug);
hier bleibt jeder Akteur als normalisierter Text stehen.

Ausgabe von `parse`:
    {form: "akteure"|"zahlen"|"keine", rest_unparsed: bool,
     segmente: [{ziffer, ergebnis, mehrheit, gegen: [Akteur], enthaltung: [Akteur],
                 ja, nein, enth}]}
    Akteur = {art: "fraktion"|"person"|"amt"|"sonst", text, name}

Zur Lesart des Gegenteils: die Akteursform schreibt bei einem abgelehnten Antrag
„Mehrheitlich gegen die Stimmen der X abgelehnt“. X hat dann FÜR den Antrag
gestimmt. Der Gegenteil ist deshalb immer die unterlegene Minderheit, egal ob
angenommen oder abgelehnt; die Signale lesen ihn so.

`form: "akteure"` heißt: der Satz trägt ein verstandenes Ergebnis
(einstimmig/mehrheitlich, angenommen/abgelehnt) in Akteursform, auch wenn keine
Namen darin stehen. Sonst sähe ein Lauf aus lauter einstimmigen Beschlüssen
für das Leer-Signal wie ein Parser-Kollaps aus.
"""
import re

# --- Normalisierung --------------------------------------------------------

# Eingestreute Seitenköpfe von Protokollen (cc-eGov):
#   „Protokoll über die Sitzung des Rates am 01.02.2025 Seite: 3/30"
#   „Sitzung des Schulausschusses vom 01.03.2025 2/10"
_SEITENKOPF = [
    re.compile(r"Protokoll über die Sitzung .{0,160}? am \d{1,2}\.\d{1,2}\.\d{4}\s+Seite:?\s*\d+\s*/\s*\d+\s*"),
    re.compile(r"Sitzung des .{0,120}? vom \d{1,2}\.\d{1,2}\.\d{4}\s+\d+\s*/\s*\d+\s*"),
]
# Silbentrennung am Zeilenende: „Linden- berg", „angenom- men". Nicht bei
# Aufzählungen wie „Planungs- und Baukosten".
_TRENNUNG = re.compile(r"([A-Za-zÄÖÜäöüß])-\s+(?!(?:und|oder|bzw|sowie|als|bis)\b)([a-zäöüß])")
# „FDPFraktion" (Bindestrich beim Umbruch verloren).
_FRAKTION_OHNE_STRICH = re.compile(r"\b([A-ZÄÖÜ]{2,})(Fraktion|Gruppe)\b")


def normalisiere(text: str) -> str:
    """Beleg in eine Form bringen, in der Namen ganz sind."""
    t = (text or "").replace("\r", " ").replace("\n", " ")
    # Weicher Trennstrich, auch mit nachfolgendem Umbruch-Leerraum.
    t = re.sub(r"­\s*", "", t)
    for rx in _SEITENKOPF:
        t = rx.sub("", t)
    t = _TRENNUNG.sub(r"\1\2", t)
    t = _FRAKTION_OHNE_STRICH.sub(r"\1-\2", t)
    return re.sub(r"\s+", " ", t).strip()


# --- Zahlenform ------------------------------------------------------------

_ZAHLWORT = {"kein": 0, "keine": 0, "ein": 1, "eine": 1, "einer": 1, "einem": 1,
             "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
             "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12}
_NUM = r"(\d+|" + "|".join(sorted(_ZAHLWORT, key=len, reverse=True)) + r")"
_JA = re.compile(_NUM + r"\s*(?:x\s*)?Ja(?:-?Stimme(?:n|\(n\))?)?\b", re.I)
_NEIN = re.compile(_NUM + r"\s*(?:x\s*)?(?:Nein(?:-?Stimme(?:n|\(n\))?)?|Gegenstimme(?:n|\(n\))?)(?![\w])", re.I)
_ENTH = re.compile(_NUM + r"\s*(?:x\s*)?(?:Stimm)?[Ee]nthaltung(?:en|\(en\))?", re.I)
# Tabellen-Layouts, in denen Beschriftung und Zahl getrennt stehen.
_TABELLEN = [
    # lkos: „Ja-Stimmen Nein-Stimmen Enthaltungen : 5 : 8 : 0"
    re.compile(r"Ja-?Stimmen\s+Nein-?Stimmen\s+Enthaltungen\s*:\s*(\d*)\s*:\s*(\d*)\s*:\s*(\d*)"),
    # lkos: „Ja-Stimmen Nein-Stimmen : 9 : 5 Enthaltungen : 1"
    re.compile(r"Ja-?Stimmen\s+Nein-?Stimmen\s*:\s*(\d*)\s*:\s*(\d*)\s+Enthaltungen\s*:\s*(\d*)"),
    # Sylt: „8 2 0 Ja-Stimmen Nein-Stimmen Enthaltungen"
    re.compile(r"(\d+)\s+(\d+)\s+(\d+)\s+Ja-?Stimmen\s+Nein-?Stimmen\s+Enthaltungen"),
    # Sylt: „12 Ja-Stimmen 2 0 Nein-Stimmen Enthaltungen"
    re.compile(r"(\d+)\s+Ja-?Stimmen\s+(\d+)\s+(\d+)\s+Nein-?Stimmen\s+Enthaltungen"),
]


def _zahl(s):
    if s is None or s == "":
        return None
    s = s.lower()
    return int(s) if s.isdigit() else _ZAHLWORT.get(s)


def _zahlen(text):
    """(ja, nein, enth) oder None, wenn der Satz keine Stimmenzahlen trägt."""
    for rx in _TABELLEN:
        m = rx.search(text)
        if m:
            ja, nein, enth = (_zahl(g) for g in m.groups())
            if ja is None and nein is None:
                continue
            return ja, (nein if nein is not None else 0), enth
    ja = _JA.search(text)
    nein = _NEIN.search(text)
    if not ja or not nein:
        return None
    enth = _ENTH.search(text)
    return _zahl(ja.group(1)), _zahl(nein.group(1)), (_zahl(enth.group(1)) if enth else None)


# --- Akteursform -----------------------------------------------------------

_ERGEBNIS = re.compile(r"\b(angenommen|abgelehnt|beschlossen|zugestimmt|empfohlen)\b", re.I)
_MEHRHEIT = re.compile(r"\b(einstimmig|mehrheitlich)\b", re.I)
# „Zu Ziffer 1-3 und 5-6:", „zu Ziff. 1:", „Zu Ziffer 1 - 5 und 7 - 9:"
_ZIFFER = re.compile(r"\b[Zz]u\s+(?:Ziffer|Ziff\.)\s*([0-9][0-9a-z\s,\-–)]*?(?:\s+und\s+[0-9][0-9a-z\s\-–)]*?)*)\s*:")
_ENDE = r"\s+(?:angenommen|abgelehnt|beschlossen|zugestimmt|empfohlen)\b|;|\s+[Zz]u\s+(?:Ziffer|Ziff\.|\d)|$"
_GEGEN = re.compile(r"\bgegen\s+(.*?)(?=\s+bei\s+(?:Stimm)?[Ee]nthaltung|" + _ENDE + ")")
_ENTHALTUNG = re.compile(r"\bbei\s+(?:Stimm)?[Ee]nthaltung(?:en)?\s+(.*?)(?=" + _ENDE + ")")

_AMT = re.compile(r"(Ober)?[Bb]ürgermeister(in)?|Landrät(in)?|Landrat\b")
_FRAKTIONSWORT = re.compile(r"Fraktion|Gruppe")
_PARTEIWORT = re.compile(r"\b(CDU|SPD|FDP|AfD|UWG|Volt|Linke|Grüne|Grünen|Bündnis|BSW|Freie Wähler|Piraten)\b")
_ARTIKEL = re.compile(r"^(?:(?:die|der|des|den|dem|von|vom)\s+)+")
_STIMMEN = re.compile(r"^(?:die\s+)?Stimmen?\s+(?:der|von|des|den)?\s*")
_ANREDE = re.compile(r"^(?:Herrn?|Frau)\s+")
_TITEL = re.compile(r"^(?:(?:Dr\.|Prof\.|E\.\s?h\.|Dipl\.-?\w*\.?)\s*)+")
_RATSMITGLIEDER = re.compile(r"^(?:Rats|Ausschuss)mitglied(?:er)?\s+")
_TRENNER = re.compile(r",\s*|\s+und\s+|\s+sowie\s+")


def _akteure(teil: str) -> list:
    """Aufzählung im Gegen- oder Enthaltungsteil in einzelne Akteure zerlegen."""
    teil = _STIMMEN.sub("", teil.strip())
    out = []
    kontext = None          # "fraktion" nach „Fraktionen …", "person" nach „Ratsmitglieder …"
    for roh in _TRENNER.split(teil):
        t = _ARTIKEL.sub("", roh.strip(" .:"))
        t = _STIMMEN.sub("", t)
        t = _ARTIKEL.sub("", t)
        if not t:
            continue
        if _AMT.search(t):
            out.append({"art": "amt", "text": t, "name": None})
            kontext = None
            continue
        m = re.match(r"^Fraktionen\s+(.+)$", t)
        if m:
            kontext = "fraktion"
            out.append({"art": "fraktion", "text": f"Fraktion {m.group(1)}", "name": None})
            continue
        if _FRAKTIONSWORT.search(t):
            kontext = None
            out.append({"art": "fraktion", "text": t, "name": None})
            continue
        m = _RATSMITGLIEDER.match(t)
        if m:
            kontext = "person"
            t = t[m.end():]
        if _ANREDE.match(t) or kontext == "person":
            name = _TITEL.sub("", _ANREDE.sub("", t)).strip()
            if name:
                out.append({"art": "person", "text": name, "name": name})
                kontext = "person" if kontext == "person" else None
            continue
        if kontext == "fraktion" or _PARTEIWORT.search(t):
            out.append({"art": "fraktion", "text": f"Fraktion {t}" if kontext == "fraktion" else t,
                        "name": None})
            continue
        out.append({"art": "sonst", "text": t, "name": None})
    return out


def _ergebnis_wort(text):
    m = _ERGEBNIS.search(text)
    if not m:
        return None
    w = m.group(1).lower()
    return {"beschlossen": "angenommen", "zugestimmt": "angenommen"}.get(w, w)


def _segment(ziffer, text):
    gegen = _GEGEN.search(text)
    enth = _ENTHALTUNG.search(text)
    m = _MEHRHEIT.search(text)
    return {"ziffer": ziffer, "ergebnis": _ergebnis_wort(text),
            "mehrheit": m.group(1).lower() if m else None,
            "gegen": _akteure(gegen.group(1)) if gegen else [],
            "enthaltung": _akteure(enth.group(1)) if enth else [],
            "ja": None, "nein": None, "enth": None}


def parse(beleg: str) -> dict:
    """Beleg zerlegen. Rein; wirft nie auf seltsamem Text."""
    text = normalisiere(beleg)
    # Nur der Teil ab dem Abstimmungsergebnis: davor steht oft der Beschlusstext,
    # dessen „gegen“ und Großbuchstaben nichts mit der Abstimmung zu tun haben.
    i = text.rfind("Abstimmungsergebnis")
    if i >= 0:
        text = text[i + len("Abstimmungsergebnis"):].lstrip(" :")

    zahlen = _zahlen(text)
    if zahlen:
        ja, nein, enth = zahlen
        return {"form": "zahlen", "rest_unparsed": False,
                "segmente": [{"ziffer": None, "ergebnis": _ergebnis_wort(text),
                              "mehrheit": (_MEHRHEIT.search(text).group(1).lower()
                                           if _MEHRHEIT.search(text) else None),
                              "gegen": [], "enthaltung": [],
                              "ja": ja, "nein": nein, "enth": enth}]}

    marken = list(_ZIFFER.finditer(text))
    if marken:
        teile = []
        for k, m in enumerate(marken):
            ende = marken[k + 1].start() if k + 1 < len(marken) else len(text)
            teile.append((re.sub(r"\s+", " ", m.group(1)).strip(), text[m.end():ende]))
    else:
        teile = [(None, text)]

    segmente = []
    for ziffer, teil in teile:
        if not (_MEHRHEIT.search(teil) or _ERGEBNIS.search(teil)):
            continue
        segmente.append(_segment(ziffer, teil))
    if not segmente:
        return {"form": "keine", "rest_unparsed": False, "segmente": []}
    rest = any(a["art"] == "sonst" and re.search(r"\b[A-ZÄÖÜ]", a["text"])
               for s in segmente for a in s["gegen"] + s["enthaltung"])
    return {"form": "akteure", "rest_unparsed": rest, "segmente": segmente}
