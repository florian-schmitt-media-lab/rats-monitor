"""Recherche-Agent (Storyalarm Stufe 2): Auftrag, Abschluss und Prüfung.

Die Laufzeit ist hier ein Fake; was ein echtes Modell zurückgibt, prüft
`storyalarm_recherche` genauso wie diese aufgezeichneten Dossiers."""
import copy
import json
import re

import pytest

import build_fulltext_db as bfd
import storyalarm_fund
import storyalarm_katalog
import storyalarm_recherche as rc
import storyalarm_werkzeug as wz
from test_storyalarm_werkzeug import EXPLORER, PERSONEN, STATUS, ZEILEN

HEUTE = "2026-10-12"
DOC = "DS_2025_0559__00_vorlage"
PROT = "sitzung__rat-2025-09-23__protokoll"


@pytest.fixture
def werkzeuge(tmp_path):
    pfad = str(tmp_path / "mini.db")
    bfd._build_db(ZEILEN, pfad)
    return wz.LokaleWerkzeuge(pfad, EXPLORER, STATUS, PERSONEN, slug="musterstadt", heute=HEUTE)


def beispiel(nr, titel):
    return {"id": storyalarm_fund.fund_id_testlauf(nr), "testlauf_nr": nr, "kategorie": "aufsicht",
            "signale": ["aufsichts_konflikt"], "staerke": "stark", "staerke_begruendung": "Belegt.",
            "titel": titel, "befund": f"Befund {nr}.", "kurz": None,
            "belege": [{"nr": 1, "zitat": f"Zitat {nr}", "quelle": "DS/2021/1", "docid": "x"}],
            "kontext": [{"art": "absatz", "text": "Kontext."}],
            "offen": [{"text": "Offen.", "frage_pressestelle": None}]}


KONTEXT = {"heute": HEUTE, "slug": "musterstadt", "kommune": "Musterstadt",
           "beispiele": [beispiel(4, "Kassenkredite: Aufsicht verlangt einen Sparplan"),
                         beispiel(11, "Hafenfest: zwei Ratsmitglieder stimmen quer")]}

KANDIDAT = {"id": "k-aaaaaaaaaaaa", "signal": "kostensprung", "slug": "musterstadt", "docid": DOC,
            "vorlage_id": "musterstadt:40559", "sitzung_id": None, "datum": "2025-09-05",
            "fundstelle": "Nach Abschluss der Planung werden nun 4.620.000,00 € erwartet.",
            "ausloeser": "Mehrkosten", "erkannt_am": HEUTE, "status": "offen", "details": {}}


