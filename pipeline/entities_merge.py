"""Deterministischer Merge-Pass des Entitäten-Registers (Feature „Themen").

Reine Funktionen, kein I/O: baut aus den Roh-Extraktionen (data/entities-raw.json,
je Doc die LLM-Entitäten) + den Doc-Metadaten (aus explorer.json/sitzungen.json,
von build_entities zusammengestellt) das kanonische Register:

  (index_obj, {entity_id: entity_obj}, bydoc_obj)
  = entities-index.json, entities/<id>.json, entities-bydoc.json.

Entity-Identität: entity_id = "e-" + sha1("typ|scope|normkey")[:12] — stabil über
Läufe. Scope: bauprojekt/bplan/ort/projekt sind PRO slug eigene Entitäten
(Namenskollisionen zwischen Kommunen), person/organisation/fraktion global.
Der Merge-Key ist der normierte kanonisch-Name, für organisation/fraktion mit
zusätzlichem Suffix-/Präfix-Stripping (Rechtsformen bzw. "-Fraktion"/"SG-").
"""
import hashlib
import unicodedata


def norm(s: str) -> str:
    """Normierter Merge-Schlüssel: NFKD -> lower -> Satzzeichen/Anführungszeichen
    zu Space -> Whitespace kollabieren."""
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = "".join(" " if c in "„“”\"'’‚‘.,;:()-–—/" else c for c in s)
    return " ".join(s.split())


# Diese Typen sind pro Kommune (slug) eigene Entitäten — "Grundschule Nordheide"
# kann in zwei Kommunen existieren. person/organisation/fraktion sind global.
_SLUG_SCOPED = {"bauprojekt", "bplan", "ort", "projekt"}

# Rechtsform-Suffixe (bereits durch norm() gelaufen, längste zuerst): "X GmbH"
# und "X" sind dieselbe Organisation; der ANZEIGE-Name behält die Rechtsform
# (längste Variante bei Gleichstand, s. _display_name).
_ORG_SUFFIXES = sorted(
    (norm(s) for s in ("GmbH & Co. KG", "GmbH", "mbH", "gGmbH", "e. V.", "e.V.",
                       "AG", "KG", "Wirtschaftsprüfungsgesellschaft")),
    key=len, reverse=True)


def _strip_org_suffixes(key: str) -> str:
    """Entfernt Rechtsform-Suffixe vom normierten Organisations-Key (iterativ,
    z.B. "... verwaltungs gmbh & co kg"). Nie bis zum leeren String."""
    changed = True
    while changed:
        changed = False
        for suffix in _ORG_SUFFIXES:
            if key.endswith(" " + suffix):
                key = key[:-len(suffix) - 1].rstrip()
                changed = True
    return key


# Titel/Anreden, die vor dem Personen-Vergleich fallen (norm()-Form).
_TITEL = {"dr", "prof", "herr", "frau", "herrn"}


def _person_key(kanonisch: str) -> str:
    """Vergleichs-Key für Personennamen: "Nachname, Vorname" wird VOR norm()
    umgedreht (danach ist das Komma weg), Titel/Anreden werden gestrippt.
    Nachname-only ("gez. Meyer") bleibt bewusst ein eigener Key — nie mit
    vollen Namen mergen (Präzision vor Recall)."""
    s = kanonisch or ""
    if s.count(",") == 1:
        nachname, vorname = s.split(",", 1)
        s = f"{vorname} {nachname}"
    return " ".join(w for w in norm(s).split() if w not in _TITEL)


def match_person(normkey: str, staedte, personen_index: list):
    """Eindeutiger Match eines Personen-Clusters gegen data/personen-index.json.

    Genau 1 Namens-Kandidat -> Match. Mehrere Kandidaten -> die Städte der
    Cluster-Dokumente entscheiden: Match nur, wenn GENAU EIN Kandidat eine
    davon in kommunen[] führt. Sonst None (Präzision vor Recall)."""
    candidates = [p for p in personen_index
                  if _person_key(p.get("name") or "") == normkey]
    if len(candidates) > 1:
        staedte = set(staedte)
        candidates = [p for p in candidates
                      if staedte & set(p.get("kommunen") or [])]
    return candidates[0] if len(candidates) == 1 else None


def _fraktion_key(key: str) -> str:
    """"CDU-Fraktion"/"CDU"/"SG-CDU-Fraktion" -> ein Key ("cdu"). norm() hat "-"
    schon zu Space gemacht; Kombi-Gruppen ("cdu uwg fdp") bleiben eigene Keys,
    weil nur das Suffix "fraktion" und das Präfix "sg" fallen."""
    if key.startswith("sg "):
        key = key[3:]
    if key.endswith(" fraktion"):
        key = key[:-len(" fraktion")]
    return key


def merge_key(typ: str, kanonisch: str) -> str:
    """Cluster-Schlüssel einer Nennung (normiert, typ-spezifisch gestrippt)."""
    if typ == "person":
        return _person_key(kanonisch)  # braucht den ROH-String (Komma-Form)
    key = norm(kanonisch)
    if typ == "organisation":
        return _strip_org_suffixes(key)
    if typ == "fraktion":
        return _fraktion_key(key)
    return key


