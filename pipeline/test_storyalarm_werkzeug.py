"""Werkzeuge des Recherche-Agenten (Stufe 2) gegen eine winzige FTS5-DB."""
import json

import pytest

import build_fulltext_db as bfd
import storyalarm_werkzeug as wz

BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


def _zeile(i, doc_id, slug, body, *, nummer=None, betreff="", rolle="vorlage", label="Vorlage",
           sitzungsdatum=None, sitzung_id=None, gremium=None, pdf=None):
    return {"id": i, "doc_id": doc_id, "slug": slug, "stadt": "Musterstadt", "vorlagennummer": nummer,
            "betreff": betreff, "rolle": rolle, "label": label, "body": body,
            "detail_url": None, "pdf_view_url": pdf, "gremium": gremium,
            "sitzungsdatum": sitzungsdatum, "sitzung_id": sitzung_id}


LANG = "Vorspann. " * 2000 + "Am Ende steht die Stadtbibliothek mit 5.280.000,00 €."

ZEILEN = [
    _zeile(1, "DS_2025_0559__00_vorlage", "musterstadt",
           "Der Baubeschluss sah 3.640.000,00 € vor. Nach Abschluss der Planung werden nun "
           "4.620.000,00 € erwartet. Umbau der Stadtbibliothek.",
           nummer="DS/2025/0559", betreff="Mehrkosten Stadtbibliothek",
           pdf=f"{BASE}/musterstadt/vorlagen/DS_2025_0559/00_vorlage.pdf"),
    _zeile(2, "DS_2026_0741__02_Investitionsbericht", "musterstadt", LANG,
           nummer="DS/2026/0741", betreff="Investitionsbericht zum 30.06.2026", rolle="anlage",
           label="Investitionsbericht", pdf=f"{BASE}/musterstadt/vorlagen/DS_2026_0741/02_Investitionsbericht.pdf"),
    _zeile(3, "sitzung__rat-2025-09-23__protokoll", "musterstadt",
           "Stadtbibliothek. Abstimmungsergebnis: Einstimmig angenommen. Gegen die Stimme von Ratsfrau Krähenfeld.",
           rolle="protokoll", label="Protokoll öffentlich", sitzungsdatum="2025-09-23",
           sitzung_id="musterstadt:rat-2025-09-23", gremium="Rat der Stadt Musterstadt",
           pdf=f"{BASE}/musterstadt/sitzungen/rat-2025-09-23/protokoll.pdf"),
    _zeile(4, "3868__00_vorlage", "lkos", "Kreisumlage Stadtbibliothek im Landkreis.",
           nummer="3868", betreff="Kreisumlage"),
    _zeile(5, "3868__00_vorlage", "musterstadt", "", nummer="3868", betreff="Kreisumlage (leer)"),
]

EXPLORER = [
    {"id": "musterstadt:40559", "slug": "musterstadt", "stadt": "Musterstadt", "kommune": "Musterstadt",
     "vorlagennummer": "DS/2025/0559", "betreff": "Mehrkosten Stadtbibliothek",
     "vorlagenart": "Beschlussvorlage", "freigabedatum": "2025-09-05",
     "pdf_view_url": f"{BASE}/musterstadt/vorlagen/DS_2025_0559/00_vorlage.pdf",
     "dokumente": [{"rolle": "vorlage", "label": "Vorlage", "reihenfolge": 0,
                    "url": f"{BASE}/musterstadt/vorlagen/DS_2025_0559/00_vorlage.pdf"}],
     "beratungen": [{"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-09-23",
                     "status": "Entscheidung", "beschluss": "ungeändert beschlossen"}]},
    {"id": "musterstadt:40741", "slug": "musterstadt", "stadt": "Musterstadt", "kommune": "Musterstadt",
     "vorlagennummer": "DS/2026/0741", "betreff": "Investitionsbericht zum 30.06.2026",
     "vorlagenart": "Mitteilungsvorlage", "freigabedatum": "2026-07-14",
     "pdf_view_url": f"{BASE}/musterstadt/vorlagen/DS_2026_0741/00_vorlage.pdf",
     "dokumente": [{"rolle": "vorlage", "label": "Vorlage", "reihenfolge": 0,
                    "url": f"{BASE}/musterstadt/vorlagen/DS_2026_0741/00_vorlage.pdf"},
                   {"rolle": "anlage", "label": "Investitionsbericht", "reihenfolge": 2,
                    "url": f"{BASE}/musterstadt/vorlagen/DS_2026_0741/02_Investitionsbericht.pdf"}],
     "beratungen": []},
    {"id": "lkos:3868", "slug": "lkos", "stadt": "Landkreis Osnabrück", "kommune": "Landkreis Osnabrück",
     "vorlagennummer": "3868", "betreff": "Kreisumlage", "vorlagenart": "Beschlussvorlage",
     "freigabedatum": "2025-11-01", "dokumente": [], "beratungen": []},
]

