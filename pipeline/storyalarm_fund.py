"""Fund-Logik des Storyalarms, rein (kein Netz, kein Bucket).

Vertrag: docs/storyalarm.md. Hier steht, was für Import, Rückblick und
Nachtlauf gleich gelten muss: deterministische Ids, die Prüfung eines
Dossiers (`pruefe_dossier`), der Index-Eintrag, die Querverweise und die
Zuordnung eines Stufe-1-Kandidaten zu einem bestehenden Fund.
"""
import copy
import hashlib
import re
import unicodedata

import beschluss_prompt

FUND_ID_RE = re.compile(r"^f-[0-9a-f]{12}$")


def _id(roh: str) -> str:
    return "f-" + hashlib.sha1(roh.encode("utf-8")).hexdigest()[:12]


def fund_id_testlauf(nr: int, slug: str = "musterstadt") -> str:
    """Id eines Funds der Testseite (erst die ausführlichen, dann die Kurzliste)."""
    return _id(f"testlauf|{slug}|{int(nr)}")


def fund_id(slug: str, hauptsignal: str, vorlage_ids) -> str:
    """Id eines neuen Funds: slug, Hauptsignal und kleinste Anker-Vorlage."""
    kleinste = min((v for v in (vorlage_ids or []) if v), default="")
    return _id(f"{slug}|{hauptsignal}|{kleinste}")


def ist_gueltige_fund_id(wert) -> bool:
    return isinstance(wert, str) and bool(FUND_ID_RE.match(wert))


# --- Zitatprüfung -------------------------------------------------------------
# Die Prüfung selbst ist `beschluss_prompt.ist_woertlich` (Whitespace, weiche
# Trennstelle, casefold). Sie kennt keine Auslassung: ein Zitat mit „[…]“ steht
# als Ganzes nie im Text. Deshalb wird hier an der Auslassung geteilt, und
# jedes Stück muss für sich wörtlich dastehen.
_AUSLASSUNG = re.compile(r"\[\s*(?:…|\.\.\.)\s*\]|…|\.\.\.")


# Was zwischen Akte und Zitat legitim abweicht, ohne ein Wort zu ändern:
# Satzzeichen am Ende eines Stücks („einher.“ vor „einher, die …“), die Art der
# Anführungszeichen (‚…‘ im Zitat für „…“ im Original), Strichvarianten,
# Leerraum um Bindestriche, Ligaturen und Sonderleerzeichen aus der PDF-Extraktion (NFKC). Beide Seiten
# werden gleich behandelt. Seitenzähler wie „3/6“, die die Extraktion mitten in
# einen Satz setzt, fallen nur im Text als zweite Lesart weg; das Zitat bleibt,
# wie es ist, ein falscher Zähler im Zitat fällt also weiter durch.
_ANFUEHRUNG = re.compile(r"[„“”‚‘’\"'»«›‹]")
_STRICHE = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2010": "-", "\u2011": "-"})
_UM_BINDESTRICH = re.compile(r"\s*-\s*")
_SEITENZAEHLER = re.compile(r"(?<![\w/.,])\d{1,3}/\d{1,3}(?![\w/])")


def _norm(text) -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    return _UM_BINDESTRICH.sub("-", _ANFUEHRUNG.sub("", text).translate(_STRICHE))


def zitat_stuecke(zitat) -> list:
    """Die Stücke eines Zitats zwischen den Auslassungen, ohne leere."""
    return [s.strip() for s in _AUSLASSUNG.split(str(zitat or "")) if s.strip(" \t\n.,;:")]


# Höchstabstand zwischen zwei Stücken eines Auslassungszitats, in Zeichen der
# normalisierten Fassung. Eine Auslassung in einem Beleg überspringt einen
# Einschub oder einen Halbsatz; 400 Zeichen sind drei bis vier Sätze
# Verwaltungsdeutsch. Weiter auseinander näht das Zitat zwei verschiedene
# Aussagen zusammen („Meyer […] stimmte dagegen“ über zwei Abstimmungen).
AUSLASSUNG_MAX_ABSTAND = 400


