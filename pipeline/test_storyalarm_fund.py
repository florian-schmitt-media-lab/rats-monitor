"""Fund-Logik des Storyalarms: Ids, Prüfung des Dossiers, Index, Verweise.

Vertrag: docs/storyalarm.md (Abschnitt „Fund“).
"""
import hashlib

import storyalarm_fund as sf


# --- Ids --------------------------------------------------------------------

def test_testlauf_id_ist_sha1_von_testlauf_musterstadt_nr():
    erwartet = "f-" + hashlib.sha1(b"testlauf|musterstadt|2").hexdigest()[:12]
    assert sf.fund_id_testlauf(2) == erwartet


def test_fund_id_nimmt_die_kleinste_vorlage_id():
    erwartet = "f-" + hashlib.sha1(
        b"musterstadt|kostensprung|musterstadt:v-0410").hexdigest()[:12]
    assert sf.fund_id("musterstadt", "kostensprung",
                      ["musterstadt:v-7270", "musterstadt:v-0410"]) == erwartet
    # Reihenfolge der Eingabe ändert nichts
    assert sf.fund_id("musterstadt", "kostensprung",
                      ["musterstadt:v-0410", "musterstadt:v-7270"]) == erwartet


def test_gueltige_fund_id():
    assert sf.ist_gueltige_fund_id(sf.fund_id_testlauf(52))
    assert not sf.ist_gueltige_fund_id("f-3A9C1E0B7D42")
    assert not sf.ist_gueltige_fund_id("f-3a9c1e0b7d4")
    assert not sf.ist_gueltige_fund_id("../f-3a9c1e0b7d42")
    assert not sf.ist_gueltige_fund_id(None)


# --- Zitatprüfung -------------------------------------------------------------

import beschluss_prompt

TEXT = ("Für den Umbau des Hallenbads hat der Rat mit der DS/2024/0617 zunächst Planungs- und Bau­ "
        "kosten von 11.240.500 € bewilligt. Nach der Ausschreibung rechnet die Verwaltung\n"
        "nun mit 13.985.500 €. Die Lücke soll aus Rücklagen geschlossen werden.")


def test_ist_woertlich_traegt_umbruch_und_weiche_trennung_aber_keine_auslassung():
    # So verhält sich die gemeinsame Prüfung (beschluss_prompt), auf der alles aufsetzt.
    assert beschluss_prompt.ist_woertlich("Ausschreibung rechnet die Verwaltung nun", TEXT)
    assert beschluss_prompt.ist_woertlich("Planungs- und Baukosten", TEXT)
    assert not beschluss_prompt.ist_woertlich(
        "Für den Umbau des Hallenbads […] geschlossen werden.", TEXT)


def test_zitat_mit_auslassung_gilt_wenn_jedes_stueck_dasteht():
    assert sf.zitat_belegt(
        "Für den Umbau des Hallenbads […] 11.240.500 € bewilligt. […] Die Lücke", TEXT)
    assert sf.zitat_belegt("von 11.240.500 € … Rücklagen", TEXT)
    assert sf.zitat_belegt("Für den Umbau des Hallenbads [...] geschlossen werden", TEXT)


def test_zitat_toleriert_satzzeichen_am_ende_anfuehrungszeichen_und_seitenzaehler():
    text = ("Damit ist keine Anerkennung einer Rechtspflicht verbunden, die daraus folgt. Sanierung des "
            "„Fährstegs Nord“ sowie die Abstimmung mit den 3/6 beteiligten Fachausschüssen "
            "und der Kita\u2013Baukosten mit ﬁnanziellen Folgen.")
    assert sf.zitat_belegt("Damit ist keine Anerkennung einer Rechtspflicht verbunden.", text)
    assert sf.zitat_belegt("Sanierung des ‚Fährstegs Nord‘ sowie", text)
    assert sf.zitat_belegt("Abstimmung mit den beteiligten Fachausschüssen", text)
    assert sf.zitat_belegt("der Kita-Baukosten mit finanziellen Folgen", text)
    assert sf.zitat_belegt("Bebauungsplan Hafenkante - frühzeitige Beteiligung",
                           "Bebauungsplan Hafenkante- frühzeitige Beteiligung")
    # ein fehlendes oder anderes Wort bleibt ein Fehler
    assert not sf.zitat_belegt("Damit ist eine Anerkennung einer Rechtspflicht verbunden.", text)
    assert not sf.zitat_belegt("Abstimmung mit den 4/6 beteiligten", text)