STATUS = {"version": 3, "arten": [], "status": {
    "musterstadt:40559": {"ergebnis": "angenommen", "mehrheit": "einstimmig", "stufe": "protokoll",
                           "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-09-23",
                           "beleg": "Abstimmungsergebnis: Einstimmig angenommen",
                           "pdf_url": f"{BASE}/musterstadt/sitzungen/rat-2025-09-23/protokoll.pdf"}}}

PERSONEN = [
    {"canonical_id": "p-000000000001", "name": "Svenja Krähenfeld", "kommunen": ["Musterstadt"],
     "fraktion_je_kommune": {"Musterstadt": "Fraktion Liste Linde"}, "aktuell": True},
    {"canonical_id": "p-000000000002", "name": "Felix W. Probe", "kommunen": ["Musterstadt"], "aktuell": False},
    {"canonical_id": "p-000000000003", "name": "Felix W. Probe", "kommunen": ["Musterstadt"], "aktuell": True},
    {"canonical_id": "p-000000000004", "name": "Svenja Krähenfeld", "kommunen": ["Bramsche"]},
]


@pytest.fixture
def db(tmp_path):
    pfad = str(tmp_path / "mini.db")
    bfd._build_db(ZEILEN, pfad)
    return pfad


@pytest.fixture
def w(db):
    return wz.LokaleWerkzeuge(db, EXPLORER, STATUS, PERSONEN, lies_sidecar=lambda slug, docid: None,
                              slug="musterstadt")


def test_suche_liefert_treffer_mit_docid_vorlage_titel_datum_snippet(w):
    treffer = w.suche("Stadtbibliothek", "musterstadt")["treffer"]
    nach_docid = {t["docid"]: t for t in treffer}
    assert set(nach_docid) == {"DS_2025_0559__00_vorlage", "DS_2026_0741__02_Investitionsbericht",
                               "sitzung__rat-2025-09-23__protokoll"}
    v = nach_docid["DS_2025_0559__00_vorlage"]
    assert v["vorlage_id"] == "musterstadt:40559"
    assert v["titel"] == "Mehrkosten Stadtbibliothek"
    assert v["datum"] == "2025-09-05"
    assert "Stadtbibliothek" in v["snippet"]
    p = nach_docid["sitzung__rat-2025-09-23__protokoll"]
    assert p["sitzung_id"] == "musterstadt:rat-2025-09-23" and p["datum"] == "2025-09-23"
    assert p["vorlage_id"] is None


def test_suche_bleibt_in_der_kommune(w):
    docids = {t["docid"] for t in w.suche("Kreisumlage", "musterstadt")["treffer"]}
    assert docids == {"3868__00_vorlage"}
    assert all(t["slug"] == "musterstadt" for t in w.suche("Kreisumlage", "musterstadt")["treffer"])
    assert [t["slug"] for t in w.suche("Kreisumlage", "lkos")["treffer"]] == ["lkos"]


def test_suche_filtert_nach_zeitraum(w):
    treffer = w.suche("Stadtbibliothek", "musterstadt", von="2026-01-01")["treffer"]
    assert [t["docid"] for t in treffer] == ["DS_2026_0741__02_Investitionsbericht"]
    treffer = w.suche("Stadtbibliothek", "musterstadt", bis="2025-09-15")["treffer"]
    assert [t["docid"] for t in treffer] == ["DS_2025_0559__00_vorlage"]


def test_suche_ist_gegen_fts_syntax_gesichert(w):
    # Operatoren und Spaltenfilter im Suchtext wirken nicht; kein SQL-Fehler.
    assert w.suche('body:Stadtbibliothek OR "', "musterstadt")["treffer"] is not None
    assert w.suche("", "musterstadt")["treffer"] == []