def dossier(**extra):
    d = {
        "kategorie": "geld", "signale": ["kostensprung"], "staerke": "stark",
        "staerke_begruendung": "Beide Beträge stehen in der Vorlage.",
        "titel": "Stadtbibliothek: von 3,64 auf 4,62 Millionen Euro",
        "kurz": "Die Sanierung der Stadtbibliothek wird um 0,98 Millionen Euro teurer.",
        "kennzahl": "+27 %", "befund": "Die Kosten steigen.", "ereignis_am": "2025-09-23",
        "anker": {"vorlage_ids": ["musterstadt:40559", "musterstadt:geraten"]},
        "belege": [
            {"nr": 1, "zitat": "Nach Abschluss der Planung werden nun 4.620.000,00 € erwartet",
             "quelle": "DS/2025/0559", "hinweis": None, "docid": DOC, "vorlage_id": "musterstadt:999"},
            {"nr": 2, "zitat": "Der Baubeschluss sah 3.640.000,00 € vor",
             "quelle": "DS/2025/0559", "hinweis": None, "docid": DOC, "vorlage_id": None},
            {"nr": 3, "zitat": "Abstimmungsergebnis: Einstimmig angenommen",
             "quelle": "Protokoll", "hinweis": None, "docid": PROT, "vorlage_id": None},
        ],
        "verlauf": {"art": "kosten", "einheit": "EUR", "titel": "Gesamtkosten", "referenz": None,
                    "punkte": [
                        {"datum": "2025-09-23", "wert": 4620000, "label": "Ausschreibung",
                         "vorlage_id": "musterstadt:40559", "status": "beschlossen", "beleg_nr": 1},
                        {"datum": "2023-03-14", "wert": 3640000, "label": "Baubeschluss",
                         "vorlage_id": None, "status": "zitiert", "beleg_nr": 2},
                        {"datum": "2026-08-25", "wert": 12000000, "label": "erfunden",
                         "vorlage_id": None, "status": "kenntnis", "beleg_nr": 1}]},
        "kontext": [{"art": "absatz", "text": "Die Bibliothek wird größer — und die Kosten auch.", "titel": None,
                     "spalten": [], "zeilen": [], "beleg_nrs": []}],
        "offen": [
            {"text": "Warum stieg der Betrag?", "frage_pressestelle": "Warum stieg der Betrag?",
             "abwesenheit_geprueft": None},
            {"text": "Eine Folgevorlage steht nirgends.", "frage_pressestelle": "Kommt eine Folgevorlage?",
             "abwesenheit_geprueft": {"behauptung": "keine Folgevorlage",
                                      "abfrage": 'suche q="Folgevorlage" slug=musterstadt von=- bis=-',
                                      "treffer": 0}},
            {"text": "Ein Fahrradparkhaus steht nirgends.", "frage_pressestelle": "Was wurde aus dem Fahrradparkhaus?",
             "abwesenheit_geprueft": {"behauptung": "kein Fahrradparkhaus",
                                      "abfrage": 'suche q="Fahrradparkhaus" slug=musterstadt von=- bis=-',
                                      "treffer": 0}},
        ],
        "akten": [
            {"datum": "2025-09-23", "rolle": "protokoll", "titel": "Rat — Protokoll", "vorlage_id": None,
             "sitzung_id": "musterstadt:rat-2025-09-23", "docid": PROT},
            {"datum": "2025-09-05", "rolle": "vorlage", "titel": "Mehrkosten Stadtbibliothek",
             "vorlage_id": "musterstadt:40559", "sitzung_id": None, "docid": None},
        ],
        "beteiligte": [
            {"art": "person", "name": "Svenja Krähenfeld", "rolle_text": "Gegenstimme",
             "zitat": "Gegen die Stimme von Ratsfrau Krähenfeld", "beleg_nr": None},
            {"art": "gremium", "name": "Rat der Stadt Musterstadt", "rolle_text": "beschließt",
             "zitat": None, "beleg_nr": None},
        ],
    }
    d.update(extra)
    return d


class FakeLaufzeit:
    """Spielt eine aufgezeichnete Recherche ab: erst die Werkzeugaufrufe, dann das Dossier."""
    name = "openai"

    def __init__(self, dossier, aufrufe=(), abbruch=None, kosten=0.12):
        self.dossier, self.aufrufe, self.abbruch, self.kosten = dossier, aufrufe, abbruch, kosten
        self.auftraege = []

    def fuehre_aus(self, auftrag, werkzeuge, budget):
        self.auftraege.append(auftrag)
        for name, args in self.aufrufe:
            werkzeuge.aufruf(name, args)
        return {"dossier": copy.deepcopy(self.dossier), "abbruch": self.abbruch,
                "kosten_usd": self.kosten, "modell": "gpt-6-sol", "laufzeit": "openai",
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "aufrufe": len(self.aufrufe)}


SUCHE_FOLGE = ("suche", {"q": "Folgevorlage", "slug": "musterstadt"})


# --- baue_auftrag ---------------------------------------------------------------------

def _ohne_zitate(text):
    return re.sub(r"„[^“]*“", "", text)


def test_auftrag_traegt_regeln_beispiele_kandidat_und_version():
    a = rc.baue_auftrag(KANDIDAT, KONTEXT)
    assert a["modus"] == "neu" and a["prompt_version"] == rc.PROMPT_VERSION
    assert a["schema"] is rc.DOSSIER_SCHEMA
    assert "Kassenkredite: Aufsicht verlangt einen Sparplan" in a["system"]
    assert "Hafenfest: zwei Ratsmitglieder stimmen quer" in a["system"]
    assert KANDIDAT["fundstelle"] in a["user"] and DOC in a["user"]
    assert storyalarm_katalog.SIGNALE["kostensprung"]["frage"] in a["user"]
    for key in storyalarm_katalog.KATEGORIEN:
        assert key in a["system"]
    for stichwort in ("docid", "wörtlich", "abwesenheit_geprueft", "Pressestelle", "chronologisch",
                      "stark", "mittel", "Abstimmungssatz"):
        assert stichwort in a["system"], stichwort
    assert a["eingabe"] == KANDIDAT and a["id"] == KANDIDAT["id"]