def test_auslassung_verlangt_reihenfolge_im_selben_text():
    # Codex-Befund: jedes Stück stand für sich da, der Sinn war aber umgedreht.
    text = "Schulze stimmte dagegen. Meyer stimmte dafür."
    assert not sf.zitat_belegt("Meyer […] stimmte dagegen", text)
    assert sf.zitat_belegt("Schulze […] Meyer stimmte dafür", text)


def test_auslassung_mit_zu_grossem_abstand_faellt():
    text = "Der Rat beschließt. " + "Füllsatz ohne Bezug. " * 40 + "Die Kosten steigen."
    assert not sf.zitat_belegt("Der Rat beschließt. […] Die Kosten steigen.", text)
    nah = "Der Rat beschließt. " + "Füllsatz ohne Bezug. " * 10 + "Die Kosten steigen."
    assert sf.zitat_belegt("Der Rat beschließt. […] Die Kosten steigen.", nah)


def test_zitat_mit_einem_erfundenen_stueck_faellt():
    assert not sf.zitat_belegt("Für den Umbau des Hallenbads […] 16 Millionen", TEXT)
    assert not sf.zitat_belegt("", TEXT)
    assert not sf.zitat_belegt("[…]", TEXT)


# --- pruefe_dossier -------------------------------------------------------------

TEXTE = {
    "doc-a": ("Bisher waren für den Neubau 5.310.000,00 € veranschlagt. Die Verwaltung geht "
              "jetzt von 6.720.000,00 € aus. Ratsfrau Krähenfeld lehnt die Vorlage ab. "
              "Ergebnis: angenommen gegen die Stimmen der Fraktion Liste Linde."),
    "doc-b": "Die Satzung über den Vergabebeirat tritt zum 31.03.2024 außer Kraft.",
}


def lies(docid):
    return TEXTE.get(docid)


def dossier(**extra):
    d = {
        "v": 1, "slug": "musterstadt", "gebiet": "musterstadt", "herkunft": "nachtlauf",
        "bestand": False, "kategorie": "geld", "signale": ["kostensprung"],
        "staerke": "stark", "titel": "Neubau der Feuerwache wird teurer", "befund": "Befund.",
        "anker": {"vorlage_ids": ["musterstadt:2001"]},
        "belege": [
            {"nr": 1, "zitat": "Die Verwaltung geht jetzt von 6.720.000,00 € aus.",
             "docid": "doc-a", "vorlage_id": "musterstadt:2001"},
            {"nr": 2, "zitat": "Die Satzung über den Vergabebeirat tritt zum 31.03.2024 außer Kraft.",
             "docid": "doc-b", "vorlage_id": "musterstadt:2002"},
        ],
        "kontext": [], "offen": [], "akten": [], "beteiligte": [],
    }
    d.update(extra)
    return d


def test_belegte_belege_werden_als_geprueft_markiert():
    fund, grund, pruefung = sf.pruefe_dossier(dossier(), lies)
    assert grund is None
    assert [(b["nr"], b["geprueft"]) for b in fund["belege"]] == [(1, True), (2, True)]
    assert pruefung["belege_gesamt"] == 2 and pruefung["belege_verworfen"] == 0
    assert pruefung["qualitaet"] == "voll"
    assert fund["pruefung"] == pruefung


