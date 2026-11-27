"""Tests für die reine Merge-Logik des Entitäten-Registers (entities_merge.py).

Kein Netz/GCS/LLM: build_registry läuft gegen handgebaute raw-Extraktionen
(Schema von data/entities-raw.json) + Doc-Metadaten + einen Mini-Personen-Index.
"""
import entities_merge as em


def _meta(pdf_key, *, slug="lindental", stadt="Eichendorf",
          kommune="Samtgemeinde Lindental", datum="2025-11-20",
          betreff="Irgendein Betreff", label="Vorlage", rolle="vorlage",
          art="vorlage", vorlage_id="lindental:1", vorlagennummer="BV-69/2025",
          sitzung_id=None, gremium=None):
    return {"pdf_key": pdf_key,
            "pdf_url": f"https://storage.googleapis.com/example-ratsmonitor-data/{pdf_key}",
            "slug": slug, "stadt": stadt, "kommune": kommune, "datum": datum,
            "betreff": betreff, "label": label, "rolle": rolle, "art": art,
            "vorlage_id": vorlage_id, "vorlagennummer": vorlagennummer,
            "sitzung_id": sitzung_id, "gremium": gremium}


def _raw(entities):
    return {"entities": entities,
            "extracted_at": "2026-07-09T14:00:00+00:00",
            "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def test_build_registry_merges_same_kanonisch_across_docs():
    raw = {
        "lindental/text/BV-69__00_vorlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Neubau einer Grundschule Nordheide",
             "kanonisch": "Grundschule Nordheide", "rolle": None}]),
        "lindental/text/BV-70__00_vorlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Grundschule Nordheide mit Schulsporthalle",
             "kanonisch": "Grundschule Nordheide", "rolle": None}]),
    }
    meta = {
        "lindental/text/BV-69__00_vorlage.txt": _meta(
            "lindental/vorlagen/BV-69/00_vorlage.pdf", stadt="Eichendorf",
            datum="2025-11-20"),
        "lindental/text/BV-70__00_vorlage.txt": _meta(
            "lindental/vorlagen/BV-70/00_vorlage.pdf", stadt="Probehain",
            datum="2026-06-25", vorlage_id="lindental:2"),
    }

    index, details, bydoc = em.build_registry(raw, meta, [])

    assert len(index["entities"]) == 1
    e = index["entities"][0]
    assert e["typ"] == "bauprojekt"
    assert e["name"] == "Grundschule Nordheide"
    assert e["n_docs"] == 2
    assert e["staedte"] == ["Eichendorf", "Probehain"]
    assert e["person_id"] is None
    assert e["letztes_datum"] == "2026-06-25"

    det = details[e["id"]]
    assert det["id"] == e["id"]
    assert sorted(det["aliase"]) == ["Grundschule Nordheide mit Schulsporthalle",
                                     "Neubau einer Grundschule Nordheide"]
    assert det["staedte"] == ["Eichendorf", "Probehain"]
    assert len(det["docs"]) == 2
    # chronologisch absteigend, Doc-Metadaten durchgereicht + mentions je Doc
    d0, d1 = det["docs"]
    assert d0["pdf_key"] == "lindental/vorlagen/BV-70/00_vorlage.pdf"
    assert d0["datum"] == "2026-06-25"
    assert d0["mentions"] == ["Grundschule Nordheide mit Schulsporthalle"]
    assert d0["person_rolle"] is None
    assert d1["pdf_key"] == "lindental/vorlagen/BV-69/00_vorlage.pdf"
    assert d1["mentions"] == ["Neubau einer Grundschule Nordheide"]