def test_jeder_aufruf_steht_im_protokoll_mit_abfrage_und_trefferzahl(w):
    leer = w.suche("Fahrradparkhaus", "musterstadt", von="2022-01-01")
    voll = w.suche("Stadtbibliothek", "musterstadt")
    w.vorlage("musterstadt:40559")
    assert leer["treffer_gesamt"] == 0 and voll["treffer_gesamt"] == 3
    arten = [e["werkzeug"] for e in w.protokoll]
    assert arten == ["suche", "suche", "vorlage"]
    erste = w.protokoll[0]
    assert erste["treffer"] == 0
    assert erste["abfrage"] == leer["abfrage"]
    assert "Fahrradparkhaus" in erste["abfrage"] and "musterstadt" in erste["abfrage"]


@pytest.fixture
def gross(tmp_path):
    """Mehr Treffer als die Zählgrenze: 1001 alte, sehr relevante Protokolle und
    ein neues, kaum relevantes, das nach Relevanz hinter der Grenze landet."""
    zeilen = [_zeile(i, f"sitzung__{i}__protokoll", "musterstadt", "Radweg " * 30, rolle="protokoll",
                     sitzungsdatum="2020-01-01", sitzung_id=f"musterstadt:{i}")
              for i in range(1, wz.SUCHE_ZAEHLEN_BIS + 2)]
    zeilen.append(_zeile(5000, "sitzung__5000__protokoll", "musterstadt",
                         "Radweg einmal. " + "Füllwort ohne Bezug. " * 400, rolle="protokoll",
                         sitzungsdatum="2026-05-01", sitzung_id="musterstadt:5000"))
    pfad = str(tmp_path / "gross.db")
    bfd._build_db(zeilen, pfad)
    return wz.LokaleWerkzeuge(pfad, [], {}, [], slug="musterstadt")


def test_zeitfilter_greift_vor_der_zaehlgrenze(gross):
    # Codex-Befund: gefiltert wurde erst nach dem LIMIT; die vorhandene neue
    # Fundstelle verschwand, und die Suche galt als Nullsuche.
    r = gross.suche("Radweg", "musterstadt", von="2026-01-01")
    assert [t["docid"] for t in r["treffer"]] == ["sitzung__5000__protokoll"]
    assert r["treffer_gesamt"] == 1 and r["gekappt"] is False
    assert gross.protokoll[-1]["treffer"] == 1 and gross.protokoll[-1]["gekappt"] is False


def test_gekappte_suche_meldet_das_auch_im_protokoll(gross):
    r = gross.suche("Radweg", "musterstadt")
    assert r["gekappt"] is True and r["treffer_gesamt"] == wz.SUCHE_ZAEHLEN_BIS
    assert gross.protokoll[-1]["gekappt"] is True and gross.protokoll[-1]["vollstaendig"] is False
    alt = gross.suche("Radweg", "musterstadt", bis="2019-12-31")
    assert alt["treffer_gesamt"] == 0 and alt["gekappt"] is False
    assert gross.protokoll[-1]["vollstaendig"] is True


def test_suche_ohne_abfrage_ist_unvollstaendig(w):
    w.suche("", "musterstadt")
    assert w.protokoll[-1]["treffer"] == 0 and w.protokoll[-1]["vollstaendig"] is False


def test_lies_gibt_ein_fenster_und_die_laenge(w):
    r = w.lies("DS_2026_0741__02_Investitionsbericht")
    assert r["laenge"] == len(LANG)
    assert r["text"] == LANG[:12000] and r["von"] == 0 and r["bis"] == 12000
    r2 = w.lies("DS_2026_0741__02_Investitionsbericht", von=len(LANG) - 60, bis=len(LANG) + 500)
    assert r2["text"].endswith("5.280.000,00 €.") and r2["bis"] == len(LANG)


def test_lies_bevorzugt_die_eigene_kommune_bei_gleicher_docid(w):
    assert w.lies("3868__00_vorlage")["text"] == ""
    assert "Landkreis" in w.lies("3868__00_vorlage", slug="lkos")["text"]


def test_lies_faellt_auf_den_sidecar_zurueck_und_meldet_unbekanntes(db):
    w = wz.LokaleWerkzeuge(db, EXPLORER, STATUS, PERSONEN,
                           lies_sidecar=lambda slug, docid: "aus dem Sidecar" if docid == "neu__00" else None,
                           slug="musterstadt")
    assert w.lies("neu__00")["text"] == "aus dem Sidecar"
    assert w.lies("gibtsnicht")["fehler"]