def test_regeln_sind_positiv_formuliert():
    # Projekt-Lehre (Markup-Sidecar): ein Verbot im Prompt kostete 19 Pflicht-Fettungen.
    verbote = re.compile(r"\b(nicht|nie|niemals|kein|keine|keinen|keiner|verboten|unterlasse)\b", re.I)
    for regel in rc.REGELN:
        assert not verbote.search(_ohne_zitate(regel)), regel
    assert "—" not in "".join(rc.REGELN) and " – " not in "".join(rc.REGELN)


def test_auftrag_ist_rein_und_nimmt_den_eigenen_fund_nicht_als_beispiel():
    fund = {**beispiel(4, "Kassenkredite: Aufsicht verlangt einen Sparplan"), "slug": "musterstadt"}
    a1 = rc.baue_auftrag(fund, KONTEXT, modus="anreichern")
    a2 = rc.baue_auftrag(fund, KONTEXT, modus="anreichern")
    assert a1 == a2
    assert a1["schema"] is rc.ANREICHERN_SCHEMA and a1["id"] == fund["id"]
    beispielteil = a1["system"].split("MUSTER", 1)[1]
    assert "Kassenkredite" not in beispielteil
    assert "Hafenfest" in beispielteil


def test_anreichern_nennt_bestehende_belege_und_die_naechste_nummer():
    fund = beispiel(2, "Stadtbibliothek")
    fund["belege"].append({"nr": 2, "zitat": "Zweites", "quelle": "DS/2026/0741", "docid": "y"})
    a = rc.baue_auftrag(fund, KONTEXT, modus="anreichern")
    assert "Zitat 2" in a["user"] and "Zweites" in a["user"]
    assert "ab Nummer 3" in a["user"]


def test_unbekannter_modus_wirft():
    with pytest.raises(ValueError):
        rc.baue_auftrag(KANDIDAT, KONTEXT, modus="raten")


def test_beispiele_kommen_aus_dem_import(tmp_path):
    d = tmp_path / "funde" / "musterstadt"
    d.mkdir(parents=True)
    erste, zweite = rc.BEISPIEL_NRS
    for nr, titel in ((zweite, "Zweites"), (erste, "Erstes"), (3, "Drei")):
        f = {**beispiel(nr, titel), "herkunft": "testlauf"}
        (d / f"{f['id']}.json").write_text(json.dumps(f), encoding="utf-8")
    titel = [b["titel"] for b in rc.lade_beispiele(tmp_path)]
    assert titel == ["Erstes", "Zweites"]
    assert [b["titel"] for b in rc.lade_beispiele(tmp_path, ausser={storyalarm_fund.fund_id_testlauf(erste)})] \
        == ["Zweites"]