def test_scope_bauprojekt_per_slug_but_organisation_global():
    # Gleicher Name in 2 Kommunen: bauprojekt bleibt getrennt (Namenskollision),
    # organisation wird kommunenübergreifend zusammengeführt.
    raw = {
        "lindental/text/A__00_vorlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Grundschule Nordheide",
             "kanonisch": "Grundschule Nordheide", "rolle": None},
            {"typ": "organisation", "text": "PQRS GmbH",
             "kanonisch": "PQRS GmbH", "rolle": None}]),
        "melle/text/B__00_vorlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Grundschule Nordheide",
             "kanonisch": "Grundschule Nordheide", "rolle": None},
            {"typ": "organisation", "text": "PQRS GmbH",
             "kanonisch": "PQRS GmbH", "rolle": None}]),
    }
    meta = {
        "lindental/text/A__00_vorlage.txt": _meta(
            "lindental/vorlagen/A/00_vorlage.pdf", slug="lindental"),
        "melle/text/B__00_vorlage.txt": _meta(
            "melle/vorlagen/B/00_vorlage.pdf", slug="melle", stadt="Melle"),
    }

    index, details, _ = em.build_registry(raw, meta, [])

    bauprojekte = [e for e in index["entities"] if e["typ"] == "bauprojekt"]
    orgs = [e for e in index["entities"] if e["typ"] == "organisation"]
    assert len(bauprojekte) == 2
    assert all(e["n_docs"] == 1 for e in bauprojekte)
    assert len(orgs) == 1
    assert orgs[0]["n_docs"] == 2
    assert orgs[0]["staedte"] == ["Eichendorf", "Melle"]


def test_organisation_variants_merge_on_rechtsform_not_on_zusatz():
    raw = {
        "lindental/text/A__00_vorlage.txt": _raw([
            {"typ": "organisation", "text": "Wellenhof Bäderbetriebsgesellschaft mbH",
             "kanonisch": "Wellenhof Bäderbetriebsgesellschaft mbH", "rolle": None},
            {"typ": "organisation", "text": "Sicht.Weise",
             "kanonisch": "Sicht.Weise", "rolle": None}]),
        "lindental/text/B__00_vorlage.txt": _raw([
            {"typ": "organisation", "text": "Wellenhof Bäderbetriebsgesellschaft",
             "kanonisch": "Wellenhof Bäderbetriebsgesellschaft", "rolle": None},
            {"typ": "organisation", "text": "KLAR.Blick Beratung",
             "kanonisch": "KLAR.Blick Beratung", "rolle": None}]),
    }
    meta = {
        "lindental/text/A__00_vorlage.txt": _meta("lindental/vorlagen/A/00_vorlage.pdf"),
        "lindental/text/B__00_vorlage.txt": _meta("lindental/vorlagen/B/00_vorlage.pdf"),
    }

    index, details, _ = em.build_registry(raw, meta, [])

    by_name = {e["name"]: e for e in index["entities"]}
    # Rechtsform-Suffix wird für den Merge-Key gestrippt -> EINE Entität;
    # Anzeigename bei Gleichstand die längste Variante (behält Rechtsform).
    baeder = by_name["Wellenhof Bäderbetriebsgesellschaft mbH"]
    assert baeder["n_docs"] == 2
    assert "Wellenhof Bäderbetriebsgesellschaft" in \
        details[baeder["id"]]["aliase"]
    # Namens-ZUSATZ ("Beratung") ist keine Rechtsform -> bleibt getrennt.
    assert "Sicht.Weise" in by_name
    assert "KLAR.Blick Beratung" in by_name


def test_fraktion_variants_merge_to_short_name_but_kombi_stays_separate():
    raw = {
        "lindental/text/A__00_vorlage.txt": _raw([
            {"typ": "fraktion", "text": "CDU-Fraktion",
             "kanonisch": "CDU-Fraktion", "rolle": None},
            {"typ": "fraktion", "text": "CDU/UWG/FDP",
             "kanonisch": "CDU/UWG/FDP", "rolle": None}]),
        "lindental/text/B__00_vorlage.txt": _raw([
            {"typ": "fraktion", "text": "CDU", "kanonisch": "CDU", "rolle": None}]),
        "lindental/text/C__00_vorlage.txt": _raw([
            {"typ": "fraktion", "text": "SG-CDU-Fraktion",
             "kanonisch": "SG-CDU-Fraktion", "rolle": None}]),
    }
    meta = {
        "lindental/text/A__00_vorlage.txt": _meta("lindental/vorlagen/A/00_vorlage.pdf"),
        "lindental/text/B__00_vorlage.txt": _meta("lindental/vorlagen/B/00_vorlage.pdf"),
        "lindental/text/C__00_vorlage.txt": _meta("lindental/vorlagen/C/00_vorlage.pdf"),
    }

    index, details, _ = em.build_registry(raw, meta, [])

    fraktionen = {e["name"]: e for e in index["entities"]}
    assert set(fraktionen) == {"CDU", "CDU/UWG/FDP"}
    cdu = fraktionen["CDU"]
    assert cdu["n_docs"] == 3                       # A + B + C zusammengeführt
    assert sorted(details[cdu["id"]]["aliase"]) == ["CDU-Fraktion",
                                                    "SG-CDU-Fraktion"]
    assert fraktionen["CDU/UWG/FDP"]["n_docs"] == 1  # Kombi-Gruppe bleibt eigen