def test_ein_verfehlter_beleg_verwirft_den_ganzen_fund():
    # Codex-Befund: Titel, kurz und Befund ruhten auf dem verworfenen Beleg; ein
    # überlebender Nebenbeleg trug den Fund trotzdem bis in die Mail.
    texte = {"prot": "Die Sitzung beginnt um 17 Uhr. Meyer stimmte dafür."}
    d = dossier(titel="Meyer stimmte dagegen", kurz="Meyer stimmte dagegen.",
                befund="Meyer stimmte dagegen.",
                belege=[{"nr": 1, "zitat": "Meyer stimmte dagegen", "docid": "prot"},
                        {"nr": 2, "zitat": "Die Sitzung beginnt", "docid": "prot"}])
    protokoll = []
    fund, grund, pruefung = sf.pruefe_dossier(d, texte.get, protokoll)
    assert fund is None
    assert grund == "Beleg verfehlt: Nr. 1"
    assert pruefung["belege_verworfen"] == 1
    assert protokoll == [{"art": "beleg", "nr": 1, "grund": "Zitat nicht im Text"}]
    assert sf.wiederholbar(grund)


def test_name_im_titel_braucht_einen_geprueften_beleg_mit_dem_namen():
    beteiligte = [{"art": "person", "name": "Anke Meyer", "zitat": "Meyer stimmte dagegen"}]
    d = dossier(titel="Meyer gegen die Mehrkosten", beteiligte=beteiligte)
    fund, grund, _ = sf.pruefe_dossier(d, lies)
    assert fund is None and grund == "Name ohne Beleg: Meyer"
    assert sf.wiederholbar(grund)
    # Steht der Name in einem geprüften Beleg, bleibt der Fund.
    d = dossier(titel="Krähenfeld gegen die Mehrkosten",
                beteiligte=[{"art": "person", "name": "Svenja Krähenfeld", "zitat": "Ratsfrau Krähenfeld lehnt die Vorlage ab."}])
    d["belege"].append({"nr": 3, "zitat": "Ratsfrau Krähenfeld lehnt die Vorlage ab.", "docid": "doc-a"})
    fund, grund, _ = sf.pruefe_dossier(d, lies)
    assert grund is None and fund["titel"] == "Krähenfeld gegen die Mehrkosten"


def test_name_zaehlt_als_ganzes_wort_in_kurz_und_befund():
    beteiligte = [{"art": "person", "name": "Tom Rat", "zitat": None}]
    # „Rat“ steckt in „Ratsherr“, als Wort steht es nur im Befund.
    fund, _, _ = sf.pruefe_dossier(dossier(kurz="Der Ratsherr fragt.", beteiligte=beteiligte), lies)
    assert fund is not None
    fund, grund, _ = sf.pruefe_dossier(dossier(befund="Rat stimmte zu.", beteiligte=beteiligte), lies)
    assert fund is None and grund == "Name ohne Beleg: Rat"


def test_import_behaelt_titel_mit_namen_ohne_geprueften_beleg():
    beteiligte = [{"art": "person", "name": "Anke Meyer", "zitat": "Meyer stimmte dagegen"}]
    d = dossier(titel="Meyer gegen die Mehrkosten", beteiligte=beteiligte,
                belege=[{"nr": 1, "zitat": "Meyer stimmte dagegen", "docid": "doc-a"}])
    fund, grund, _ = sf.pruefe_dossier(d, lies, ungeprueft_behalten=True)
    assert grund is None and fund["titel"] == "Meyer gegen die Mehrkosten"


def test_wiederholbar_nur_bei_zitatfehlern():
    assert not sf.wiederholbar("ohne Titel")
    assert not sf.wiederholbar("Agent: kein Fall")
    assert not sf.wiederholbar(None)


def test_ohne_ueberlebenden_beleg_wird_der_fund_verworfen():
    d = dossier(belege=[{"nr": 1, "zitat": "erfunden", "docid": "doc-a"}])
    fund, grund, pruefung = sf.pruefe_dossier(d, lies)
    assert fund is None
    assert grund
    assert pruefung["belege_verworfen"] == 1


def test_unlesbarer_beleg_faellt_ausser_er_soll_ungeprueft_bleiben():
    d = dossier(belege=[{"nr": 1, "zitat": "irgendwas", "docid": "fehlt"},
                        {"nr": 2, "zitat": "Die Satzung über den Vergabebeirat", "docid": "doc-b"}])
    streng, grund, _ = sf.pruefe_dossier(d, lies)
    assert streng is None and grund == "Beleg verfehlt: Nr. 1"
    nachsichtig, _, p = sf.pruefe_dossier(d, lies, ungeprueft_behalten=True)
    assert [(b["nr"], b["geprueft"]) for b in nachsichtig["belege"]] == [(1, False), (2, True)]
    assert p["belege_ungeprueft"] == 1
    assert p["qualitaet"] == "eingeschraenkt"


