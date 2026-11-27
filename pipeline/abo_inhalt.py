"""Inhaltsauszug eines Themen-Treffers: was steht im Dokument zum Thema?

Das Urteil (abo_urteil) sagt, OB ein Dokument zum Thema passt, und seine
Begründung erklärt, warum. Der Redakteur will aus der Mail aber erfahren, was
drinsteht: Betrag, Beschluss, Stand, bei einem Protokoll je Tagesordnungspunkt.
Deshalb liest ein Modell je (Dokument, Thema) die Stellen zum Thema und liefert
je Fundort eine kurze Zusammenfassung mit wörtlichem Beleg. Zwilling von
abo_wortmeldung (Personen-Abo), dieselben Sperren: Zitat wörtlich geprüft,
Adressen im Modelltext verworfen.

Rein: Volltext und Modell kommen als Argumente herein (s. `fuer_treffer`),
damit der Lauf ohne Netz prüfbar bleibt. Ein Aufruf je Dokument und Themensatz,
über alle Abos eines Laufs geteilt (`Stand`): ein übernommenes Thema kostet
keinen zweiten.

**Ein Ausfall des Modells verhindert nie eine Mail.** Scheitert der Aufruf,
fehlt der Volltext oder ist Deckel oder Zeitbudget erreicht, geht der Treffer
wie bisher mit Begründung und Fundstelle des Urteils raus.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import abo_prompts
import abo_regel
import abo_treffer
import abo_wortmeldung
import beschluss_prompt
import protokollauszug

MAX_KONTEXT = 24000      # wie abo_prompts.VOLLTEXT_MAX, das Urteil las ebenso viel
KOPF = 3000              # Kopf einer langen Vorlage (Betreff, Beschlussvorschlag)
FENSTER = 1500           # Zeichen links/rechts um einen Themenbegriff
MAX_FENSTER = 8
MAX_ABSCHNITTE = 6       # TOP-Abschnitte zum Thema je Sitzungsdokument
MAX_STELLEN = 4
MAX_TOP = 160
MAX_ZUSAMMENFASSUNG = 600
MAX_ZITAT = 240
# Reasoning-Tokens zählen beim OpenAI-Backend mit (llm.complete_json).
MAX_TOKENS = 8000
WORKERS = 4

#: Derselbe Stand wie im Personen-Abo: Memo, Deckel, Zeitbudget, Zähler.
Stand = abo_wortmeldung.Stand


def terme(regel: dict) -> list:
    """Die Themenbegriffe, mit denen der Vorfilter das Dokument gefangen hat.

    Ohne die Orte der Regel: „Musterstadt" steht in einer Musterstädter Vorlage
    auf jeder Seite und in jedem TOP eines Musterstädter Protokolls, zeigt also
    nicht, wo das Thema steht."""
    regel = regel or {}
    out = [t for gruppe in regel.get("any_of") or [] for t in gruppe or []]
    return [t for t in out if str(t or "").strip()]


def _trifft(stueck: str, begriffe) -> int:
    hay = abo_regel.normalize(stueck)
    return sum(abo_regel.term_trifft(t, hay) for t in begriffe)


def _positionen(text: str, begriffe) -> list:
    """Höchstens MAX_FENSTER Fundstellen der Begriffe, die seltensten Begriffe
    zuerst: „Am Mühlenteich" einmal auf Seite 20 sagt mehr über die Stelle als
    „Sanierung" auf jeder Seite."""
    je_begriff = [[m.start() for m in re.finditer(re.escape(str(t).strip()), text,
                                                  re.IGNORECASE)] for t in begriffe]
    auswahl = []
    for pos in sorted((p for p in je_begriff if p), key=len):
        auswahl.extend(p for p in pos if p not in auswahl)
        if len(auswahl) >= MAX_FENSTER:
            break
    return sorted(auswahl[:MAX_FENSTER])