# Mini-Ausschnitt aus data/personen-index.json (Schema von s3personen).
_PERSONEN = [
    {"canonical_id": "p-0029fa342f31", "name": "Michael Brandner",
     "kommunen": ["Eichendorf"], "fraktionen": ["CDU"], "hat_foto": True},
    {"canonical_id": "p-aaaaaaaaaaaa", "name": "Hans Meyer",
     "kommunen": ["Melle"], "fraktionen": [], "hat_foto": False},
    {"canonical_id": "p-bbbbbbbbbbbb", "name": "Hans Meyer",
     "kommunen": ["Probehain"], "fraktionen": [], "hat_foto": False},
]


def test_person_match_exact_with_titel_and_comma_form():
    # "Dr. Michael Brandner" und "Brandner, Michael" clustern zu EINER Entität und
    # matchen eindeutig gegen das Register -> person_id + Registry-Anzeigename.
    raw = {
        "lindental/text/A__00_vorlage.txt": _raw([
            {"typ": "person", "text": "Herrn Dr. Michael Brandner",
             "kanonisch": "Dr. Michael Brandner", "rolle": "Bürgermeister"}]),
        "lindental/text/B__00_vorlage.txt": _raw([
            {"typ": "person", "text": "Brandner, Michael",
             "kanonisch": "Brandner, Michael", "rolle": None}]),
    }
    meta = {
        "lindental/text/A__00_vorlage.txt": _meta("lindental/vorlagen/A/00_vorlage.pdf"),
        "lindental/text/B__00_vorlage.txt": _meta("lindental/vorlagen/B/00_vorlage.pdf"),
    }

    index, details, _ = em.build_registry(raw, meta, _PERSONEN)

    assert len(index["entities"]) == 1
    e = index["entities"][0]
    assert e["typ"] == "person"
    assert e["name"] == "Michael Brandner"           # Registry-Name
    assert e["person_id"] == "p-0029fa342f31"
    det = details[e["id"]]
    assert det["person_id"] == "p-0029fa342f31"
    docs = {d["pdf_key"]: d for d in det["docs"]}
    assert docs["lindental/vorlagen/A/00_vorlage.pdf"]["person_rolle"] == "Bürgermeister"


def test_person_match_ambiguity_resolved_by_kommune_else_no_match():
    raw = {
        "melle/text/A__00_vorlage.txt": _raw([
            {"typ": "person", "text": "Hans Meyer",
             "kanonisch": "Hans Meyer", "rolle": None}]),
        "lindental/text/B__00_vorlage.txt": _raw([
            {"typ": "person", "text": "gez. Nowak",
             "kanonisch": "Nowak", "rolle": None}]),
    }
    meta = {
        # Zwei "Hans Meyer" im Register -> die Stadt des Dokuments entscheidet.
        "melle/text/A__00_vorlage.txt": _meta(
            "melle/vorlagen/A/00_vorlage.pdf", slug="melle", stadt="Melle"),
        # "Nowak" steht gar nicht im Register -> bleibt eigene Entität ohne Match.
        "lindental/text/B__00_vorlage.txt": _meta(
            "lindental/vorlagen/B/00_vorlage.pdf", stadt="Probehof"),
    }

    index, _, _ = em.build_registry(raw, meta, _PERSONEN)

    by_name = {e["name"]: e for e in index["entities"]}
    assert by_name["Hans Meyer"]["person_id"] == "p-aaaaaaaaaaaa"  # Melle-Kandidat
    assert by_name["Nowak"]["person_id"] is None