def test_schema_ist_strikt():
    def pruefe(node, pfad="$"):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, pfad
                assert set(node["required"]) == set(node["properties"]), pfad
            for k, v in node.items():
                pruefe(v, f"{pfad}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                pruefe(v, f"{pfad}[{i}]")
    for schema in (rc.DOSSIER_SCHEMA, rc.ANREICHERN_SCHEMA):
        pruefe(schema["schema"])
    props = rc.DOSSIER_SCHEMA["schema"]["properties"]
    assert not {"id", "slug", "herkunft", "erzeugt", "pruefung", "fassung"} & set(props)
    assert set(props["kategorie"]["enum"]) == set(storyalarm_katalog.KATEGORIEN)


# --- recherchiere: neu ----------------------------------------------------------------

def test_neuer_fund_wird_geprueft_und_mit_systemfeldern_versehen(werkzeuge):
    lz = FakeLaufzeit(dossier(), aufrufe=[SUCHE_FOLGE])
    r = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, lz, {"max_aufrufe": 25})
    f = r["fund"]
    assert r["verworfen"] is None and r["kosten_usd"] == 0.12
    assert f["id"] == storyalarm_fund.fund_id("musterstadt", "kostensprung", ["musterstadt:40559"])
    assert f["anker"]["vorlage_ids"] == ["musterstadt:40559"]
    assert f["herkunft"] == "nachtlauf" and f["bestand"] is False and f["gefunden_am"] == HEUTE
    assert f["slug"] == "musterstadt" and f["gebiet"] == "musterstadt" and f["v"] == 1
    assert f["erzeugt"]["stufe"] == 2 and f["erzeugt"]["laufzeit"] == "openai"
    assert f["erzeugt"]["modell"] == "gpt-6-sol" and f["erzeugt"]["prompt_version"] == rc.PROMPT_VERSION
    assert f["zuordnung"]["bestaetigt_durch"] == [KANDIDAT["id"]]
    # Vorlage und PDF kommen aus dem Index, nicht vom Modell.
    assert [b["nr"] for b in f["belege"]] == [1, 2, 3]
    assert f["pruefung"]["belege_verworfen"] == 0
    assert all(b["geprueft"] for b in f["belege"])
    assert f["belege"][0]["vorlage_id"] == "musterstadt:40559"
    assert f["belege"][0]["pdf_url"].endswith("DS_2025_0559/00_vorlage.pdf")


def test_ein_erfundenes_zitat_verwirft_den_ganzen_fund(werkzeuge):
    d = dossier()
    d["belege"][2]["zitat"] = "Der Rat hat die Kostensteigerung scharf kritisiert"
    r = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(d), {})
    assert r["fund"] is None and r["verworfen"]["grund"] == "Beleg verfehlt: Nr. 3"


def test_verlauf_nur_mit_zahlen_aus_dem_zitat_und_chronologisch(werkzeuge):
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(dossier()), {})["fund"]
    punkte = f["verlauf"]["punkte"]
    assert [p["wert"] for p in punkte] == [3640000, 4620000]
    assert [p["datum"] for p in punkte] == ["2023-03-14", "2025-09-23"]
    assert f["pruefung"]["bericht"]["verlauf_zahl_ohne_zitat"] == 1


def test_zahl_im_zitat():
    assert rc.zahl_im_zitat(4620000, "erwartet werden 4.620.000,00 €")
    assert rc.zahl_im_zitat(4.2, "4,2 Millionen Euro")
    assert rc.zahl_im_zitat(4200000, "rund 4,2 Mio. Euro mehr")
    assert rc.zahl_im_zitat(148, "ein Plus von 148 %")
    assert not rc.zahl_im_zitat(12000000, "erwartet werden 4.620.000,00 €")


def test_abwesenheit_gilt_nur_mit_protokollierter_suche_ohne_treffer(werkzeuge):
    lz = FakeLaufzeit(dossier(), aufrufe=[SUCHE_FOLGE])
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, lz, {})["fund"]
    folge, rad = f["offen"][1], f["offen"][2]
    assert folge["abwesenheit_geprueft"]["treffer"] == 0
    assert folge["abwesenheit_geprueft"]["geprueft_am"] == HEUTE
    assert folge["text"] == "Eine Folgevorlage steht nirgends."
    # Die Fahrradparkhaus-Suche lief nie: die Behauptung wird zur vorsichtigen Form.
    assert rad["abwesenheit_geprueft"] is None
    assert storyalarm_fund.VORSICHTIGE_FORM in rad["text"]


def test_abwesenheit_mit_treffern_gilt_nicht(werkzeuge):
    d = dossier()
    d["offen"][1]["abwesenheit_geprueft"]["abfrage"] = 'suche q="Stadtbibliothek" slug=musterstadt von=- bis=-'
    lz = FakeLaufzeit(d, aufrufe=[("suche", {"q": "Stadtbibliothek", "slug": "musterstadt"})])
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, lz, {})["fund"]
    assert f["offen"][1]["abwesenheit_geprueft"] is None


