"""Die Reihenfolge der Beratungsfolge, wenn die Quelle keine mitliefert.

**Wofür.** Bei den HTML-Quellen (SessionNet, ALLRIS, regisafe) IST die
Tabellenreihenfolge die echte Beratungsfolge — dort ist hier nichts zu tun.
OParls `consultation[]` kennt dagegen kein Reihenfolge-Feld, und ein cc-eGov-
Portal liefert die Stationen tatsächlich ungeordnet aus: gemessen am Bestand
stand die große Mehrheit der mehrfach datierten Vorlagen NICHT chronologisch.

**Die Regel.** Die datierten Stationen kommen chronologisch. Jede Station ohne
Termin wird nach ihrer Beratungsart eingehängt: vor die erste datierte Station,
die in der Kette später dran ist als sie. Eine undatierte Vorberatung steht
damit vor der ersten datierten Entscheidung, eine undatierte Entscheidung hinter
allen datierten Vorberatungen.

**Warum überhaupt undatierte Stationen.** Ein Verwaltungsausschuss tagt in
Niedersachsen nichtöffentlich und bekommt in manchem Portal strukturell nie einen
Termin (dort der Großteil der leeren Stationen). Bloß ans Ende gehängt stand er
hinter der Ratsentscheidung, die er vorbereitet — im RIS steht er davor
(gemeldet aus der Redaktion). Ein Datum wird dabei nie erfunden; die Station
bekommt nur ihren Platz in der Kette.

Reine Listen-Arithmetik, kein I/O. Wer die Regel anwendet, entscheidet der
Aufrufer — sie gilt nur für Quellen ohne eigene Ordnung.
"""

# Rang in der Beratungskette. Eine Vorlage läuft von der Vorberatung über die
# Entscheidung zur Kenntnisnahme; die Anhörung gehört zur Vorbereitung.
# Casefold verglichen, damit die Schreibweise der Quelle nicht entscheidet.
_RANG = {
    "vorberatung": 0,
    "anhörung": 0,
    "anhoerung": 0,
    "entscheidung": 1,
    "kenntnisnahme": 2,
}

# Beratungsabsichten, die NICHTS mehr entscheiden. Dieselbe Menge, die
# `build_beschluss_status` braucht, um eine nachgeschobene Kenntnisnahme nicht
# für das Schicksal der Vorlage zu halten — eine Regel, ein Ort.
KENNTNIS = frozenset({"kenntnisnahme", "zur kenntnis", "kenntnis"})

# Ohne Rollenangabe (kommt bei cc-eGov vor) zählt die Station wie eine
# Entscheidung. Das ist die Mitte der Kette: ans Ende geschoben stünde sie
# hinter Kenntnisnahmen, an den Anfang vor jede Vorberatung — beides behauptet
# mehr, als die Quelle hergibt.
_RANG_UNBEKANNT = 1


def _art(status) -> str:
    """Beratungsart, whitespace-normalisiert und casefold."""
    return " ".join(str(status or "").split()).casefold()


def ist_nur_kenntnis(status) -> bool:
    """Entscheidet diese Beratungsart nichts mehr?"""
    return _art(status) in KENNTNIS


def rang(status) -> int:
    """Platz der Beratungsart in der Kette (0 = frühest)."""
    return _RANG.get(_art(status), _RANG_UNBEKANNT)


def ist_ohne_quellordnung(stationen) -> bool:
    """Stammt diese Beratungsfolge aus einer Quelle ohne eigene Reihenfolge?

    Erkennungsmerkmal ist der Join-Schlüssel `_consultation`: den schreibt
    genau eine Stelle (`adapter_oparl.paper_to_record`). Die HTML-Quellen und
    die Alt-Scraper-Sidecars tragen ihn nicht und behalten damit ihre
    Tabellenreihenfolge. Bewusst kein Blick in eine Adapter-Registry — die
    Frage ist eine Eigenschaft des Datensatzes, nicht der Kommune.
    """
    return any(s.get("_consultation") for s in (stationen or ()))