def _folge_steht_da(stuecke, form) -> bool:
    """Stehen die Stücke in `form` in dieser Reihenfolge, je höchstens
    `AUSLASSUNG_MAX_ABSTAND` Zeichen nach dem Ende des vorigen?"""
    gesehen = set()

    def ab(i, start, grenze):
        if i == len(stuecke):
            return True
        if (i, start) in gesehen:
            return False
        gesehen.add((i, start))
        s = stuecke[i]
        pos = form.find(s, start)
        while pos != -1 and (grenze is None or pos <= grenze):
            ende = pos + len(s)
            if ab(i + 1, ende, ende + AUSLASSUNG_MAX_ABSTAND):
                return True
            pos = form.find(s, pos + 1)
        return False

    return ab(0, 0, None)


def zitat_belegt(zitat, text) -> bool:
    """Steht das Zitat wörtlich im Text? Ein leeres Zitat nie. Bei Auslassungen
    müssen die Stücke in derselben Textfassung in ihrer Reihenfolge und nah
    beieinander stehen, nicht nur je für sich irgendwo."""
    stuecke = [_norm(s).strip().rstrip(".,;:!? ") for s in zitat_stuecke(zitat)]
    stuecke = [beschluss_prompt._geplaettet(s) for s in stuecke if s]
    if not stuecke or not all(stuecke):
        return False
    flach = _norm(text)
    for lesart in (flach, _SEITENZAEHLER.sub(" ", flach)):
        for form in beschluss_prompt._vergleichsformen(lesart):
            if _folge_steht_da(stuecke, form):
                return True
    return False


# --- pruefe_dossier -----------------------------------------------------------

def _melde(protokoll, eintrag):
    if protokoll is None:
        return
    if callable(protokoll):
        protokoll(eintrag)
    else:
        protokoll.append(eintrag)


# Verwurfsgründe, an denen ein neuer Recherche-Versuch etwas ändern kann: das
# Modell hat falsch zitiert, nicht der Fall war leer (storyalarm_stufe2).
GRUND_KEIN_BELEG = "kein Beleg hat die Zitatprüfung bestanden"
GRUND_BELEG_VERFEHLT = "Beleg verfehlt: Nr. "
GRUND_NAME_OHNE_BELEG = "Name ohne Beleg: "


def wiederholbar(grund) -> bool:
    """Ist der Verwurf ein Zitatfehler, den ein zweiter Versuch beheben kann?"""
    g = str(grund or "")
    return g == GRUND_KEIN_BELEG or g.startswith((GRUND_BELEG_VERFEHLT, GRUND_NAME_OHNE_BELEG))


def _name_ohne_beleg(fund, belege):
    """Der erste Nachname einer Person aus `beteiligte`, der in Titel, kurz oder
    Befund steht, aber in keinem geprüften Belegzitat; sonst None. Als ganzes
    Wort, ohne Groß- und Kleinschreibung."""
    erzeugt = " ".join(str(fund.get(f) or "") for f in ("titel", "kurz", "befund"))
    zitate = " ".join(str(b.get("zitat") or "") for b in belege if b.get("geprueft"))
    for b in fund.get("beteiligte") or []:
        if b.get("art") != "person":
            continue
        nn = nachname(b.get("name"))
        if not nn:
            continue
        wort = re.compile(rf"(?<!\w){re.escape(nn)}(?!\w)", re.I)
        if wort.search(_norm(erzeugt)) and not wort.search(_norm(zitate)):
            return nn
    return None