def test_redaktionell_belegte_zitate_bleiben_im_import_auch_ohne_treffer():
    """Belege einer importierten Testseite wurden im PDF gelesen; scheitert nur die Textextraktion,
    bleiben sie mit geprueft: false, statt still zu fallen."""
    d = dossier(belege=[{"nr": 1, "zitat": "Dieser Satz steht so nicht im Sidecar", "docid": "doc-b"},
                        {"nr": 2, "zitat": "Die Satzung über den Vergabebeirat", "docid": "doc-b"}])
    protokoll = []
    fund, _, p = sf.pruefe_dossier(d, lies, protokoll.append, ungeprueft_behalten=True)
    assert [(b["nr"], b["geprueft"]) for b in fund["belege"]] == [(1, False), (2, True)]
    assert p["belege_verworfen"] == 0 and p["belege_ungeprueft"] == 1
    assert protokoll == [{"art": "beleg", "nr": 1, "grund": "Zitat nicht im Text, behalten"}]


def test_eingabe_bleibt_unveraendert():
    d = dossier()
    sf.pruefe_dossier(d, lies)
    assert len(d["belege"]) == 2


def test_verlaufspunkte_ohne_vorhandenen_beleg_fallen_mit():
    verlauf = {"art": "kosten", "einheit": "EUR", "titel": "Gesamtkosten", "punkte": [
        {"datum": "2023-02-14", "wert": 5310000, "beleg_nr": 1},
        {"datum": "2024-11-19", "wert": 6720000, "beleg_nr": 1},
        {"datum": "2026-08-25", "wert": 7480000, "beleg_nr": 9},
        {"datum": "2026-10-01", "wert": 1, "beleg_nr": None},
    ]}
    fund, _, _ = sf.pruefe_dossier(dossier(verlauf=verlauf), lies)
    assert [p["wert"] for p in fund["verlauf"]["punkte"]] == [5310000, 6720000]


def test_verlauf_mit_weniger_als_zwei_punkten_faellt():
    verlauf = {"art": "kosten", "einheit": "EUR", "titel": "x", "punkte": [
        {"datum": "2023-02-14", "wert": 5310000, "beleg_nr": 1},
        {"datum": "2026-08-25", "wert": 7480000, "beleg_nr": 9}]}
    fund, _, _ = sf.pruefe_dossier(dossier(verlauf=verlauf), lies)
    assert fund["verlauf"] is None


# Titel „von X auf Y“: die Grafik muss X und Y zeigen, sonst erzählt sie eine andere Geschichte
# (etwa ein Titel „von X auf Y“, dessen Verlauf erst beim Höchststand beginnt).

def _feuerwache(titel, referenz):
    verlauf = {"art": "kosten", "einheit": "EUR", "titel": "Kosten", "punkte": [
        {"datum": "2023-02-14", "wert": 5310000, "beleg_nr": 1},
        {"datum": "2024-11-19", "wert": 6720000, "beleg_nr": 1}], "referenz": referenz}
    fund, _, _ = sf.pruefe_dossier(dossier(titel=titel, verlauf=verlauf), lies)
    return fund


def test_referenz_mit_dem_ausgangswert_des_titels_wird_ausgang():
    fund = _feuerwache("Feuerwache: von 3,9 auf 6,7 Millionen Euro",
                      {"wert": 3930000, "label": "Ansatz laut Haushalt 2022"})
    assert fund["verlauf"]["referenz"]["rolle"] == "ausgang"


def test_referenz_ohne_bezug_zum_titel_ist_vergleich():
    fund = _feuerwache("Feuerwache: von 5,31 auf 6,7 Millionen Euro",
                      {"wert": 12000000, "label": "Rahmen"})
    assert fund["verlauf"]["referenz"]["rolle"] == "vergleich"