def test_abwesenheit_braucht_eine_vollstaendige_suche(werkzeuge):
    # Eine Abfrage, aus der keine Suche wird, hat null Treffer, ohne gesucht zu haben.
    d = dossier()
    d["offen"][1]["abwesenheit_geprueft"]["abfrage"] = 'suche q=" " slug=musterstadt von=- bis=-'
    lz = FakeLaufzeit(d, aufrufe=[("suche", {"q": " ", "slug": "musterstadt"})])
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, lz, {})["fund"]
    assert f["offen"][1]["abwesenheit_geprueft"] is None
    # Ein Protokoll ohne Angabe zur Vollständigkeit (alte CLI-Zeilen) zählt nicht.
    protokoll = [{"werkzeug": "suche", "abfrage": "x", "treffer": 0},
                 {"werkzeug": "suche", "abfrage": "y", "treffer": 0, "gekappt": True, "vollstaendig": False},
                 {"werkzeug": "suche", "abfrage": "z", "treffer": 0, "gekappt": False, "vollstaendig": True}]
    offen = [{"text": t, "abwesenheit_geprueft": {"behauptung": t, "abfrage": t, "treffer": 0}}
             for t in ("x", "y", "z")]
    bericht = {"abwesenheit_unbelegt": 0}
    geprueft = rc._abwesenheit_pruefen(offen, protokoll, HEUTE, bericht)
    assert [o["abwesenheit_geprueft"] is not None for o in geprueft] == [False, False, True]
    assert bericht["abwesenheit_unbelegt"] == 2


def test_akten_chronologisch_mit_pdf_aus_dem_index(werkzeuge):
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(dossier()), {})["fund"]
    assert [a["datum"] for a in f["akten"]] == ["2025-09-05", "2025-09-23"]
    assert f["akten"][0]["pdf_url"].endswith("DS_2025_0559/00_vorlage.pdf")
    assert f["akten"][1]["pdf_url"].endswith("rat-2025-09-23/protokoll.pdf")
    assert f["akten"][1]["titel"] == "Rat, Protokoll"


def test_person_bleibt_nur_mit_woertlichem_satz_und_bekommt_die_id_aus_dem_index(werkzeuge):
    d = dossier()
    d["belege"].append({"nr": 4, "zitat": "Gegen die Stimme von Ratsfrau Krähenfeld", "quelle": "Protokoll",
                        "hinweis": None, "docid": PROT, "vorlage_id": None})
    d["beteiligte"].append({"art": "person", "name": "Felix W. Probe", "rolle_text": "erfunden",
                            "zitat": "Probe stimmte dagegen", "beleg_nr": None})
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(d), {})["fund"]
    personen = [b for b in f["beteiligte"] if b["art"] == "person"]
    assert [p["name"] for p in personen] == ["Svenja Krähenfeld"]
    assert personen[0]["person_id"] == "p-000000000001"


def test_ohne_ueberlebenden_beleg_wird_verworfen(werkzeuge):
    d = dossier(belege=[{"nr": 1, "zitat": "Erfunden", "quelle": "x", "hinweis": None, "docid": DOC,
                         "vorlage_id": None}])
    r = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(d), {})
    assert r["fund"] is None and "Zitatprüfung" in r["verworfen"]["grund"]
    assert r["verworfen"]["kandidat_id"] == KANDIDAT["id"]


def test_abbruch_der_laufzeit_wird_verworfen_mit_grund(werkzeuge):
    r = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(None, abbruch="budget"), {})
    assert r["fund"] is None and r["verworfen"]["grund"] == "budget"
    assert r["verworfen"]["abbruch"] == "budget" and r["kosten_usd"] == 0.12


def test_mindestens_eine_pressefrage_aus_dem_katalog(werkzeuge):
    d = dossier()
    for o in d["offen"]:
        o["frage_pressestelle"] = None
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(d), {})["fund"]
    fragen = [o["frage_pressestelle"] for o in f["offen"] if o.get("frage_pressestelle")]
    assert fragen == [storyalarm_katalog.SIGNALE["kostensprung"]["frage"]]


