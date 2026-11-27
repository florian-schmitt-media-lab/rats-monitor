"""Cross-Kommune-Personen-Merging fuer den Ratsmonitor.

Fuehrt die pro RIS getrennt erfassten Personen (personen.id = "<slug>:<source_id>")
zu kanonischen Personen zusammen — transparent: jede Zusammenfuehrung traegt eine
sichtbare Grundlage (basis) und eine Confidence. Gleiche, aber mehrdeutige Namen
bleiben getrennt (Soft-Hinweis statt Blind-Merge).

Reine Logik, keine DB-/Netz-Abhaengigkeit — dadurch testbar.
"""
import hashlib
import re
import unicodedata
from collections import defaultdict

# Anreden/Titel, die den Namen nicht zur Person gehoeren und den Match-Schluessel
# nicht beeinflussen duerfen.
_ANREDE = {
    "herr", "frau", "dr", "prof", "dipl", "ing", "med", "jur", "rer", "nat",
    "buergermeister", "buergermeisterin", "oberbuergermeister", "oberbuergermeisterin",
    "ratsherr", "ratsfrau", "ratsherrn",
    "erster", "erste",
}


# Akademische Grade und Ehrentitel. Sie muessen als EINHEIT fallen: die
# Token-Filterung unten kennt nur einzelne Woerter wie "dr"/"dipl" und liesse
# sonst Reste im Namen stehen ("h. c. Ilse Kranich", "Dipl.Ing. (FH)
# Claudia Fuchs"). Jede Alternative traegt einen Pflicht-Anker (dr/prof/dipl), damit
# echte Initialen ("E. H. Meyer", "Felix W. Wendt") unangetastet bleiben.
_GRAD_KERN = r"""
      (?:dr|prof)\.?(?:\s*(?:e\.\s*h\.|h\.\s*c\.|mult\.))+   # Dr. E. h., Prof. Dr. h. c. mult.
    | (?:dr|prof|dipl)\.?\s*-\s*[a-zäöüß]{2,}\.              # Dr.-Ing., Dipl.-Ing., Dipl.-Kfm.
    | dipl\.\s*[a-zäöüß]{2,}\.                               # Dipl.Ing., Dipl.Päd.
    | (?:dr|prof)\.                                          # schlichtes Dr./Prof.
"""
# Hochschul-Zusatz eines Diplom-Grads — nur direkt hinter einem Grad, sonst
# fiele auch ein Geburtsname ("(geb. Beispiel)") darunter.
_GRAD_ZUSATZ = r"(?:\s*\(\s*(?:fh|th|tu|ba|univ\.?)\s*\))?"

_GRAD = re.compile(rf"\b(?:{_GRAD_KERN}){_GRAD_ZUSATZ}", re.IGNORECASE | re.VERBOSE)
# Fuer die EXTRAKTION zaehlt nur ein fuehrender Grad: was mitten im Namen steht,
# ist kein Titel, den man vor den Namen setzen wuerde.
_GRAD_VORNE = re.compile(
    rf"^\s*((?:(?:{_GRAD_KERN})\s*)+{_GRAD_ZUSATZ})\s*",
    re.IGNORECASE | re.VERBOSE)


def _ohne_ehrentitel(name: str) -> str:
    return _GRAD.sub(" ", name)


def grad_aus_name(name: str):
    """Der fuehrende akademische Grad/Ehrentitel eines Rohnamens, oder None.

    Gegenstueck zu `display_name`: was dort aus dem Namen faellt, gehoert ins
    Feld `titel` und wird im Dossier davor gesetzt. Quellen, die den Titel
    strukturiert liefern (OParl `title`), haben Vorrang — diese Funktion ist der
    Rueckfall fuer die RIS, die ihn nur im Namensfeld fuehren."""
    if not name:
        return None
    m = _GRAD_VORNE.match(_swap_comma(name))
    if not m:
        return None
    return " ".join(m.group(1).split()) or None


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def _fold(s: str) -> str:
    """Kleinschreibung + deutsche Umlaute (ae/oe/ue/ss) + Akzente aufgeloest.
    Umlaut-Transliteration VOR dem Akzent-Strippen, damit "Jürgen"/"Juergen"
    konvergieren (sonst wuerde ue -> u kollabieren)."""
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return _strip_accents(s)