def entity_id(typ: str, scope: str, normkey: str) -> str:
    """Stabile Entitäts-ID (deterministisch über Läufe)."""
    digest = hashlib.sha1(f"{typ}|{scope}|{normkey}".encode("utf-8")).hexdigest()
    return "e-" + digest[:12]


def _display_name(typ: str, variants: dict) -> str:
    """Anzeigename je Cluster: häufigste kanonisch-Variante, bei Gleichstand die
    längste (Determinismus-Fallback: alphabetisch). Ausnahme fraktion: die
    KÜRZESTE Variante ("CDU" statt "SG-CDU-Fraktion") — der Kurzname ist die
    redaktionell gewollte Anzeige."""
    if typ == "fraktion":
        return sorted(variants, key=lambda v: (len(v), v))[0]
    return sorted(variants, key=lambda v: (-variants[v], -len(v), v))[0]


def _doc_sort_key(doc: dict):
    # chronologisch absteigend, Determinismus über den pdf_key
    return ((doc.get("datum") or ""), doc.get("pdf_key") or "")


def build_registry(raw_docs: dict, doc_meta: dict, personen_index: list, *,
                   generated_at: str = None, since: str = None):
    """Baut das komplette Register aus raw + Doc-Metadaten (deterministisch).

    raw_docs: {text_key: {"entities": [{typ, text, kanonisch, rolle}], ...}}
              (der "docs"-Teil von entities-raw.json).
    doc_meta: {text_key: doc-Metadaten-dict} — nur Docs MIT Metadaten (= im
              aktuellen Fenster enumeriert) landen im Register; raw bleibt
              darüber hinaus reiner LLM-Cache.
    personen_index: data/personen-index.json (für person_id-Matches).

    Rückgabe: (index_obj, {entity_id: entity_obj}, bydoc_obj).
    """
    # 1. Nennungen zu Clustern gruppieren: entity_id -> Vorkommen je Doc.
    clusters = {}
    for text_key, extraction in raw_docs.items():
        meta = doc_meta.get(text_key)
        if meta is None:
            continue  # nicht (mehr) im Fenster -> raw ist nur Cache
        for ent in (extraction.get("entities") or []):
            typ = ent.get("typ")
            kanonisch = ent.get("kanonisch") or ent.get("text")
            if not typ or not kanonisch:
                continue
            key = merge_key(typ, kanonisch)
            if not key:
                continue
            scope = (meta.get("slug") or "") if typ in _SLUG_SCOPED else ""
            eid = entity_id(typ, scope, key)
            cluster = clusters.setdefault(eid, {"typ": typ, "key": key, "occ": {}})
            cluster["occ"].setdefault(text_key, []).append(ent)

    # 2. Pro Cluster Anzeigename/Aliase/Docs/Städte ableiten.
    index_entities, details, bydoc_docs = [], {}, {}
    for eid in sorted(clusters):
        cluster = clusters[eid]
        typ = cluster["typ"]
        variants = {}      # kanonisch-Variante -> Häufigkeit
        observed = set()   # alle kanonisch-/text-Nennungen (für aliase)
        for ents in cluster["occ"].values():
            for ent in ents:
                kanonisch = ent.get("kanonisch") or ent.get("text")
                variants[kanonisch] = variants.get(kanonisch, 0) + 1
                observed.add(kanonisch)
                if ent.get("text"):
                    observed.add(ent["text"])
        docs = []
        for text_key, ents in cluster["occ"].items():
            meta = doc_meta[text_key]
            mentions = []
            person_rolle = None
            for ent in ents:
                if ent.get("text") and ent["text"] not in mentions:
                    mentions.append(ent["text"])
                if typ == "person" and person_rolle is None:
                    person_rolle = ent.get("rolle")
            docs.append({**meta, "mentions": mentions,
                         "person_rolle": person_rolle})
        docs.sort(key=_doc_sort_key, reverse=True)
        staedte = sorted({d.get("stadt") for d in docs if d.get("stadt")})

        # Anzeigename = häufigste Variante; bei eindeutigem Registry-Match
        # gewinnen Registry-Name + canonical_id (person_id).
        name = _display_name(typ, variants)
        person_id = None
        if typ == "person":
            match = match_person(cluster["key"], staedte, personen_index)
            if match is not None:
                person_id = match.get("canonical_id")
                name = match.get("name") or name

        aliase = sorted(v for v in observed if v != name)
        letztes_datum = max((d.get("datum") or "" for d in docs), default="") or None

        index_entities.append({"id": eid, "typ": typ, "name": name,
                               "staedte": staedte, "n_docs": len(docs),
                               "person_id": person_id,
                               "letztes_datum": letztes_datum})
        details[eid] = {"id": eid, "typ": typ, "name": name, "aliase": aliase,
                        "person_id": person_id, "staedte": staedte, "docs": docs}
        for doc in docs:
            bydoc_docs.setdefault(doc["pdf_key"], []).append(
                {"id": eid, "typ": typ, "name": name,
                 "mentions": doc["mentions"], "person_id": person_id})

    index_obj = {"generated_at": generated_at, "since": since,
                 "entities": index_entities}
    bydoc_obj = {"generated_at": generated_at,
                 "docs": {k: bydoc_docs[k] for k in sorted(bydoc_docs)}}
    return index_obj, details, bydoc_obj