def test_verlauf_ohne_den_ausgangswert_des_titels_faellt():
    # Titel nennt einen Ausgangswert, den die Reihe nicht enthält.
    fund = _feuerwache("Feuerwache: von 1,8 auf 6,7 Millionen Euro", None)
    assert fund["verlauf"] is None
    assert fund["pruefung"]["entfallen"]["verlauf_widerspricht_titel"] == 1


def test_titel_mit_einheit_vorn_und_jahreszahlen():
    assert _feuerwache("Feuerwache: von 5.310.000 Euro auf 6,72 Millionen Euro", None)["verlauf"]
    # Jahre sind keine Werte der Reihe.
    assert _feuerwache("Baubeginn von 2021 auf 2026 verschoben", None)["verlauf"]
    assert _feuerwache("Feuerwache wird teurer", None)["verlauf"]
    # Ausgeschriebene Zahl erbt den Faktor nicht; Y erbt ihn von X.
    assert _feuerwache("Kosten von 5.310.000 auf 6,72 Millionen Euro", None)["verlauf"]
    assert _feuerwache("Kosten von 5,31 Mio. Euro auf 6,72", None)["verlauf"]
    # Ein Paar in einer anderen Einheit als die Reihe misst etwas anderes.
    assert _feuerwache("Förderquote steigt von 50 auf 90 Prozent", None)["verlauf"]


def test_referenz_ohne_zahl_bricht_die_pruefung_nicht():
    fund = _feuerwache("Feuerwache: von 5,31 auf 6,7 Millionen Euro", {"wert": None, "label": "Rahmen"})
    assert fund["verlauf"]["referenz"]["rolle"] == "vergleich"


def test_tabellenzeilen_ohne_vorhandenen_beleg_fallen_ungebundene_bleiben():
    kontext = [
        {"art": "absatz", "text": "Einordnung."},
        {"art": "tabelle", "titel": "", "spalten": ["Stand", "Betrag"],
         "zeilen": [["2024", "6.720.000 €"], ["2026", "7.480.000 €"]], "beleg_nrs": [1, 9]},
        {"art": "tabelle", "titel": "", "spalten": ["A"], "zeilen": [["x"]], "beleg_nrs": [9]},
        {"art": "tabelle", "titel": "", "spalten": ["A"], "zeilen": [["frei"]]},
    ]
    fund, _, _ = sf.pruefe_dossier(dossier(kontext=kontext), lies)
    tabellen = [b for b in fund["kontext"] if b["art"] == "tabelle"]
    assert tabellen[0]["zeilen"] == [["2024", "6.720.000 €"]]
    assert tabellen[0]["beleg_nrs"] == [1]
    assert tabellen[1]["zeilen"] == [["frei"]]
    assert len(tabellen) == 2  # die ganz leer gewordene Tabelle entfällt


def test_person_nur_mit_woertlichem_satz_der_ihren_nachnamen_traegt():
    beteiligte = [
        {"art": "person", "name": "Svenja Krähenfeld", "zitat": "Ratsfrau Krähenfeld lehnt die Vorlage ab."},
        {"art": "person", "name": "Paul Birkholt", "zitat": "Ratsfrau Krähenfeld lehnt die Vorlage ab."},
        {"art": "person", "name": "Ida Möwenfeld", "zitat": "Frau Möwenfeld stimmt dagegen."},
        {"art": "person", "name": "Ohne Zitat", "zitat": None},
        {"art": "person", "name": "Svenja Krähenfeld", "zitat": "Die Satzung über den Vergabebeirat",
         "beleg_nr": 2},
        {"art": "fraktion", "name": "Fraktion Liste Linde", "zitat": None},
    ]
    fund, _, _ = sf.pruefe_dossier(dossier(beteiligte=beteiligte), lies)
    assert [(b["art"], b["name"]) for b in fund["beteiligte"]] == [
        ("person", "Svenja Krähenfeld"), ("fraktion", "Fraktion Liste Linde")]