def pruefe_dossier(dossier_roh, lies, protokoll=None, *, ungeprueft_behalten=False,
                   mindest_belege=1):
    """Prüft ein Dossier (Ausgabe von Stufe 2 oder Import) gegen die Akten.

    `lies(docid)` liefert den Sidecar-Text oder None (nicht lesbar).
    Rückgabe `(fund | None, verworfen_grund | None, pruefung)`; die Eingabe
    bleibt unverändert. Regeln: docs/storyalarm.md, Abschnitt „Fund“.

    - Ein Beleg, dessen Zitat nicht wörtlich im Text steht, fällt; ein Beleg
      ohne lesbaren Text ebenso.
    - Außer `ungeprueft_behalten` (Import der Testseite, deren Zitate im PDF
      gelesen wurden): dann bleiben beide mit `geprueft: false`, das Protokoll
      vermerkt sie, und die Qualität heißt `eingeschraenkt`.
    - Weniger als `mindest_belege` überlebende Belege: der Fund wird verworfen.
    - Streng (ohne `ungeprueft_behalten`): fällt auch nur ein Beleg, fällt der
      ganze Fund („Beleg verfehlt: Nr. …“), denn Titel, kurz und Befund können
      darauf ruhen. Ebenso, wenn der Nachname einer Person aus `beteiligte` in
      Titel, kurz oder Befund steht, aber in keinem geprüften Belegzitat.
    """
    fund = copy.deepcopy(dossier_roh or {})
    gesamt = verworfen = ungeprueft = 0
    texte = {}
    ueberlebt = []
    weg = []
    for beleg in fund.get("belege") or []:
        gesamt += 1
        docid = beleg.get("docid")
        text = lies(docid) if docid else None
        if text is None:
            if ungeprueft_behalten:
                beleg["geprueft"] = False
                ungeprueft += 1
                ueberlebt.append(beleg)
            else:
                verworfen += 1
                weg.append(beleg.get("nr"))
                _melde(protokoll, {"art": "beleg", "nr": beleg.get("nr"), "grund": "nicht lesbar"})
            continue
        if zitat_belegt(beleg.get("zitat"), text):
            beleg["geprueft"] = True
            texte[beleg.get("nr")] = text
            ueberlebt.append(beleg)
        elif ungeprueft_behalten:
            beleg["geprueft"] = False
            ungeprueft += 1
            ueberlebt.append(beleg)
            _melde(protokoll, {"art": "beleg", "nr": beleg.get("nr"), "grund": "Zitat nicht im Text, behalten"})
        else:
            verworfen += 1
            weg.append(beleg.get("nr"))
            _melde(protokoll, {"art": "beleg", "nr": beleg.get("nr"), "grund": "Zitat nicht im Text"})
    fund["belege"] = ueberlebt
    pruefung = {
        "belege_gesamt": gesamt, "belege_verworfen": verworfen, "belege_ungeprueft": ungeprueft,
        "qualitaet": "voll" if not (verworfen or ungeprueft) else "eingeschraenkt",
    }
    if len(ueberlebt) < mindest_belege:
        return None, GRUND_KEIN_BELEG, pruefung
    if verworfen:
        # Titel, kurz und Befund können auf dem verfehlten Beleg ruhen; welcher
        # Satz woran hängt, steht nirgends. Also fällt der ganze Fund.
        return None, f"{GRUND_BELEG_VERFEHLT}{', '.join(str(n) for n in weg)}", pruefung
    if not str(fund.get("titel") or "").strip():
        return None, "ohne Titel", pruefung
    if not ungeprueft_behalten:
        name = _name_ohne_beleg(fund, ueberlebt)
        if name:
            _melde(protokoll, {"art": "name", "name": name, "grund": "Name ohne geprüften Beleg"})
            return None, f"{GRUND_NAME_OHNE_BELEG}{name}", pruefung

    nrs = {b.get("nr") for b in ueberlebt}
    entfallen = {"verlaufspunkte": 0, "tabellenzeilen": 0, "beteiligte": 0, "umformuliert": 0,
                 "verlauf_widerspricht_titel": 0}
    fund["verlauf"] = _verlauf_pruefen(fund.get("verlauf"), nrs, entfallen,
                                       von_auf(fund.get("titel")) + von_auf(fund.get("kennzahl")), protokoll)
    fund["kontext"] = _kontext_pruefen(fund.get("kontext") or [], nrs, entfallen)
    fund["beteiligte"] = _beteiligte_pruefen(fund.get("beteiligte") or [], ueberlebt, texte,
                                             entfallen, protokoll)
    fund["offen"] = _offen_pruefen(fund.get("offen") or [], entfallen)
    _ohne_gedankenstriche(fund)
    pruefung["entfallen"] = entfallen
    fund["pruefung"] = pruefung
    return fund, None, pruefung