def _consultation_nr(station):
    """Laufende Nummer aus der consultation-URL (`…/consultations/1033672`)."""
    nr = str(station.get("_consultation") or "").rstrip("/").rsplit("/", 1)[-1]
    return int(nr) if nr.isdigit() else None


def _spaeter(d, s, entscheidung_in_kette: bool) -> bool:
    """Ist Station `d` in der Kette später dran als die undatierte `s`?"""
    r, rd = rang(s.get("status")), rang(d.get("status"))
    if r == _RANG["vorberatung"] and entscheidung_in_kette:
        # Eine Vorberatung bereitet die Entscheidung vor. Eine Kenntnisnahme,
        # die zeitlich zwischen den Vorberatungen liegt, schiebt sie nicht
        # davor (der Verwaltungsausschuss gehört vor den Rat).
        return rd == _RANG["entscheidung"]
    if r == rd == _RANG["kenntnisnahme"]:
        # Kenntnisnahmen legt das RIS in der Reihenfolge an, in der sie laufen;
        # die undatierte des Verwaltungsausschusses steht vor der des Rates.
        nr_s, nr_d = _consultation_nr(s), _consultation_nr(d)
        return nr_s is not None and nr_d is not None and nr_d > nr_s
    return rd > r


def ordne_ohne_quellordnung(stationen: list) -> list:
    """Beratungsfolge einer Quelle ohne eigene Reihenfolge, sortiert.

    Gibt dieselben Station-Objekte zurück (keine Kopien) — der Aufrufer trägt
    danach Ergebnisse darauf nach.

    **Die consultation-ID** ist die einzige Spur der RIS-Reihenfolge, die OParl
    mitliefert: sie steigt meist so, wie das RIS die Stationen anlegt. Die
    Reihenfolge des OParl-Arrays dagegen ist Zufall (manche Vorlage kommt
    rückwärts). Die ID entscheidet deshalb bei gleichem Termin und darüber, in
    welcher Reihenfolge undatierte Stationen eingehängt werden. Die Regel als
    Ganzes traf beim Abgleich mit dem RIS (Stichprobe zufälliger Vorlagen mit
    undatierter Station) die Reihenfolge des RIS fast immer, deutlich öfter als
    die Vorgängerregel. Was bleibt, sind Vorlagen, deren Reihenfolge im RIS
    selbst nicht der Terminfolge entspricht.

    Fixpunkt ist die Ordnung nur, solange jede Station eine numerische
    consultation-ID trägt (cc-eGov und RIM tun das). Ohne ID entscheidet die
    Eingangsreihenfolge, und ein zweiter Lauf kann dann anders einhängen.
    """
    if len(stationen or []) < 2:
        return stationen
    ohne_id = float("inf")      # ohne ID: `sorted` ist stabil, die Quelle entscheidet

    def id_oder_ende(s):
        nr = _consultation_nr(s)
        return ohne_id if nr is None else nr

    datiert = sorted(
        (s for s in stationen if s.get("sitzungsdatum")),
        # ISO-Datum -> lexikografisch = chronologisch.
        key=lambda s: (str(s["sitzungsdatum"]), id_oder_ende(s)),
    )
    undatiert = sorted((s for s in stationen if not s.get("sitzungsdatum")),
                       key=id_oder_ende)

    aus = list(datiert)
    for s in undatiert:
        # Vor die erste Station, die in der Kette später dran ist; gibt es
        # keine, ans Ende. Gesucht wird über die schon gebaute Liste, nicht nur
        # über die datierten Stationen: sonst landete eine undatierte
        # Vorberatung hinter einer undatierten Entscheidung, die vor ihr
        # eingehängt wurde (der Verwaltungsausschuss hinter dem Rat).
        entscheidung = any(rang(d.get("status")) == _RANG["entscheidung"] for d in aus)
        ziel = next((i for i, d in enumerate(aus) if _spaeter(d, s, entscheidung)),
                    len(aus))
        aus.insert(ziel, s)
    return aus