VORSICHT = "In den ausgewerteten öffentlichen Unterlagen findet sich dazu nichts."


def test_abwesenheit_ohne_pruefung_wird_vorsichtig_formuliert():
    offen = [
        {"text": "Wie ging das Verfahren aus? Die Unterlagen sagen es nicht."},
        {"text": "Ob sie inzwischen geklärt ist und was sie gekostet hat, steht nirgends."},
        {"text": "Warum Birkholt seine Fraktion verließ, steht in keiner Vorlage. Danach fragen."},
        {"text": "Keine der beiden Vorlagen nennt Kosten."},
    ]
    fund, _, pruefung = sf.pruefe_dossier(dossier(offen=offen), lies)
    texte = [o["text"] for o in fund["offen"]]
    assert texte[0] == "Wie ging das Verfahren aus? " + VORSICHT
    assert texte[1] == "Ob sie inzwischen geklärt ist und was sie gekostet hat: " + VORSICHT
    assert texte[2] == "Warum Birkholt seine Fraktion verließ: " + VORSICHT + " Danach fragen."
    # Aussage über zwei benannte Vorlagen ist prüfbar, keine Abwesenheit im Bestand
    assert texte[3] == "Keine der beiden Vorlagen nennt Kosten."
    assert fund["offen"][1]["umformuliert_aus"].endswith("steht nirgends.")
    assert "umformuliert_aus" not in fund["offen"][3]
    assert pruefung["entfallen"]["umformuliert"] == 3


def test_zwei_abwesenheiten_hintereinander_ergeben_einen_satz():
    neu, geaendert = sf.vorsichtig_formuliert(
        "In keinem der Dokumente steht dazu etwas. Es steht nirgends ein Grund im Protokoll. Weiter.")
    assert geaendert
    assert neu == VORSICHT + " Weiter."


def test_geprufte_abwesenheit_bleibt_stehen():
    offen = [{"text": "Eine Folgevorlage steht nirgends.",
              "abwesenheit_geprueft": {"behauptung": "keine Folgevorlage", "abfrage": "…",
                                       "treffer": 0, "geprueft_am": "2026-10-12"}}]
    fund, _, _ = sf.pruefe_dossier(dossier(offen=offen), lies)
    assert fund["offen"][0]["text"] == "Eine Folgevorlage steht nirgends."


def test_keine_gedankenstriche_in_erzeugten_texten():
    d = dossier(titel="Feuerwache — teurer als geplant", befund="Zuerst 4 – nun 7 Millionen.",
                offen=[{"text": "Frage — offen", "frage_pressestelle": "Warum — und wann?"}],
                kontext=[{"art": "absatz", "text": "Von 9–17 Uhr — geöffnet."}])
    d["belege"][0]["zitat"] = "Die Verwaltung geht jetzt"
    fund, _, _ = sf.pruefe_dossier(d, lies)
    assert fund["titel"] == "Feuerwache, teurer als geplant"
    assert fund["befund"] == "Zuerst 4, nun 7 Millionen."
    assert fund["offen"][0]["text"] == "Frage, offen"
    assert fund["offen"][0]["frage_pressestelle"] == "Warum, und wann?"
    assert fund["kontext"][0]["text"] == "Von 9–17 Uhr, geöffnet."


def test_ohne_titel_wird_verworfen():
    fund, grund, _ = sf.pruefe_dossier(dossier(titel="  "), lies)
    assert fund is None and "Titel" in grund


# --- Index, Verweise, Zuordnung ---------------------------------------------------