_VA_ZAHL = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
_VA_FAKTOR = r"(?:\s*(Mrd\.?|Milliarden|Mio\.?|Millionen|Tsd\.?|Tausend))?"
_VA_EINHEIT = r"(?:\s*(Euro|€|Prozent|%))?"
_VA_VAG = r"(?:(?:rund|ca\.|knapp|bis zu|über|mehr als)\s+)?"
_VON_AUF = re.compile(rf"\bvon\s+{_VA_VAG}{_VA_ZAHL}{_VA_FAKTOR}{_VA_EINHEIT}\s+auf\s+{_VA_VAG}{_VA_ZAHL}{_VA_FAKTOR}"
                      rf"{_VA_EINHEIT}", re.I)
_FAKTOREN = {"mrd": 1e9, "milliarden": 1e9, "mio": 1e6, "millionen": 1e6, "tsd": 1e3, "tausend": 1e3}


def _va_wert(zahl, faktor):
    """(Wert, Toleranz): die Toleranz ist eine halbe Stelle der letzten Ziffer („12,8 Mio.“ ±50.000)."""
    stellen = len(zahl.split(",")[1]) if "," in zahl else 0
    f = _FAKTOREN[faktor.rstrip(".").lower()] if faktor else 1
    return float(zahl.replace(".", "").replace(",", ".")) * f, 0.5 * 10 ** -stellen * f


def von_auf(text) -> list:
    """Paare „von X auf Y“ aus Titel oder Kennzahl als ((Wert, Toleranz), (Wert, Toleranz), Einheit).

    Eine knappe Zahl ohne eigene Angabe erbt den Faktor der anderen („von 12,8 auf 19,4
    Millionen“), eine ausgeschriebene („900.000“) behält ihren Wert. Einheit ist „EUR“,
    „prozent“ oder None. Jahreszahlen („von 2021 auf 2026“) sind keine Werte einer Reihe."""
    paare = []
    for m in _VON_AUF.finditer(str(text or "")):
        x, xf, xe, y, yf, ye = m.groups()
        if not (xf or yf) and all(re.fullmatch(r"(19|20)\d\d", z) for z in (x, y)):
            continue
        einheiten = {e.lower() for e in (xe, ye) if e}
        einheit = "prozent" if einheiten & {"prozent", "%"} else "EUR" if (einheiten or xf or yf) else None
        erbt_x = None if (xe or "." in x) else yf
        erbt_y = None if (ye or "." in y) else xf
        paare.append((_va_wert(x, xf or erbt_x), _va_wert(y, yf or erbt_y), einheit))
    return paare


def _trifft(ziel, werte) -> bool:
    wert, toleranz = ziel
    return any(abs(w - wert) <= toleranz for w in werte)


def _verlauf_pruefen(verlauf, nrs, entfallen, paare=(), protokoll=None):
    """Punkte ohne überlebenden Beleg fallen; unter zwei Punkten ist es kein Verlauf.

    Nennt der Titel „von X auf Y“, muss die Grafik beide Werte zeigen, als Punkt oder als
    Referenz; sonst erzählt sie eine andere Geschichte als die Schlagzeile und fällt. Steht X
    nur in der Referenz, ist sie der Ausgangswert der Reihe (`rolle: "ausgang"`)."""
    if not verlauf:
        return None
    punkte = [p for p in verlauf.get("punkte") or [] if p.get("beleg_nr") in nrs]
    entfallen["verlaufspunkte"] += len(verlauf.get("punkte") or []) - len(punkte)
    if len(punkte) < 2:
        return None
    referenz = verlauf.get("referenz")
    werte = [p.get("wert") for p in punkte if isinstance(p.get("wert"), (int, float))]
    ref_werte = [referenz["wert"]] if referenz and isinstance(referenz.get("wert"), (int, float)) else []
    alle = werte + ref_werte
    # Ein Paar in einer anderen Einheit („Quote von 50 auf 90 Prozent“ über einer Euro-Reihe)
    # misst etwas anderes als die Grafik; es widerspricht ihr nicht.
    paare = [(x, y) for x, y, e in paare if e is None or e == verlauf.get("einheit")]
    for x, y in paare:
        if not (_trifft(x, alle) and _trifft(y, alle)):
            entfallen["verlauf_widerspricht_titel"] += 1
            _melde(protokoll, {"art": "verlauf", "grund": "Titel nennt einen Wert, den der Verlauf nicht zeigt"})
            return None
    if referenz:
        ausgang = any(_trifft(x, ref_werte) and not _trifft(x, werte) for x, _ in paare)
        rolle = "ausgang" if ausgang else referenz.get("rolle")
        return {**verlauf, "punkte": punkte,
                "referenz": {**referenz, "rolle": rolle if rolle in ("ausgang", "vergleich") else "vergleich"}}
    return {**verlauf, "punkte": punkte}