def test_volltext_fuer_die_pruefung_ist_ungekuerzt_und_nicht_im_protokoll(w):
    assert w.volltext("DS_2026_0741__02_Investitionsbericht") == LANG
    assert w.volltext("gibtsnicht") is None
    assert w.protokoll == []


def test_vorlage_liefert_betreff_art_beratung_anlagen(w):
    v = w.vorlage("musterstadt:40741")
    assert v["betreff"] == "Investitionsbericht zum 30.06.2026"
    assert v["art"] == "Mitteilungsvorlage" and v["freigabe"] == "2026-07-14"
    assert v["docids"] == ["DS_2026_0741__00_vorlage", "DS_2026_0741__02_Investitionsbericht"]
    assert v["pdf_url"].endswith("DS_2026_0741/00_vorlage.pdf")
    assert v["vorlagennummer"] == "DS/2026/0741"


def test_vorlage_nimmt_auch_die_vorlagennummer(w):
    assert w.vorlage("DS/2025/0559")["vorlage_id"] == "musterstadt:40559"
    assert w.vorlage("musterstadt:999")["fehler"]


def test_beschluss_aus_dem_beschluss_status(w):
    b = w.beschluss("musterstadt:40559")
    assert b["ergebnis"] == "angenommen" and b["beleg"].startswith("Abstimmungsergebnis")
    assert w.beschluss("musterstadt:40741")["ergebnis"] is None


def test_personen_nur_eindeutig_und_in_der_kommune(w):
    g = w.personen("Krähenfeld, Svenja", "musterstadt")
    assert g["person_id"] == "p-000000000001" and g["fraktion"] == "Fraktion Liste Linde"
    mehrdeutig = w.personen("Felix W. Probe", "musterstadt")
    assert mehrdeutig["person_id"] is None and mehrdeutig["kandidaten"] == 2
    assert w.personen("Niemand", "musterstadt")["person_id"] is None


def test_dokument_liefert_herkunft_einer_docid(w):
    d = w.dokument("DS_2026_0741__02_Investitionsbericht")
    assert d["vorlage_id"] == "musterstadt:40741" and d["pdf_url"].endswith("02_Investitionsbericht.pdf")
    s = w.dokument("sitzung__rat-2025-09-23__protokoll")
    assert s["sitzung_id"] == "musterstadt:rat-2025-09-23" and s["datum"] == "2025-09-23"


def test_werkzeug_aufruf_fuer_das_modell_faengt_fehler_ab(w):
    assert w.aufruf("suche", {"q": "Stadtbibliothek", "slug": "musterstadt", "von": None,
                              "bis": None, "limit": 2})["treffer_gesamt"] == 3
    schlank = w.aufruf("suche", {"q": "Stadtbibliothek", "slug": "musterstadt"})["treffer"]
    assert all("pdf_url" not in t and "slug" not in t and None not in t.values() for t in schlank)
    assert "fehler" in w.aufruf("gibtsnicht", {})
    assert "fehler" in w.aufruf("lies", {"docid": None})


def test_cli_gibt_json_aus_und_schreibt_das_protokoll(db, tmp_path, capsys):
    daten = tmp_path / "daten"
    daten.mkdir()
    (daten / "explorer.json").write_text(json.dumps(EXPLORER), encoding="utf-8")
    (daten / "beschluss-status.json").write_text(json.dumps(STATUS), encoding="utf-8")
    (daten / "personen-index.json").write_text(json.dumps(PERSONEN), encoding="utf-8")
    prot = tmp_path / "protokoll.jsonl"
    rc = wz.main([db, "--daten", str(daten), "--protokoll", str(prot), "--slug", "musterstadt",
                  "suche", "Stadtbibliothek", "--von", "2026-01-01"])
    assert rc == 0
    aus = json.loads(capsys.readouterr().out)
    assert [t["docid"] for t in aus["treffer"]] == ["DS_2026_0741__02_Investitionsbericht"]
    wz.main([db, "--daten", str(daten), "--protokoll", str(prot), "--slug", "musterstadt", "lies",
             "DS_2025_0559__00_vorlage", "--bis", "40"])
    assert len(json.loads(capsys.readouterr().out)["text"]) == 40
    zeilen = [json.loads(z) for z in prot.read_text(encoding="utf-8").splitlines()]
    assert [z["werkzeug"] for z in zeilen] == ["suche", "lies"]
    assert zeilen[0]["treffer"] == 1