def test_bydoc_maps_pdf_key_to_all_entities_of_the_doc_with_mentions():
    raw = {
        "lindental/text/A__00_vorlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Neubau einer Grundschule Nordheide",
             "kanonisch": "Grundschule Nordheide", "rolle": None},
            {"typ": "organisation", "text": "PQRS GmbH, Berlin",
             "kanonisch": "PQRS GmbH", "rolle": None}]),
        "lindental/text/B__01_anlage.txt": _raw([
            {"typ": "bauprojekt", "text": "Grundschule Nordheide",
             "kanonisch": "Grundschule Nordheide", "rolle": None}]),
    }
    meta = {
        "lindental/text/A__00_vorlage.txt": _meta("lindental/vorlagen/A/00_vorlage.pdf"),
        "lindental/text/B__01_anlage.txt": _meta("lindental/vorlagen/B/01_anlage.pdf"),
    }

    _, _, bydoc = em.build_registry(raw, meta, [])

    assert set(bydoc["docs"]) == {"lindental/vorlagen/A/00_vorlage.pdf",
                                  "lindental/vorlagen/B/01_anlage.pdf"}
    a = {e["name"]: e for e in bydoc["docs"]["lindental/vorlagen/A/00_vorlage.pdf"]}
    assert set(a) == {"Grundschule Nordheide", "PQRS GmbH"}
    # mentions sind die Nennungen in DIESEM Dokument (PDF-Highlighting)
    assert a["Grundschule Nordheide"]["mentions"] == ["Neubau einer Grundschule Nordheide"]
    assert a["Grundschule Nordheide"]["typ"] == "bauprojekt"
    assert a["Grundschule Nordheide"]["person_id"] is None
    assert a["Grundschule Nordheide"]["id"].startswith("e-")
    b = bydoc["docs"]["lindental/vorlagen/B/01_anlage.pdf"]
    assert b[0]["mentions"] == ["Grundschule Nordheide"]
    assert b[0]["id"] == a["Grundschule Nordheide"]["id"]


def test_entity_ids_deterministic_across_runs():
    # Zweimal bauen -> identische IDs (stabil für geteilte /themen/<id>-Links),
    # und die ID ist die dokumentierte sha1-Ableitung aus typ|scope|normkey.
    raw = {"lindental/text/A__00_vorlage.txt": _raw([
        {"typ": "bauprojekt", "text": "Neubau einer Grundschule Nordheide",
         "kanonisch": "Grundschule Nordheide", "rolle": None},
        {"typ": "organisation", "text": "PQRS GmbH, Berlin",
         "kanonisch": "PQRS GmbH", "rolle": None}])}
    meta = {"lindental/text/A__00_vorlage.txt": _meta(
        "lindental/vorlagen/A/00_vorlage.pdf")}

    index1, details1, _ = em.build_registry(raw, meta, [])
    index2, details2, _ = em.build_registry(raw, meta, [])

    ids1 = sorted(e["id"] for e in index1["entities"])
    ids2 = sorted(e["id"] for e in index2["entities"])
    assert ids1 == ids2
    assert set(details1) == set(details2)
    expected = em.entity_id("bauprojekt", "lindental", "grundschule nordheide")
    assert expected in ids1
    assert all(len(i) == 14 and i.startswith("e-") for i in ids1)


def test_person_match_stays_unmatched_when_kommune_cannot_disambiguate():
    raw = {"lindental/text/A__00_vorlage.txt": _raw([
        {"typ": "person", "text": "Hans Meyer",
         "kanonisch": "Hans Meyer", "rolle": None}])}
    # Probehof steht in KEINEM kommunen[] der beiden Kandidaten -> kein Match.
    meta = {"lindental/text/A__00_vorlage.txt": _meta(
        "lindental/vorlagen/A/00_vorlage.pdf", stadt="Probehof")}

    index, _, _ = em.build_registry(raw, meta, _PERSONEN)

    assert index["entities"][0]["person_id"] is None