def _kontext_pruefen(kontext, nrs, entfallen):
    """Tabellenzeilen mit `beleg_nrs` fallen mit ihrem Beleg; eine Tabelle ohne
    Bindung (Import der Testseite) bleibt, wie sie ist."""
    out = []
    for block in kontext:
        if block.get("art") == "tabelle" and block.get("beleg_nrs") is not None:
            paare = [(z, n) for z, n in zip(block.get("zeilen") or [], block["beleg_nrs"])
                     if n in nrs]
            entfallen["tabellenzeilen"] += len(block.get("zeilen") or []) - len(paare)
            if not paare:
                continue
            block = {**block, "zeilen": [z for z, _ in paare], "beleg_nrs": [n for _, n in paare]}
        out.append(block)
    return out


def nachname(name) -> str:
    """„Erika Mustermann“ und „Mustermann, Erika“ -> „Mustermann“."""
    name = str(name or "").strip()
    if "," in name:
        name = name.split(",", 1)[0]
    teile = name.split()
    return teile[-1].strip(".,;:()") if teile else ""


def _beteiligte_pruefen(beteiligte, belege, texte, entfallen, protokoll):
    """Eine Person bleibt nur mit einem Zitat, das ihren Nachnamen trägt und
    wörtlich im Text eines überlebenden Belegs steht (mit `beleg_nr`: genau
    dieses). Andere Beteiligte fallen nur, wenn ihr gebundener Beleg fiel."""
    nach_nr = {b.get("nr"): b for b in belege}
    out = []
    for b in beteiligte:
        nr = b.get("beleg_nr")
        if nr is not None and nr not in nach_nr:
            ok = False
        elif b.get("art") == "person":
            zitat = b.get("zitat") or ""
            nn = nachname(b.get("name"))
            kandidaten = [nach_nr[nr]] if nr is not None else belege
            quellen = [texte.get(k.get("nr")) or k.get("zitat") or "" for k in kandidaten]
            ok = bool(nn) and nn.casefold() in zitat.casefold() and any(
                zitat_belegt(zitat, q) for q in quellen)
        else:
            ok = True
        if ok:
            out.append(b)
        else:
            entfallen["beteiligte"] += 1
            _melde(protokoll, {"art": "beteiligte", "name": b.get("name"),
                               "grund": "kein wörtlicher Satz mit dem Namen"})
    return out


# --- Abwesenheit und Gedankenstriche ---------------------------------------------
# „steht nirgends“ ist eine Behauptung über den ganzen
# Bestand. Ohne `abwesenheit_geprueft` wird sie zur vorsichtigen Form, die den
# Prüfumfang nennt. Der Nebensatz davor (was fehlt) bleibt stehen. Aussagen über
# benannte Dokumente („Keine der beiden Vorlagen nennt Kosten“) sind prüfbar und
# bleiben unberührt.
VORSICHTIGE_FORM = "In den ausgewerteten öffentlichen Unterlagen findet sich dazu nichts."

# Prädikat am Satzende, davor steht der Gegenstand („Warum X, steht nirgends.“).
_ABW_ENDE = re.compile(
    r"(?:,\s*|\s+)(?:"
    r"(?:steht|stehen)\s+nirgends[^.!?]*"
    r"|(?:steht|stehen)\s+(?:dazu\s+)?in\s+keine[mrs]?\b[^.!?]*"
    r"|(?:ist|sind)\s+nirgends\b[^.!?]*"
    r"|(?:ist|sind)\s+(?:aus\s+[^.!?]*?\s+)?nicht\s+(?:zu\s+beantworten|ersichtlich)[^.!?]*"
    r"|(?:sagt|sagen|nennt|nennen)\s+keine[rs]?\s+der\s+(?:Vorlagen|Unterlagen|Protokolle|Dokumente|Akten)\b[^.!?]*"
    r"|(?:findet|finden)\s+sich\s+(?:dazu\s+|darin\s+|hierzu\s+)?(?:nicht|nichts)\b[^.!?]*"
    r"|geht\s+aus\s+[^.!?]*?\s+nicht\s+hervor[^.!?]*"
    r")[.!]?$")