def _swap_comma(name: str) -> str:
    """'Nachname, Vorname' -> 'Vorname Nachname' (sonst unveraendert).

    Nur bei GENAU einem Komma: „Jens Harms Chor, Theater, Musik e.V."
    ist kein Nachname-Vorname-Paar, getauscht stünde dort „Theater, Musik
    e.V. Jens Harms Chor"."""
    if name.count(",") != 1:
        return name
    last, first = name.split(",", 1)
    return f"{first.strip()} {last.strip()}"


def normalize_name(name: str) -> str:
    """Normalisierter Match-Schluessel: Anrede/Titel entfernt, Umlaute/Akzente
    aufgeloest, Kleinschreibung, Whitespace kollabiert.
    """
    if not name:
        return ""
    s = _fold(_ohne_ehrentitel(_swap_comma(name)))
    return " ".join(tok for tok in s.replace(".", " ").split() if tok not in _ANREDE)


def display_name(name: str) -> str:
    """Anzeigename: fuehrende Anrede/Titel entfernt, Schreibweise erhalten.
    Eine Stelle fuer die 'was ist Anrede'-Logik (auch von s3personen genutzt)."""
    if not name:
        return ""
    out = [t for t in _ohne_ehrentitel(_swap_comma(name)).split()
           if _fold(t.replace(".", "")) not in _ANREDE and t.strip(".")]
    return " ".join(out) or name.strip()


# Trennzeichen, um die herum die RIS beliebig Leerzeichen setzen: "Bündnis 90 /
# Die Grünen" vs. "Bündnis 90/ Die Grünen" ist DIESELBE Fraktion, trennte aber
# Thomas Eickhorst (Bad Rothenfelde) in zwei Mandatstraeger-Eintraege.
_FRAK_TRENNER = re.compile(r"\s*([/&+\-])\s*")


# "N.N." (auch "N. N.") = unbesetzter Sitz. Steht mal allein, mal hinter der
# Rolle ("Oberbürgermeister/in N.N.").
_NN = re.compile(r"\bn\.\s*n\.?(?=\s|$|\d)", re.IGNORECASE)


# Eine Ziffer direkt an einem Wort: „Vertreter Fachbereich2" (ein Amtsportal).
# Ein freistehendes „1." („1. Vorsitzende …") und ein Datum („bis 31.10.2026")
# nicht; „N.N.2" (Gemeinde Sylt) fängt `_NN`.
_ZIFFER_AM_WORT = re.compile(r"[^\W\d_]\d")


def ist_platzhalter(name: str) -> bool:
    """Ist dieser Eintrag ein unbesetzter Sitz oder eine blosse Rolle?

    Zwei Formen, beide aus dem Tester-Feedback:
      1. "N.N." / "Oberbürgermeister/in N.N." — der Sitz ist nicht besetzt.
      2. Ein EINZIGER Namensbestandteil — entweder eine Rolle statt einer Person
         ("Gemeindebrandmeister", "Elternvertreter/innen", Glandorf) oder ein
         Nachname ohne veroeffentlichten Vornamen ("Weber", "Sommer";
         manche Quelle fuehrt den Vornamen nicht). Beides ist als Mandatstraeger-Eintrag wertlos — nicht
         zuordenbar, nicht kommunenuebergreifend zusammenfuehrbar.

    Bewusst KEINE Wortliste ("…vertreter", "…meister"): reale Personen tragen
    ihre Funktion oft im Namensfeld ("Ortsbrandmeister Dieter Krause"), und
    eine Liste verbotener Woerter wuerde die mit erwischen. Entscheidend ist,
    ob ueberhaupt ein Personenname uebrig bleibt."""
    if not name or not name.strip():
        return True
    if _NN.search(name) or _ZIFFER_AM_WORT.search(name):
        return True
    return len(display_name(name).split()) < 2


def _norm_frak(f: str) -> str:
    """Normalisierter Fraktions-VERGLEICHSSCHLUESSEL (Umlaute/Case/Whitespace).

    Zusaetzlich fallen Leerzeichen rund um Trennzeichen weg — nur fuer den
    Vergleich. Der angezeigte Fraktionsname bleibt ueberall der Originalwert aus
    dem RIS; hier entsteht kein Anzeigetext."""
    if not f:
        return ""
    return _FRAK_TRENNER.sub(r"\1", " ".join(_fold(f).split()))