def _um_begriffe(stueck: str, begriffe, laenge: int) -> str:
    """Ein Stück auf Kopf plus Umfeld der Themenbegriffe kürzen, wenn es länger
    als `laenge` ist. Der Kopf bleibt immer: er nennt die Sache."""
    if len(stueck) <= laenge:
        return stueck
    kopf = min(KOPF, laenge // 4)
    spannen = []
    for pos in _positionen(stueck, begriffe):
        von, bis = max(kopf, pos - FENSTER), min(len(stueck), pos + FENSTER)
        if spannen and von <= spannen[-1][1]:
            spannen[-1] = (spannen[-1][0], max(bis, spannen[-1][1]))
        else:
            spannen.append((von, bis))
    teile = [stueck[:kopf]] + [stueck[v:b] for v, b in spannen]
    return protokollauszug.AUSLASSUNG.join(t.strip() for t in teile if t.strip())


def kontext(text: str, regel: dict, sitzungsdokument: bool) -> str:
    """Was das Modell von einem Dokument zu lesen bekommt. "" = kein Text.

    Bei einem Sitzungsdokument die TOP-Abschnitte, die das Thema tragen
    (höchstens MAX_ABSCHNITTE, die mit den meisten Begriffen): ein Protokoll
    hat dreißig Punkte, das Thema steht in einem. Ohne TOP-Gliederung oder ohne
    Abschnitt zum Thema das ganze Dokument, bei Überlänge auf Kopf und Umfeld
    der Begriffe gekürzt."""
    text = (text or "").strip()
    if not text:
        return ""
    begriffe = terme(regel)
    if sitzungsdokument and begriffe:
        mit = [a for a in protokollauszug.abschnitte(text) if _trifft(a, begriffe)]
        if len(mit) > MAX_ABSCHNITTE:
            zahl = {i: _trifft(a, begriffe) for i, a in enumerate(mit)}
            behalten = sorted(sorted(zahl, key=lambda i: -zahl[i])[:MAX_ABSCHNITTE])
            mit = [mit[i] for i in behalten]
        if mit:
            je = MAX_KONTEXT // len(mit)
            return "\n\n".join(_um_begriffe(a.strip(), begriffe, je)
                               for a in mit)[:MAX_KONTEXT]
    return _um_begriffe(text, begriffe, MAX_KONTEXT)[:MAX_KONTEXT]


def pruefe_antwort(antwort, text: str):
    """Die Modellantwort, misstrauisch normalisiert. None = unbrauchbar.

    Jede Stelle braucht eine Zusammenfassung und ein Zitat, das WÖRTLICH im
    Dokument steht (`beschluss_prompt.ist_woertlich`); eigene Anführungszeichen
    des Modells zählen nicht mit. Sonst fällt die Stelle: eine Zusammenfassung
    ohne Beleg ist geraten. Adressen im Modelltext verwerfen die Stelle
    (s. abo_wortmeldung._ADRESSE).

    None heißt nur: die Antwort ist kaputt (kein Objekt, keine Liste). Bleibt
    keine Stelle übrig, ist das eine gültige Antwort ohne Stellen: der Prompt
    erlaubt „nichts Belastbares", und als Ausfall gezählt schaltete ein
    einziger solcher Treffer an einem ruhigen Tag den Deadman stumm. Der
    Treffer geht dann mit der Begründung des Urteils raus."""
    if not isinstance(antwort, dict) or not isinstance(antwort.get("stellen"), list):
        return None
    stellen = []
    for roh in antwort["stellen"]:
        if not isinstance(roh, dict):
            continue
        zitat = " ".join(abo_treffer.entzitiert(roh.get("zitat")).split())
        zusammenfassung = " ".join(str(roh.get("zusammenfassung") or "").split())
        if not zusammenfassung or not beschluss_prompt.ist_woertlich(zitat, text):
            continue
        # Erst prüfen, dann kürzen: an der Wortgrenze mit „…", nicht mitten im
        # Wort („zu welchem Zeitpunkt ist mi", an einer echten Probe gesehen).
        zitat = abo_wortmeldung._gekuerzt(zitat, MAX_ZITAT)
        if (abo_wortmeldung._ADRESSE.search(zusammenfassung)
                or abo_wortmeldung._ADRESSE.search(str(roh.get("top") or ""))):
            continue
        stellen.append({
            "top": abo_wortmeldung._gekuerzt(roh.get("top"), MAX_TOP),
            "zusammenfassung": zusammenfassung[:MAX_ZUSAMMENFASSUNG],
            "zitat": zitat,
        })
    return {"version": abo_prompts.INHALT_VERSION, "stellen": stellen[:MAX_STELLEN]}


def _modell_kante(llm):
    """(aufruf, extra): im Betrieb `llm.complete_json` mit dem Paar der Stelle
    `inhalt`, in Tests der hereingereichte Doppelgänger."""
    if llm is not None:
        return llm, {}
    import llm as _llm
    return _llm.complete_json, {"model": _llm.modell("inhalt"),
                                "reasoning_effort": _llm.effort("inhalt"),
                                "max_tokens": MAX_TOKENS}


def _satz(abo: dict) -> str:
    abo = abo or {}
    return str(abo.get("satz") or (abo.get("regel") or {}).get("satz")
               or abo.get("titel") or "").strip()


def fuer_treffer(treffer, abo: dict, stand: Stand, *, volltexte, llm=None,
                 workers: int = WORKERS) -> dict:
    """Die Inhaltsauszüge zu den Treffern EINES Themen-Abos. Rückgabe
    `{treffer_id: pruefe_antwort-Ergebnis oder None}`.

    `volltexte(ids) -> {treffer_id: text}` (Vorlage und Anlagen zusammen).
    None heißt „nicht beurteilt": Volltext leer, Deckel erreicht, Aufruf
    gescheitert oder Antwort kaputt. Nur die letzten beiden zählen als
    gescheitert; ein fehlender Volltext ist kein Ausfall des Modells.

    Nebenbei, weil der Text ohnehin geladen ist: `fundstelle_geprueft` am
    Treffer sagt, ob die Fundstelle des Urteils wörtlich im Dokument steht.
    Die Mail zitiert sie im Rückfall nur dann.
    """
    if stand.deckel <= 0:          # Stufe abgeschaltet: auch kein Volltext
        return {}
    satz = _satz(abo)
    regel = (abo or {}).get("regel") or {}
    zu_pruefen = {}
    for t in treffer or ():
        if t.get("id") and t["id"] not in zu_pruefen:
            zu_pruefen[t["id"]] = t
    if not zu_pruefen:
        return {}
    texte = volltexte(list(zu_pruefen)) or {}
    for tid, t in zu_pruefen.items():
        text = texte.get(tid) or ""
        if text and t.get("fundstelle"):
            t["fundstelle_geprueft"] = beschluss_prompt.ist_woertlich(
                abo_treffer.entzitiert(t["fundstelle"]), text)

    ergebnis, auftraege = {}, []
    for tid, t in zu_pruefen.items():
        schluessel = (tid, satz.casefold())
        if schluessel in stand.memo:
            ergebnis[tid] = stand.memo[schluessel]
            continue
        text = texte.get(tid) or ""
        ausschnitt = kontext(text, regel, abo_treffer.ist_sitzungsdokument(t))
        if not ausschnitt:
            ergebnis[tid] = None
            continue
        if stand.erschoepft():
            if not stand._deckel_gemeldet:
                print(f"[abo-inhalt] Deckel ({stand.deckel} Aufrufe) oder "
                      f"Zeitbudget ({stand.budget_s} s) erreicht, weitere Treffer "
                      "gehen mit der Begründung des Urteils raus.", flush=True)
                stand._deckel_gemeldet = True
            ergebnis[tid] = None
            continue
        stand.aufrufe += 1
        auftraege.append((tid, t, text, ausschnitt))

    aufruf, extra = _modell_kante(llm)

    def eins(auftrag):
        tid, t, text, ausschnitt = auftrag
        try:
            antwort = aufruf(abo_prompts.INHALT_SYSTEM,
                             abo_prompts.inhalt_user(satz, t, ausschnitt,
                                                     ausschnitt != text.strip()),
                             schema=abo_prompts.INHALT_SCHEMA, **extra)
        except Exception as exc:  # noqa: BLE001 - je Dokument isolieren
            print(f"[abo-inhalt] Aufruf gescheitert für {tid}: {exc}", flush=True)
            return tid, None, True
        geprueft = pruefe_antwort(antwort, text)
        return tid, geprueft, geprueft is None

    if auftraege:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for tid, geprueft, gescheitert in ex.map(eins, auftraege):
                stand.geprueft += 1
                stand.gescheitert += int(gescheitert)
                # Auch ein Fehlschlag kommt ins Memo: das zweite Abo mit
                # demselben Thema soll ihn nicht noch einmal bezahlen.
                stand.memo[(tid, satz.casefold())] = geprueft
                ergebnis[tid] = geprueft
    return ergebnis


def anwenden(treffer, ergebnisse: dict) -> list:
    """Treffer IN PLACE um `inhalt` ergänzen; nicht Beurteilte und solche ohne
    belegte Stelle bleiben, wie sie sind. Die Treffer sind dieselben Objekte
    wie im Rückblick, dort steht der Auszug also ohne zweiten Schreibweg."""
    for t in treffer or ():
        geprueft = (ergebnisse or {}).get(t.get("id"))
        if geprueft and geprueft.get("stellen"):
            t["inhalt"] = geprueft
    return list(treffer or ())