# Ganze Sätze, die nur die Abwesenheit behaupten.
_ABW_GANZ = re.compile(
    r"^(?:In\s+keine[mr]\b[^.!?]*\b(?:steht|stehen|findet)\b"
    r"|Es\s+steht\s+nirgends\b"
    r"|(?:Die|Diese)\s+(?:Unterlagen|Akten|Vorlagen|Protokolle)\s+(?:sagen|nennen|enthalten)\s+"
    r"(?:es|das|dazu|darüber)?\s*(?:nicht|nichts)\b)")
_SATZGRENZE = re.compile(r"(?<=[.!?“])\s+(?=[A-ZÄÖÜ„])")


def _satz_vorsichtig(satz: str):
    """Der Satz in vorsichtiger Form, oder None, wenn er keine Abwesenheit behauptet."""
    if _ABW_GANZ.match(satz):
        return VORSICHTIGE_FORM
    m = _ABW_ENDE.search(satz)
    if not m:
        return None
    vorn = satz[:m.start()].rstrip(" ,")
    return f"{vorn}: {VORSICHTIGE_FORM}" if vorn else VORSICHTIGE_FORM


def vorsichtig_formuliert(text: str):
    """(neuer Text, geändert?)"""
    saetze = _SATZGRENZE.split(str(text or ""))
    neu = []
    for s in saetze:
        s2 = _satz_vorsichtig(s) or s
        if not (s2 == VORSICHTIGE_FORM and neu and neu[-1] == VORSICHTIGE_FORM):
            neu.append(s2)
    return " ".join(neu), neu != saetze


def _offen_pruefen(offen, entfallen):
    out = []
    for o in offen:
        if not o.get("abwesenheit_geprueft"):
            neu, geaendert = vorsichtig_formuliert(o.get("text"))
            if geaendert:
                o = {**o, "text": neu, "umformuliert_aus": o.get("text")}
                entfallen["umformuliert"] += 1
        out.append(o)
    return out


_GEDANKENSTRICH = re.compile(r"\s*—\s*|\s+–\s+")


def ohne_gedankenstrich(text):
    """„A — B“ und „A – B“ werden „A, B“; der Bis-Strich „9–17“ bleibt."""
    if not isinstance(text, str):
        return text
    return re.sub(r",\s*,", ",", _GEDANKENSTRICH.sub(", ", text))


def _ohne_gedankenstriche(fund):
    """Nur erzeugte Texte. Zitate sind wörtlich und bleiben, wie sie sind."""
    for feld in ("titel", "kurz", "kennzahl", "befund", "staerke_begruendung"):
        fund[feld] = ohne_gedankenstrich(fund.get(feld))
    for b in fund.get("belege") or []:
        b["hinweis"] = ohne_gedankenstrich(b.get("hinweis"))
    for block in fund.get("kontext") or []:
        for feld in ("text", "titel"):
            if feld in block:
                block[feld] = ohne_gedankenstrich(block[feld])
    for o in fund.get("offen") or []:
        for feld in ("text", "frage_pressestelle"):
            if feld in o:
                o[feld] = ohne_gedankenstrich(o[feld])
    if fund.get("verlauf"):
        fund["verlauf"]["titel"] = ohne_gedankenstrich(fund["verlauf"].get("titel"))
    for b in fund.get("beteiligte") or []:
        b["rolle_text"] = ohne_gedankenstrich(b.get("rolle_text"))


# --- Index-Eintrag, Verweise, Zuordnung -------------------------------------------
# Signale, bei denen der Index den wörtlichen Abstimmungssatz mitträgt (Liste und
# Mail zeigen ihn statt einer Kennzahl).
PERSONEN_SIGNALE = {"abweichler", "koalitionsbruch", "knappe_mehrheit",
                    "verwaltungsspitze_unterlegen", "verwaltungsvorlage_abgelehnt",
                    "positionswechsel", "mitwirkungsverbot"}