# --- Partei ---------------------------------------------------------------
#
# Warum es diese Liste gibt: `personen.partei` speist sich in manchem RIS aus
# einer Spalte "Herkunft", und die traegt alles Moegliche — Beiraete,
# Kirchen, Gewerkschaften, Verwaltungsfunktionen, Schulvertretungen. Ein
# haeufiger Wert ist eine Ratsgruppe aus mehreren Parteien, also nicht einmal
# eine Partei. Ein Chip "(Seniorenbeirat)" hinter einem Namen ist sichtbar falsch,
# also gilt: im Zweifel lieber KEIN Wert als ein falscher.
#
# Anzeige = die Vorzugsschreibweise rechts, Vergleich = der normalisierte
# Schluessel links (dasselbe Muster wie bei den Fraktionen: normalisiert wird
# nur der Schluessel, erfunden wird kein Name).
_PARTEIEN = {
    "cdu": "CDU", "csu": "CSU", "spd": "SPD", "fdp": "FDP", "afd": "AfD",
    "bsw": "BSW", "uwg": "UWG", "volt": "Volt", "odp": "ÖDP", "piraten": "Piraten",
    "die linke": "Die Linke", "linke": "Die Linke",
    "die partei": "Die PARTEI",
    "freie waehler": "Freie Wähler",
    "buendnis 90/die gruenen": "Bündnis 90/Die Grünen",
    "buendnis90/die gruenen": "Bündnis 90/Die Grünen",
    "b` 90/die gruenen": "Bündnis 90/Die Grünen",
    "b'90/die gruenen": "Bündnis 90/Die Grünen",
    "b 90/die gruenen": "Bündnis 90/Die Grünen",
    "die gruenen": "Bündnis 90/Die Grünen",
    "gruene": "Bündnis 90/Die Grünen",
    "parteilos": "parteilos", "partei los": "parteilos", "ohne partei": "parteilos",
}
# Eine Gruppe/Fraktion ist nie eine Partei — auch wenn Parteinamen darin
# vorkommen ("Gruppe FDP/UWG").
_KEIN_PARTEI_PRAEFIX = ("gruppe", "fraktion", "gruppierung")
# Waehlergemeinschaften tragen keinen bundesweit bekannten Namen; sie sind aber
# genau das, was das Feld meinen soll.
_WAEHLER = re.compile(r"waehlergemeinschaft|waehlergruppe|waehlerinitiative|"
                      r"waehlerverein|freie waehler", re.IGNORECASE)
# Kuerzel wie UWG/BSW/WGO: 2-5 Grossbuchstaben, ein Wort. Deckt neue Parteien ab,
# ohne die beobachteten Nicht-Parteien einzusammeln (keine davon ist ein Kuerzel).
_KUERZEL = re.compile(r"^[A-ZÄÖÜ]{2,5}$")


def normalisiere_partei(wert):
    """Vorzugsschreibweise der Partei — oder None, wenn es keine ist.

    Anerkannt wird: ein bekannter Parteiname (inkl. seiner Schreibvarianten),
    eine Waehlergemeinschaft, oder ein kurzes Grossbuchstaben-Kuerzel. Alles
    andere gilt als KEINE Partei, denn das Herkunfts-Feld, aus dem der Wert
    stammt, fuehrt auch Beiraete, Kirchen und Amtsbezeichnungen."""
    if not wert:
        return None
    roh = " ".join(str(wert).split())
    if not roh:
        return None
    key = _norm_frak(roh)
    if key in _PARTEIEN:
        return _PARTEIEN[key]
    if key.split(" ")[0] in _KEIN_PARTEI_PRAEFIX or key.endswith("fraktion"):
        return None
    if _WAEHLER.search(_fold(roh)):
        return roh
    if _KUERZEL.match(roh):
        return roh
    return None