def test_unbekannte_kategorie_und_signale_werden_bereinigt(werkzeuge):
    d = dossier(kategorie="sonstiges", signale=["erfunden", "eilentscheidung"])
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(d), {})["fund"]
    assert f["signale"] == ["kostensprung", "eilentscheidung"]
    assert f["kategorie"] == "geld"


def test_kurz_wird_auf_220_zeichen_gekuerzt(werkzeuge):
    f = rc.recherchiere(KANDIDAT, KONTEXT, werkzeuge, FakeLaufzeit(dossier(kurz="Wort " * 80)), {})["fund"]
    assert len(f["kurz"]) <= 220 and f["kurz"].endswith("…")


# --- recherchiere: anreichern ------------------------------------------------------------

def bestehender_fund():
    return {
        "v": 1, "id": storyalarm_fund.fund_id_testlauf(2), "slug": "musterstadt", "gebiet": "musterstadt",
        "herkunft": "testlauf", "testlauf_nr": 2, "bestand": True, "kategorie": "geld",
        "signale": ["kostensprung"], "staerke": "stark", "staerke_begruendung": "Belegt.",
        "titel": "Stadtbibliothek: Kosten steigen erneut", "kurz": None, "kennzahl": None,
        "befund": "Der Befund der Testseite.", "ereignis_am": None, "gefunden_am": "2026-09-21",
        "anker": {"vorlage_ids": ["musterstadt:40559"], "vorlagennummern": ["DS/2025/0559"]},
        "belege": [
            {"nr": 1, "zitat": "Der Baubeschluss sah 3.640.000,00 € vor", "quelle": "DS/2025/0559",
             "hinweis": None, "gruppe": None, "vorlage_id": "musterstadt:40559", "docid": DOC,
             "pdf_url": "https://x/DS_2025_0559/00_vorlage.pdf", "geprueft": True},
            {"nr": 2, "zitat": "Im PDF gelesen, im Sidecar verstümmelt", "quelle": "DS/2026/0741",
             "hinweis": None, "gruppe": None, "vorlage_id": "musterstadt:40741",
             "docid": "DS_2026_0741__02_Investitionsbericht", "pdf_url": "https://x/02.pdf", "geprueft": False},
        ],
        "verlauf": None,
        "kontext": [{"art": "tabelle", "titel": "", "spalten": ["Stand", "Betrag"], "zeilen": [["a", "b"]]}],
        "offen": [{"text": "Warum eine Mitteilungsvorlage?", "frage_pressestelle": None,
                   "abwesenheit_geprueft": None}],
        "akten": [], "beteiligte": [],
        "erzeugt": {"stufe": 3, "laufzeit": "parser", "modell": None, "am": "2026-09-21", "prompt_version": None},
        "zuordnung": {"bestaetigt_durch": []},
        "pruefung": {"belege_gesamt": 2, "belege_verworfen": 0, "belege_ungeprueft": 1,
                     "qualitaet": "eingeschraenkt"},
    }


def anreicherung(**extra):
    a = {
        "kurz": "Die Stadtbibliothek kostet mehr als doppelt so viel wie beschlossen.",
        "kennzahl": "+148 % seit 2020", "ereignis_am": "2026-08-25",
        "neue_belege": [
            {"nr": 3, "zitat": "Nach Abschluss der Planung werden nun 4.620.000,00 € erwartet",
             "quelle": "DS/2025/0559", "hinweis": None, "docid": DOC, "vorlage_id": None},
            {"nr": 4, "zitat": "Ein erfundener Satz über 99 Millionen", "quelle": "x", "hinweis": None,
             "docid": DOC, "vorlage_id": None},
        ],
        "verlauf": {"art": "kosten", "einheit": "EUR", "titel": "Gesamtkosten", "referenz": None,
                    "punkte": [
                        {"datum": "2023-03-14", "wert": 3640000, "label": "Baubeschluss",
                         "vorlage_id": None, "status": "beschlossen", "beleg_nr": 1},
                        {"datum": "2025-09-23", "wert": 4620000, "label": "Ausschreibung",
                         "vorlage_id": "musterstadt:40559", "status": "beschlossen", "beleg_nr": 3}]},
        "akten": [{"datum": "2025-09-05", "rolle": "vorlage", "titel": "Mehrkosten",
                   "vorlage_id": "musterstadt:40559", "sitzung_id": None, "docid": None}],
        "beteiligte": [{"art": "gremium", "name": "Rat der Stadt Musterstadt", "rolle_text": "entscheidet",
                        "zitat": None, "beleg_nr": None}],
        "offen": [{"text": "wird ignoriert", "frage_pressestelle": "Warum ist die dritte Erhöhung eine Mitteilungsvorlage?",
                   "abwesenheit_geprueft": None},
                  {"text": "Welche Kosten hat die Fassade?", "frage_pressestelle": "Was kostet die Fassade?",
                   "abwesenheit_geprueft": None},
                  {"text": "Was enthielt der Ursprungsbeschluss?",
                   "frage_pressestelle": "Welchen Leistungsumfang hatte der Beschluss von 2020?",
                   "abwesenheit_geprueft": None}],
    }
    a.update(extra)
    return a