_ABSTIMMUNGSSATZ = re.compile(
    r"einstimmig|mehrheitlich|gegen\s+die\s+Stimme|Gegenstimme|Enthaltung|Ja-Stimmen|Nein-Stimmen",
    re.I)


def _sortiert(werte):
    return sorted({w for w in werte if w})


def _anker_ids(fund) -> list:
    return list((fund.get("anker") or {}).get("vorlage_ids") or [])


def _abstimmungssatz(fund):
    if not set(fund.get("signale") or []) & PERSONEN_SIGNALE:
        return None
    for b in fund.get("belege") or []:
        if _ABSTIMMUNGSSATZ.search(b.get("zitat") or ""):
            return b["zitat"]
    return None


def index_eintrag(fund) -> dict:
    """Der Eintrag in `storyalarm/index/<slug>.json` (Vertrag: docs/storyalarm.md)."""
    belege = fund.get("belege") or []
    akten = fund.get("akten") or []
    beteiligte = fund.get("beteiligte") or []
    return {
        "id": fund.get("id"), "slug": fund.get("slug"), "gebiet": fund.get("gebiet"),
        "kategorie": fund.get("kategorie"), "signale": list(fund.get("signale") or []),
        "staerke": fund.get("staerke"), "titel": fund.get("titel"), "kurz": fund.get("kurz"),
        "kennzahl": fund.get("kennzahl"), "ereignis_am": fund.get("ereignis_am"),
        "gefunden_am": fund.get("gefunden_am"), "bestand": bool(fund.get("bestand")),
        "herkunft": fund.get("herkunft"),
        "belege_n": len(belege),
        "pressefragen_n": sum(1 for o in fund.get("offen") or [] if o.get("frage_pressestelle")),
        "person_ids": _sortiert(b.get("person_id") for b in beteiligte),
        "vorlage_ids": _sortiert(_anker_ids(fund) + [b.get("vorlage_id") for b in belege]
                                 + [a.get("vorlage_id") for a in akten]),
        "gremium_ids": _sortiert(b.get("gremium_id") for b in beteiligte),
        "sitzung_ids": _sortiert(a.get("sitzung_id") for a in akten),
        "satz": _abstimmungssatz(fund),
    }


def verweise(funde) -> dict:
    """{vorlagen, personen, gremien, sitzungen: {id: [fund_id]}} für die Querverweise.
    Nimmt Index-Einträge oder ganze Funde."""
    out = {"vorlagen": {}, "personen": {}, "gremien": {}, "sitzungen": {}}
    felder = {"vorlagen": "vorlage_ids", "personen": "person_ids", "gremien": "gremium_ids",
              "sitzungen": "sitzung_ids"}
    for f in funde:
        e = index_eintrag(f) if "belege" in f else f
        for ziel, feld in felder.items():
            for wert in e.get(feld) or []:
                liste = out[ziel].setdefault(wert, [])
                if e["id"] not in liste:
                    liste.append(e["id"])
    for ziel in out.values():
        for liste in ziel.values():
            liste.sort()
    return {k: dict(sorted(v.items())) for k, v in out.items()}


def _kandidat_ids(kandidat) -> set:
    ids = set(kandidat.get("vorlage_ids") or [])
    ids.add(kandidat.get("vorlage_id"))
    ids.update(_anker_ids(kandidat))
    ids.update(a.get("vorlage_id") for a in kandidat.get("akten") or [])
    ids.discard(None)
    return ids


def zuordnung(kandidat, funde):
    """Die fund_id, zu der ein Stufe-1-Kandidat gehört (gemeinsame vorlage_id in
    `anker` oder `akten`), sonst None. Bei mehreren gewinnt die größte
    Überschneidung, dann die kleinere Id."""
    ids = _kandidat_ids(kandidat)
    if not ids:
        return None
    treffer = []
    for f in funde:
        eigene = set(_anker_ids(f)) | {a.get("vorlage_id") for a in f.get("akten") or []}
        gemeinsam = len(ids & eigene)
        if gemeinsam:
            treffer.append((-gemeinsam, f.get("id")))
    return min(treffer)[1] if treffer else None
