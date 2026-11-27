"""Wortmeldungen einer beobachteten Person: was hat sie in welchem
Tagesordnungspunkt gesagt, beantragt, gefragt, vertreten?

Die Personen-Mail zeigte bisher nur den Suchausschnitt rund um den Namen, oft
eine Mitgliederliste oder die Unterschrift des Bürgermeisters unter jedem
Protokollauszug. Der Redakteur will wissen, was die Person inhaltlich
eingebracht hat. Deshalb liest ein Modell je (Dokument, Person) die Stellen mit
dem Namen und liefert je TOP eine kurze Zusammenfassung mit wörtlichem Beleg,
oder das Urteil „kein eigener Beitrag" (dann fällt der Fund aus der Mail und
bleibt im Rückblick).

Rein: Volltext und Modell kommen als Argumente herein (s. `fuer_funde`), damit
der Lauf ohne Netz prüfbar bleibt. Ein Aufruf je Dokument und Person, nie je
Suchtreffer, und über alle Abos eines Laufs geteilt (`Stand`).

**Ein Ausfall des Modells verhindert nie eine Mail.** Scheitert der Aufruf,
fehlt der Volltext (OCR steht aus) oder ist Deckel oder Zeitbudget erreicht,
geht der Fund wie bisher mit dem Suchausschnitt raus. Nur ein sauberes „kein
Beitrag" nimmt ihn aus der Mail (so entschieden, damit Unterschriften und
Gremienlisten nicht täglich mailen); er bleibt mit `grund` im Rückblick.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor

import abo_person
import abo_prompts
import beschluss_prompt
import protokollauszug

MAX_KONTEXT = 20000      # Zeichen je Dokument an das Modell
FENSTER = 1200           # Zeichen links/rechts um eine Nennung
MAX_ABSCHNITTE = 6       # TOP-Abschnitte mit Nennung je Dokument
MAX_FENSTER = 8          # Nennungen je Stück, um die ein Fenster gelegt wird
MAX_STELLEN = 4          # Wortmeldungen je Dokument, die die Mail zeigt
MAX_TOP = 160
MAX_ZUSAMMENFASSUNG = 600
MAX_ZITAT = 240
MAX_GRUND = 200
# Reasoning-Tokens zählen beim OpenAI-Backend mit (llm.complete_json).
MAX_TOKENS = 8000
WORKERS = 4              # wie abo_service.URTEIL_WORKERS, gegen das Rate-Limit


def _muster(nachname: str):
    """Der Nachname als ganzes Wort, mit Genitiv-s. „Tiedemannstraße" ist keine
    Nennung von Frau Tiedemann."""
    return re.compile(r"(?<![\w-])" + re.escape(nachname.strip()) + r"s?(?![\w-])")


def nennungen(text: str, nachname: str) -> list:
    """Startpositionen der Nennungen des Nachnamens in `text`."""
    if not text or not (nachname or "").strip():
        return []
    return [m.start() for m in _muster(nachname).finditer(text)]


def _um_nennungen(stueck: str, nachname: str) -> str:
    """Ein Stück (TOP-Abschnitt oder ganzes Dokument) auf Kopf plus Umfeld der
    Nennungen kürzen, wenn es länger als ein Protokollauszug ist.

    Der Kopf bleibt immer: beim TOP ist er die Überschrift, bei einer Vorlage
    der Betreff. Ohne ihn wüsste das Modell nicht, WORUM es geht."""
    if len(stueck) <= protokollauszug.MAX_AUSZUG:
        return stueck
    kopf = protokollauszug.KOPF_FENSTER
    spannen = []
    for pos in nennungen(stueck, nachname)[:MAX_FENSTER]:
        von, bis = max(kopf, pos - FENSTER), min(len(stueck), pos + FENSTER)
        if spannen and von <= spannen[-1][1]:
            spannen[-1] = (spannen[-1][0], max(bis, spannen[-1][1]))
        else:
            spannen.append((von, bis))
    teile = [stueck[:kopf]] + [stueck[v:b] for v, b in spannen]
    return protokollauszug.AUSLASSUNG.join(t.strip() for t in teile if t.strip())


def kontext(text: str, nachname: str) -> str:
    """Was das Modell von einem Dokument zu lesen bekommt. "" = keine Nennung.

    Bei einem Protokoll die TOP-Abschnitte, die den Namen tragen (höchstens
    MAX_ABSCHNITTE, die mit den meisten Nennungen). Ohne TOP-Gliederung
    (Vorlage, Anlage, Auszug) oder wenn der Name nur vor der ersten Marke
    steht, das ganze Dokument, gekürzt auf Kopf und Umfeld der Nennungen."""
    if not nennungen(text, nachname):
        return ""
    mit = [a for a in protokollauszug.abschnitte(text) if nennungen(a, nachname)]
    if len(mit) > MAX_ABSCHNITTE:
        zahl = {i: len(nennungen(a, nachname)) for i, a in enumerate(mit)}
        behalten = sorted(sorted(zahl, key=lambda i: -zahl[i])[:MAX_ABSCHNITTE])
        mit = [mit[i] for i in behalten]
    stuecke = [_um_nennungen(a, nachname) for a in mit] or [_um_nennungen(text, nachname)]
    return "\n\n".join(s.strip() for s in stuecke)[:MAX_KONTEXT]


#: Adressen im Modelltext: ein präpariertes Dokument könnte das Modell sonst
#: eine Domain in die Mail schreiben lassen, und Mail-Programme machen daraus
#: einen klickbaren Link. Eine Zusammenfassung braucht nie eine Adresse.
_ADRESSE = re.compile(
    r"https?://|www\.|\b[a-z0-9-]{2,}\.(?:de|com|org|net|eu|info|io|app|biz)\b",
    re.IGNORECASE)


def _gekuerzt(text, laenge: int) -> str:
    """Einzeilig und an der Wortgrenze gekürzt, mit Auslassungszeichen."""
    text = " ".join(str(text or "").split())
    if len(text) <= laenge:
        return text
    schnitt = text[:laenge - 1].rsplit(" ", 1)[0].rstrip(" ,;:.·-/")
    return f"{schnitt or text[:laenge - 1]}…"


def pruefe_antwort(antwort, text: str):
    """Die Modellantwort, misstrauisch normalisiert. None = unbrauchbar.

    - Ohne echtes `beitrag` (true/false) ist die Antwort unbrauchbar.
    - „Kein Beitrag" ist eine gültige Antwort; ihre Stellen fallen weg.
    - Jede Stelle braucht ein Zitat, das WÖRTLICH im Dokument steht
      (`beschluss_prompt.ist_woertlich`). Sonst fällt die ganze Stelle: eine
      Zusammenfassung ohne Beleg ist geraten, und die Mail geht an Redakteure.
    - Bleibt bei „Beitrag" keine Stelle übrig, ist die Antwort unbrauchbar
      (der Fund geht dann wie bisher mit dem Suchausschnitt raus).
    """
    if not isinstance(antwort, dict) or not isinstance(antwort.get("beitrag"), bool):
        return None
    grund = " ".join(str(antwort.get("grund") or "").split())[:MAX_GRUND]
    if not antwort["beitrag"]:
        return {"beitrag": False, "grund": grund, "stellen": []}
    stellen = []
    for roh in antwort.get("stellen") or []:
        if not isinstance(roh, dict):
            continue
        zitat = " ".join(str(roh.get("zitat") or "").split())[:MAX_ZITAT]
        zusammenfassung = " ".join(str(roh.get("zusammenfassung") or "").split())
        if not zusammenfassung or not beschluss_prompt.ist_woertlich(zitat, text):
            continue
        if _ADRESSE.search(zusammenfassung) or _ADRESSE.search(str(roh.get("top") or "")):
            continue
        stellen.append({
            "top": _gekuerzt(roh.get("top"), MAX_TOP),
            "zusammenfassung": zusammenfassung[:MAX_ZUSAMMENFASSUNG],
            "zitat": zitat,
        })
    if not stellen:
        return None
    return {"beitrag": True, "grund": grund, "stellen": stellen[:MAX_STELLEN]}


class Stand:
    """Was ein Lauf über alle Abos teilt: das Memo je (Kennung, Nachname), den
    Aufrufzähler gegen den Deckel, das Zeitbudget und die Zähler für das
    Leer-Signal.

    Das Memo ist der Grund, warum zwei Redakteure, die dieselbe Person
    beobachten, einen Aufruf kosten und nicht zwei. Das Zeitbudget gibt es,
    weil der Deckel nur Aufrufe zählt: die Abos laufen nacheinander, und ein
    langsames Modell risse sonst das Task-Timeout des Jobs (dann blieben die
    restlichen Abos ganz ohne Mail). Gemessen ab Anlage des Stands, also ab
    Laufbeginn."""

    def __init__(self, deckel: int, budget_s: float = None, uhr=time.monotonic):
        self.deckel = int(deckel)
        self.budget_s = budget_s
        self._uhr = uhr
        self._start = uhr()
        self.memo = {}
        self.aufrufe = 0
        self.geprueft = 0
        self.gescheitert = 0
        self._deckel_gemeldet = False

    def erschoepft(self) -> bool:
        if self.aufrufe >= self.deckel:
            return True
        return bool(self.budget_s) and self._uhr() - self._start >= self.budget_s


def _modell_kante(llm):
    """(aufruf, extra): im Betrieb `llm.complete_json` mit dem Paar der Stelle
    `wortmeldung`, in Tests der hereingereichte Doppelgänger."""
    if llm is not None:
        return llm, {}
    import llm as _llm
    return _llm.complete_json, {"model": _llm.modell("wortmeldung"),
                                "reasoning_effort": _llm.effort("wortmeldung"),
                                "max_tokens": MAX_TOKENS}


def fuer_funde(hits, abo: dict, stand: Stand, *, volltexte, llm=None,
               workers: int = WORKERS) -> dict:
    """Die Wortmeldungen zu den Treffern EINES Abos. Rückgabe
    `{kennung: pruefe_antwort-Ergebnis oder None}`.

    `volltexte(keys) -> {key: text}` lädt die Sidecars (abo_korpus.volltexte).
    None heißt „nicht beurteilt" und lässt den Fund wie bisher durch: Volltext
    leer (OCR steht aus), kein Kontext, Deckel erreicht, Aufruf gescheitert
    oder Antwort unbrauchbar. Nur die letzten beiden zählen als gescheitert;
    ein fehlender Volltext ist kein Ausfall des Modells.
    """
    abo = abo or {}
    nachname = (abo.get("nachname") or "").strip()
    name = (abo.get("titel") or nachname).strip()
    zu_pruefen = {}
    for hit in hits or ():
        kennung = abo_person.fund_kennung(hit)
        if kennung and kennung not in zu_pruefen:
            zu_pruefen[kennung] = hit
    ergebnis, offen = {}, {}
    for kennung, hit in zu_pruefen.items():
        schluessel = (kennung, nachname.casefold())
        if schluessel in stand.memo:
            ergebnis[kennung] = stand.memo[schluessel]
        else:
            offen[kennung] = hit
    if not offen:
        return ergebnis
    texte = volltexte(list(offen)) or {}

    auftraege = []
    for kennung, hit in offen.items():
        text = texte.get(kennung) or ""
        ausschnitt = kontext(text, nachname)
        if not ausschnitt:
            ergebnis[kennung] = None
            continue
        if stand.erschoepft():
            if not stand._deckel_gemeldet:
                print(f"[abo-wortmeldung] Deckel ({stand.deckel} Aufrufe) oder "
                      f"Zeitbudget ({stand.budget_s} s) erreicht, weitere Funde "
                      "gehen mit dem Suchausschnitt raus.", flush=True)
                stand._deckel_gemeldet = True
            ergebnis[kennung] = None
            continue
        stand.aufrufe += 1
        auftraege.append((kennung, hit, text, ausschnitt))

    aufruf, extra = _modell_kante(llm)

    def eins(auftrag):
        kennung, hit, text, ausschnitt = auftrag
        try:
            antwort = aufruf(abo_prompts.WORTMELDUNG_SYSTEM,
                             abo_prompts.wortmeldung_user(name, nachname, hit,
                                                          ausschnitt),
                             schema=abo_prompts.WORTMELDUNG_SCHEMA, **extra)
        except Exception as exc:  # noqa: BLE001 - je Dokument isolieren
            print(f"[abo-wortmeldung] Aufruf gescheitert für {kennung}: {exc}",
                  flush=True)
            return kennung, None, True
        geprueft = pruefe_antwort(antwort, text)
        return kennung, geprueft, geprueft is None

    if auftraege:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for kennung, geprueft, gescheitert in ex.map(eins, auftraege):
                stand.geprueft += 1
                stand.gescheitert += int(gescheitert)
                # Auch ein Fehlschlag kommt ins Memo: das zweite Abo derselben
                # Person soll ihn nicht noch einmal bezahlen.
                stand.memo[(kennung, nachname.casefold())] = geprueft
                ergebnis[kennung] = geprueft
    return ergebnis


def anwenden(hits, ergebnisse: dict) -> list:
    """Treffer IN PLACE anreichern und die Liste für die Mail zurückgeben.

    Die Treffer sind dieselben Objekte wie im Rückblick (abo_person.neue_funde),
    also steht dort ohne zweiten Schreibweg, was das Modell gefunden hat, und
    bei einem gefilterten Fund, warum er nicht gemailt wurde.

    - Beitrag: `wortmeldungen` am Treffer, er wird gemailt.
    - Kein Beitrag: `beitrag=False` + `grund`, er wird NICHT gemailt.
    - Nicht beurteilt (None): unverändert, er wird wie bisher gemailt.

    Dieselbe Wortmeldung steht nur einmal in der Mail: der Protokollauszug
    eines TOP und das ganze Protokoll derselben Sitzung tragen sie beide. Der
    erste Fund behält sie; ein späterer, der nur noch Gezeigtes trägt, wird
    nicht gemailt und behält seine Wortmeldungen für den Rückblick. Über
    Sitzungen hinweg wird nie zusammengelegt: viele verschiedene Wortmeldungen
    beginnen mit demselben Satzanfang.
    """
    zum_mailen, gezeigt = [], set()
    for hit in hits or ():
        geprueft = (ergebnisse or {}).get(abo_person.fund_kennung(hit))
        if geprueft is None:
            zum_mailen.append(hit)
            continue
        hit["beitrag"] = geprueft["beitrag"]
        hit["grund"] = geprueft["grund"]
        if not geprueft["beitrag"]:
            continue
        sitzung = hit.get("sitzung_id")
        neu = [st for st in geprueft["stellen"]
               if not sitzung or (sitzung, _zitat_schluessel(st)) not in gezeigt]
        hit["wortmeldungen"] = neu or list(geprueft["stellen"])
        if neu:
            if sitzung:
                gezeigt.update((sitzung, _zitat_schluessel(st)) for st in neu)
            zum_mailen.append(hit)
    return zum_mailen


def _zitat_schluessel(stelle: dict) -> str:
    """Die ersten 60 Zeichen des Zitats: das Modell schneidet denselben Satz
    in Auszug und Gesamtprotokoll nicht immer gleich lang ab."""
    return " ".join(str((stelle or {}).get("zitat") or "").split()).casefold()[:60]