def test_anreichern_laesst_titel_befund_kontext_und_belege_stehen(werkzeuge):
    alt = bestehender_fund()
    r = rc.recherchiere(alt, KONTEXT, werkzeuge, FakeLaufzeit(anreicherung()), {}, modus="anreichern")
    f = r["fund"]
    for feld in ("id", "titel", "befund", "kontext", "herkunft", "testlauf_nr", "bestand",
                 "gefunden_am", "anker", "kategorie", "signale", "staerke"):
        assert f[feld] == alt[feld], feld
    assert f["belege"][:2] == alt["belege"]
    assert [b["nr"] for b in f["belege"]] == [1, 2, 3]
    assert f["belege"][2]["geprueft"] is True
    assert f["pruefung"]["belege_neu"] == 2 and f["pruefung"]["belege_neu_verworfen"] == 1


def test_anreichern_ergaenzt_kurz_verlauf_akten_und_pressefragen(werkzeuge):
    alt = bestehender_fund()
    f = rc.recherchiere(alt, KONTEXT, werkzeuge, FakeLaufzeit(anreicherung()), {}, modus="anreichern")["fund"]
    assert f["kurz"].startswith("Die Stadtbibliothek") and f["kennzahl"] == "+148 % seit 2020"
    assert f["ereignis_am"] == "2026-08-25"
    assert [p["wert"] for p in f["verlauf"]["punkte"]] == [3640000, 4620000]
    assert f["akten"][0]["vorlage_id"] == "musterstadt:40559"
    assert f["offen"][0]["text"] == "Warum eine Mitteilungsvorlage?"
    assert f["offen"][0]["frage_pressestelle"] == "Warum ist die dritte Erhöhung eine Mitteilungsvorlage?"
    assert len([o for o in f["offen"] if o["frage_pressestelle"]]) == 3
    assert f["erzeugt"]["stufe"] == 2 and f["erzeugt"]["vorher"]["laufzeit"] == "parser"


def test_anreichern_mit_kollidierender_belegnummer_verwirft_den_neuen_beleg(werkzeuge):
    a = anreicherung()
    a["neue_belege"][0]["nr"] = 1
    f = rc.recherchiere(bestehender_fund(), KONTEXT, werkzeuge, FakeLaufzeit(a), {}, modus="anreichern")["fund"]
    assert [b["nr"] for b in f["belege"]] == [1, 2]
    assert f["belege"][0]["zitat"] == bestehender_fund()["belege"][0]["zitat"]


def test_regel_nennt_die_grenze_der_auslassung():
    # Rückblick 2026-10-12: 56 von 66 Funden fielen, weil […] Stellen weiter als
    # AUSLASSUNG_MAX_ABSTAND auseinander nähte; die Regel nannte die Grenze nicht.
    import storyalarm_fund
    regel = next(r for r in rc.REGELN if "[…]" in r)
    assert str(storyalarm_fund.AUSLASSUNG_MAX_ABSTAND) in regel
    assert "eigene" in regel and "Beleg" in regel
    assert rc.PROMPT_VERSION >= 2