def voller_fund(**extra):
    f = {
        "v": 1, "id": "f-aaaaaaaaaaaa", "slug": "musterstadt", "gebiet": "musterstadt",
        "herkunft": "testlauf", "testlauf_nr": 3, "bestand": True,
        "kategorie": "abstimmungen", "signale": ["abweichler", "koalitionsbruch"],
        "staerke": "stark", "titel": "Sporthalle Nord", "kurz": "Kurz.", "kennzahl": None,
        "befund": "B.", "ereignis_am": "2025-10-21", "gefunden_am": "2026-09-21",
        "anker": {"vorlage_ids": ["musterstadt:2003"]},
        "belege": [
            {"nr": 1, "zitat": "Der Rat beschließt die Vorlage.", "vorlage_id": "musterstadt:2001"},
            {"nr": 2, "zitat": "mehrheitlich gegen die Fraktion Junge Liste und Herrn Birkholt",
             "vorlage_id": "musterstadt:2002"},
        ],
        "offen": [{"text": "a", "frage_pressestelle": "Warum?"}, {"text": "b", "frage_pressestelle": None}],
        "akten": [{"rolle": "protokoll", "vorlage_id": None, "sitzung_id": "musterstadt:s1"},
                  {"rolle": "vorlage", "vorlage_id": "musterstadt:2001", "sitzung_id": None}],
        "beteiligte": [{"art": "person", "name": "Paul Birkholt", "person_id": "p-1",
                        "gremium_id": None},
                       {"art": "gremium", "name": "Rat", "person_id": None, "gremium_id": "g-rat"}],
    }
    f.update(extra)
    return f


def test_index_eintrag_hat_die_vertragsfelder_und_zaehlt():
    e = sf.index_eintrag(voller_fund())
    assert set(e) == {"id", "slug", "gebiet", "kategorie", "signale", "staerke", "titel", "kurz",
                      "kennzahl", "ereignis_am", "gefunden_am", "bestand", "herkunft", "belege_n",
                      "pressefragen_n", "person_ids", "vorlage_ids", "gremium_ids", "sitzung_ids",
                      "satz"}
    assert e["belege_n"] == 2
    assert e["pressefragen_n"] == 1
    assert e["person_ids"] == ["p-1"]
    assert e["vorlage_ids"] == ["musterstadt:2001", "musterstadt:2002", "musterstadt:2003"]
    assert e["gremium_ids"] == ["g-rat"]
    assert e["sitzung_ids"] == ["musterstadt:s1"]
    # Personen-Signal: der wörtliche Abstimmungssatz
    assert e["satz"] == "mehrheitlich gegen die Fraktion Junge Liste und Herrn Birkholt"


def test_satz_nur_bei_personen_signalen():
    e = sf.index_eintrag(voller_fund(signale=["kostensprung"]))
    assert e["satz"] is None


def test_verweise_sammeln_fund_ids_je_vorlage_person_gremium_sitzung():
    a = voller_fund()
    b = voller_fund(id="f-bbbbbbbbbbbb", belege=[], akten=[], beteiligte=[],
                    anker={"vorlage_ids": ["musterstadt:2001"]})
    v = sf.verweise([sf.index_eintrag(a), b])  # Index-Eintrag oder ganzer Fund
    assert v["vorlagen"]["musterstadt:2001"] == ["f-aaaaaaaaaaaa", "f-bbbbbbbbbbbb"]
    assert v["vorlagen"]["musterstadt:2003"] == ["f-aaaaaaaaaaaa"]
    assert v["personen"] == {"p-1": ["f-aaaaaaaaaaaa"]}
    assert v["gremien"] == {"g-rat": ["f-aaaaaaaaaaaa"]}
    assert v["sitzungen"] == {"musterstadt:s1": ["f-aaaaaaaaaaaa"]}


def test_zuordnung_ueber_gemeinsame_vorlage_in_anker_oder_akten():
    funde = [voller_fund(), voller_fund(id="f-bbbbbbbbbbbb", anker={"vorlage_ids": ["musterstadt:9"]},
                                        akten=[], belege=[])]
    assert sf.zuordnung({"vorlage_id": "musterstadt:2003"}, funde) == "f-aaaaaaaaaaaa"
    assert sf.zuordnung({"vorlage_ids": ["x", "musterstadt:9"]}, funde) == "f-bbbbbbbbbbbb"
    assert sf.zuordnung({"anker": {"vorlage_ids": ["musterstadt:2001"]}}, funde) == "f-aaaaaaaaaaaa"
    assert sf.zuordnung({"vorlage_id": "musterstadt:2002"}, funde) is None  # nur Beleg, kein Anker
    assert sf.zuordnung({"vorlage_id": None}, funde) is None