class _UnionFind:
    def __init__(self, ids):
        self.p = {i: i for i in ids}

    def find(self, x):
        root = x
        while self.p[root] != root:
            root = self.p[root]
        while self.p[x] != root:
            self.p[x], x = root, self.p[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        # deterministischer Root = lexikografisch kleinere id (stabiler Anker)
        if rb < ra:
            ra, rb = rb, ra
        self.p[rb] = ra


def _strong_val(p: dict, field: str):
    v = (p.get(field) or "").strip().lower()
    return v or None


def partei_wurzel(fraktion):
    """Die EINE Partei, für die eine Fraktionsangabe steht, sonst None.

    „CDU Musterdorf", „CDU-Fraktion" und „CDU" meinen dieselbe Partei;

    der wörtliche Vergleich (`_norm_frak`) trennt sie. Keine Wurzel haben eine
    Gruppe (Bündnis mehrerer Parteien), eine Angabe mit zwei Parteien,
    „parteilos"/„Fraktionslos" und Wählergemeinschaften (lokal, gleiche Namen
    stehen in verschiedenen Orten für Verschiedenes)."""
    if not fraktion:
        return None
    s = _norm_frak(fraktion)
    if re.search(r"\bgruppe|fraktionslos|parteilos|waehler", s):
        return None
    treffer = set()
    for key in sorted(_PARTEIEN, key=len, reverse=True):
        if _PARTEIEN[key] == "parteilos":
            continue
        muster = r"(?<![a-z])" + re.escape(key) + r"(?![a-z])"
        if re.search(muster, s):
            treffer.add(_PARTEIEN[key])
            s = re.sub(muster, " ", s)
    return next(iter(treffer)) if len(treffer) == 1 else None


#: Welche Kommune in welcher liegt (Kind -> Eltern), nur für den Partei-Merge.
#: Gewählt wird man nur, wo man wohnt: ein Kreistagsmitglied sitzt auch im Rat
#: seiner Gemeinde, zwei Nachbargemeinden mit einer gleichnamigen CDU-Person sind
#: zwei Menschen. Kreisfrei und damit hier nicht eingetragen: Wilhelmshaven.
#: Ohne Kreistag im Bestand: Nordfriesland, Kreis Pinneberg, Kreis Steinburg,
#: das Emsland und Friesland.
LIEGT_IN = {
    **{s: "lkos" for s in (
        "badessen", "badlaer", "badrothenfelde", "belm",
        "bersenbrueck", "bohmte", "bramsche", "fuerstenau",
        "georgsmarienhuette", "glandorf", "hilter", "melle",
        "neuenkirchen")},
    **{s: "lkaurich" for s in (
        "aurich", "dornum", "norden", "norderney")},
}

#: Kommunen, die bewusst in keiner anderen des Bestands liegen (s. oben). Jede
#: Kommune steht in `LIEGT_IN`, ist dort Elternteil oder steht hier; eine neue
#: muss sich entscheiden (Test `test_jede_kommune_liegt_in_oder_ist_bewusst_ohne_kreis`).
OHNE_KREIS = {
    "wilhelmshaven",
    # Friesland: kein Kreistag im Bestand
    "sande", "wangerland",
    # Nordfriesland: kein Kreistag im Bestand
    "amtsylt", "gemeindesylt",
    # Emsland: kein Kreistag im Bestand
    "papenburg",
    # Kreis Pinneberg und Kreis Steinburg: kein Kreistag im Bestand
    "uetersen", "itzehoeland",
}


def _ahnen(slug):
    out = []
    while slug in LIEGT_IN:
        slug = LIEGT_IN[slug]
        out.append(slug)
    return out


def _verschachtelt(a, b) -> bool:
    return a in _ahnen(b) or b in _ahnen(a)


def merge_persons(persons: list, overrides: dict = None) -> list:
    """Fuehrt RIS-Personen zu kanonischen Gruppen zusammen.

    persons: Liste von dicts mit mind. id, slug, name, fraktion; optional
    email, oparl_id, stadt, quelle, source_id, detail_url.
    overrides: {"force_same": [[id,id],...], "force_split": [[id,id],...]}.

    Rueckgabe: Liste von Gruppen, je:
      { "anchor": <kleinste member-id>, "members": [person...],
        "confidence": "manual"|"high"|"medium"|None,
        "basis": <Klartext-Grundlage>,
        "possible_matches": [ {"anchor", "norm_name", "reason"} ] }
    Gleiche, aber mehrdeutige Namen werden NICHT gemergt, sondern als
    possible_matches (Soft-Hinweis) gefuehrt.
    """
    overrides = overrides or {}
    # `or []`: eine leere YAML-Sektion (force_same:) liefert None -> nicht iterierbar.
    forbidden = {frozenset(pair) for pair in (overrides.get("force_split") or [])}
    forced = list(overrides.get("force_same") or [])

    by_id = {p["id"]: p for p in persons}
    ids = list(by_id)
    uf = _UnionFind(ids)
    union_reason = {}  # frozenset(pair) -> "high" | "medium" | "manual"
    comp_members = {pid: {pid} for pid in ids}  # aktueller Root -> Member-Menge

    def try_union(a, b, reason):
        """Vereinigt a,b — aber NUR wenn dadurch kein force_split-Paar (auch
        transitiv ueber Dritte) in dieselbe Komponente geriete."""
        ra, rb = uf.find(a), uf.find(b)
        if ra == rb:
            return
        sa, sb = comp_members[ra], comp_members[rb]
        if forbidden and any(frozenset((x, y)) in forbidden for x in sa for y in sb):
            return
        uf.union(a, b)
        root = uf.find(a)
        merged = sa | sb
        comp_members[root] = merged
        for old in (ra, rb):
            if old != root:
                comp_members.pop(old, None)
        union_reason[frozenset((a, b))] = reason

    name_key = {pid: normalize_name(by_id[pid]["name"]) for pid in ids}
    clusters = defaultdict(list)
    for pid in ids:
        clusters[name_key[pid]].append(pid)

    for norm, members in clusters.items():
        if not norm:
            continue
        # 1) Starkes Signal: gleiche E-Mail bzw. OParl-Person-ID
        for field in ("email", "oparl_id"):
            buckets = defaultdict(list)
            for pid in members:
                k = _strong_val(by_id[pid], field)
                if k:
                    buckets[k].append(pid)
            for group in buckets.values():
                for other in group[1:]:
                    try_union(group[0], other, "high")
        # 2) Gleicher Name + gleiche Fraktion: im selben Portal, oder wo ein
        # Mandat im anderen liegt (dieselbe Grenze wie 2b). Zwei Nachbarkommunen
        # mit einer gleichnamigen CDU-Person sind zwei Menschen.
        # Verbandsvertretungen fängt 2c.
        frak_buckets = defaultdict(list)
        for pid in members:
            fk = _norm_frak(by_id[pid].get("fraktion"))
            if fk:
                frak_buckets[fk].append(pid)
        for group in frak_buckets.values():
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    sa, sb = by_id[a]["slug"], by_id[b]["slug"]
                    if sa == sb or _verschachtelt(sa, sb):
                        try_union(a, b, "medium")
        # 2b) Gleicher Name + gleiche Partei, das eine Mandat im anderen
        # enthalten (LIEGT_IN): dieselbe Fraktion, je Portal anders geschrieben
        # („FDP-Fraktion" im Kreistag, „FDP" in Bad Laer).
        # Ohne Partei-Fraktion zählt die Partei selbst: ein Ratsmitglied kann
        # „Fraktionslos" sein und trotzdem die Partei CDU tragen.
        wurzel = {pid: partei_wurzel(by_id[pid].get("fraktion"))
                  or partei_wurzel(by_id[pid].get("partei")) for pid in members}
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                if (wurzel[a] and wurzel[a] == wurzel[b]
                        and _verschachtelt(by_id[a]["slug"], by_id[b]["slug"])):
                    try_union(a, b, "medium")
        # 2c) Ein Portal, in dem die Person NUR als Verbandsvertreterin steht
        # (Zweckverbände listen die Bürgermeister fremder Ämter), zeigt auf die
        # EINE Person gleichen Namens im Gebiet mit eigenem Mandat. Gibt es zwei
        # oder keine, bleibt der Gast-Eintrag für sich.
        je_gebiet = defaultdict(lambda: ([], []))
        for pid in members:
            gebiet = by_id[pid].get("gebiet")
            if gebiet:
                je_gebiet[gebiet][bool(by_id[pid].get("nur_verband"))].append(pid)
        for heim, gast in je_gebiet.values():
            if gast and len({uf.find(h) for h in heim}) == 1:
                for g in gast:
                    # Eine andere Partei am Gast-Eintrag ist ein anderer Mensch.
                    if wurzel[g] and wurzel[heim[0]] and wurzel[g] != wurzel[heim[0]]:
                        continue
                    try_union(heim[0], g, "medium")

    # 3) Manuelle Zusammenfuehrung (Override)
    for pair in forced:
        a, b = pair[0], pair[1]
        if a in by_id and b in by_id:
            try_union(a, b, "manual")

    comps = defaultdict(list)
    for pid in ids:
        comps[uf.find(pid)].append(pid)

    # Name -> beteiligte Komponenten-Roots (fuer Soft-Hinweise)
    name_roots = defaultdict(set)
    for pid in ids:
        if name_key[pid]:
            name_roots[name_key[pid]].add(uf.find(pid))

    groups = []
    for root, member_ids in comps.items():
        member_ids = sorted(member_ids)
        anchor = member_ids[0]
        conf = _confidence(member_ids, union_reason)
        basis = _basis(conf, member_ids, by_id)
        pm = _possible_matches(member_ids, name_key, name_roots, comps, root)
        groups.append({
            "anchor": anchor,
            "members": [by_id[m] for m in member_ids],
            "confidence": conf,
            "basis": basis,
            "possible_matches": pm,
        })
    groups.sort(key=lambda g: g["anchor"])
    return groups


def _confidence(member_ids, union_reason):
    """Confidence einer Gruppe = die SCHWAECHSTE ihrer Verbindungs-Kanten.

    Union-Find baut einen Spannbaum (jede aufgezeichnete Kante verbindet zwei
    zuvor getrennte Komponenten) -> jede Kante ist eine Bruecke. Die Gruppe ist
    darum nur so vertrauenswuerdig wie ihre schwaechste noetige Kante. So gibt sich
    eine Gruppe, die A(Name+Fraktion) ueber B an C(E-Mail) kettet, ehrlich als
    'medium' aus statt faelschlich als 'high' (Review-Caveat Phase 2)."""
    if len(member_ids) == 1:
        return None
    s = set(member_ids)
    reasons = {r for pair, r in union_reason.items() if pair <= s}
    for level in ("medium", "high", "manual"):   # schwaechste zuerst
        if level in reasons:
            return level
    return "medium"


def _basis(conf, member_ids, by_id):
    if conf is None:
        return "Einzelquelle"
    if conf == "manual":
        return "Manuell zusammengeführt (Override)"
    if conf == "high":
        # welches starke Signal? E-Mail bevorzugt vor OParl-ID
        for field, label in (("email", "Gleiche E-Mail-Adresse"),
                             ("oparl_id", "Gleiche OParl-Person-ID")):
            seen = {}
            for m in member_ids:
                v = _strong_val(by_id[m], field)
                if v and v in seen:
                    return label
                if v:
                    seen[v] = m
        return "Starkes Signal (E-Mail/OParl-ID)"
    # medium: Name + Fraktion
    frak = next((by_id[m].get("fraktion") for m in member_ids
                 if by_id[m].get("fraktion")), None)
    return f"Gleicher Name + Fraktion ({frak})" if frak else "Gleicher Name"


def _mint_id(anchor: str) -> str:
    """Deterministische kanonische ID aus dem Gruppen-Anker (kein Random/Datum)."""
    return "p-" + hashlib.sha1(anchor.encode("utf-8")).hexdigest()[:12]


def assign_canonical_ids(groups: list, existing: dict = None) -> dict:
    """Vergibt jeder Gruppe eine stabile canonical_id und schreibt sie in
    group["canonical_id"]. `existing` ist die persistente Registry
    (person_id -> canonical_id) aus einem frueheren Lauf; vorhandene IDs werden
    wiederverwendet, damit geteilte Links nicht verrotten.

    Rueckgabe: neue Registry (person_id -> canonical_id), deterministisch.
    """
    existing = dict(existing or {})
    registry = {}
    claimed = set()
    # Deterministisch nach Anker, damit die Vergabe unabhaengig von der
    # Gruppen-Reihenfolge ist. Eine bereits vergebene canonical_id darf in
    # DIESEM Lauf nicht ein zweites Mal vergeben werden — sonst wuerden zwei
    # (z.B. per force_split getrennte) Personen dieselbe Datei ueberschreiben.
    for g in sorted(groups, key=lambda x: x["anchor"]):
        member_ids = [m["id"] for m in g["members"]]
        prior = [c for c in sorted({existing[m] for m in member_ids if m in existing})
                 if c not in claimed]
        cid = prior[0] if prior else _mint_id(g["anchor"])
        while cid in claimed:  # nur bei (praktisch unmoeglicher) Hash-Kollision
            cid = _mint_id(cid + "#")
        claimed.add(cid)
        g["canonical_id"] = cid
        for m in member_ids:
            registry[m] = cid
    return registry


def _possible_matches(member_ids, name_key, name_roots, comps, root):
    names = {name_key[m] for m in member_ids if name_key[m]}
    out = {}
    for nm in names:
        for other_root in name_roots.get(nm, ()):
            if other_root == root:
                continue
            other_anchor = min(comps[other_root])
            out[other_anchor] = {
                "anchor": other_anchor, "norm_name": nm,
                "reason": "Gleicher Name, andere oder fehlende Fraktion. Evtl. dieselbe Person.",
            }
    return sorted(out.values(), key=lambda x: x["anchor"])
