"""Vorfilter des Themen-Abos: fängt er, was ein Redakteur meint?

Der Vorfilter ist die erste von zwei Stufen (danach urteilt das LLM). Er darf
großzügig sein, aber er darf nicht LAUTLOS verlieren: was er nicht durchlässt,
sieht das Urteil nie. Deutsche Komposita sind hier der kritische Fall.
"""

import abo_regel


def _doc(betreff, *, slug="bersenbrueck", kommune="Stadt Bersenbrück",
         doktyp="vorlage"):
    return {"slug": slug, "kommune": kommune, "betreff": betreff,
            "doktyp": doktyp}


REGEL_GRUNDSCHULE = {
    "slugs": ["bersenbrueck"],
    "any_of": [["grundschul", "schulzentrum"],
               ["neubau", "ersatzneubau", "raumprogramm"]],
    "not": ["kindertagesstaette"],
}


def test_fasst_kompositum_mit_stamm_in_der_mitte():
    # "grundschul" steckt in "Grundschulneubau" am Anfang, in "Ersatzneubau
    # der Grundschule" als eigenes Wort - beides muss greifen.
    assert abo_regel.matches(REGEL_GRUNDSCHULE,
                             _doc("Grundschulneubau; hier: Raumprogramm"))
    assert abo_regel.matches(
        REGEL_GRUNDSCHULE, _doc("Ersatzneubau der Grundschule Am Lindenhof"))


def test_ausschluss_sticht_treffer():
    # Klassischer Verwechslungsfall: Kita-Neubau erfüllt die Neubau-Gruppe,
    # aber der Redakteur meint ausdrücklich die Grundschule.
    doc = _doc("Neubau der Kindertagesstätte; hier: Raumprogramm der "
               "benachbarten Grundschule")
    assert abo_regel.matches(REGEL_GRUNDSCHULE, doc) is False


def test_fremde_kommune_faellt_raus_wenn_ein_ort_genannt_ist():
    # Der Ortsbezug hängt am Ortsnamen, nicht am geratenen Portal. Nennt die
    # Regel einen Ort, muss ein Dokument aus einer anderen Kommune, das ihn
    # nirgends erwähnt, draußen bleiben.
    regel = dict(REGEL_GRUNDSCHULE, orte=["bersenbrück"])
    assert abo_regel.matches(
        regel, _doc("Grundschulneubau; hier: Raumprogramm", slug="melle",
                    kommune="Stadt Melle")) is False
    assert abo_regel.matches(
        regel, _doc("Grundschulneubau; hier: Raumprogramm", slug="bersenbrueck"))


def test_portal_allein_filtert_nicht_mehr():
    # Gemessen an 5 Läufen je Thema: rät das Modell bei "Osnabrücker Land" das
    # Portal des Landkreises, blieben von 130 passenden Dokumenten 2 übrig -
    # die Vorgänge liegen in den Gemeinden, nicht beim Landkreis. Drei von
    # fünf Regeln fanden so GAR NICHTS. Ein geratenes Portal darf deshalb
    # nichts mehr ausschließen; es zählt nur noch für die Reihenfolge.
    regel = {"slugs": ["lkos"], "orte": [], "any_of": [["windpark"]]}
    assert abo_regel.matches(regel, _doc("Windpark Voltlager Aa", slug="melle"))


def test_ortsname_rettet_dokument_aus_dem_falschen_portal():
    # Die Schule einer Mitgliedsgemeinde liegt im Portal der Samtgemeinde,
    # wenn die Schulträgerin ist. Ein reiner Portal-Filter verlöre die
    # meisten Dokumente.
    regel = {"slugs": ["eichendorf"], "orte": ["eichendorf", "nordheide"],

             "any_of": [["grundschul"]]}
    fremdes_portal = _doc("Neubau Grundschule Nordheide; hier: Zwischenergebnis",
                          slug="lindental")
    assert abo_regel.matches(regel, fremdes_portal)
    # Ohne Ortsbezug im Text bleibt es draußen - sonst wäre jede Grundschule
    # des Landkreises ein Treffer.
    andere = _doc("Neubau der Grundschule Am Lindenhof", slug="melle")
    assert abo_regel.matches(regel, andere) is False
    # Und im eigenen Portal genügt das Portal allein.
    assert abo_regel.matches(regel, _doc("Grundschule; hier: Sachstand",
                                         slug="eichendorf"))


def test_grobe_kandidatur_verlangt_das_sachthema():
    # "neubau" allein darf NICHT zum Kandidaten machen - sonst kandidiert jede
    # Straßenwidmung mit dem Wort "Neubaugebiet" für ein Schul-Abo.
    # Die erste Gruppe ist laut Prompt das Sachthema und damit zwingend.
    nur_vorgangswort = _doc("Widmung von Straßen im Neubaugebiet Gehrde")
    assert abo_regel.trifft_grob(REGEL_GRUNDSCHULE, nur_vorgangswort) is False


def test_grobe_kandidatur_verlangt_den_vorgang_noch_nicht():
    # Nennt der Betreff die Sache, aber nicht den Vorgang, muss das Dokument
    # Kandidat werden - der Vorgang steht dann meist im Volltext.
    nur_sache = _doc("Grundschule Am Lindenhof; hier: Kostenschätzung")
    assert abo_regel.matches(REGEL_GRUNDSCHULE, nur_sache) is False
    assert abo_regel.trifft_grob(REGEL_GRUNDSCHULE, nur_sache)


def test_grobe_kandidatur_ist_ortsblind_aber_nicht_wahllos():
    # Der Ortsbezug wird in der Kandidatur NICHT geprüft: dort liegt meist nur
    # der Betreff vor, und der nennt den Ort oft nicht ("Neubau Grundschule
    # Nordheide"). Geprüft wird er, sobald der Volltext da ist.
    fremd = _doc("Grundschulneubau; hier: Raumprogramm", slug="melle")
    assert abo_regel.trifft_grob(REGEL_GRUNDSCHULE, fremd)
    # Ausschlüsse gelten trotzdem sofort - sie sind billig und eindeutig.
    kita = _doc("Neubau der Kindertagesstätte Regenbogen")
    assert abo_regel.trifft_grob(REGEL_GRUNDSCHULE, kita) is False


def test_kurzer_ortsname_matcht_nicht_mitten_im_fremdwort():
    # Realfälle: der Ortsteil "Powe" traf "PowerPoint" und "powered by",
    # "Belm" traf "Belmer Bach". Solche Zufallstreffer holten Dokumente
    # fremder Kommunen in die Vorschau.
    hay = abo_regel.haystack(
        _doc("PowerPoint-Präsentation zum Belmer Bach, powered by cardo"))
    assert abo_regel.ort_trifft("powe", hay) is False
    assert abo_regel.ort_trifft("belm", hay) is False
    # Als eigenes Wort muss der Ort natürlich treffen.
    assert abo_regel.ort_trifft("belm", abo_regel.haystack(_doc("Rat in Belm")))
    # Längere Ortsnamen dürfen Ableitungen fangen ("Glandorfer Rat").
    assert abo_regel.ort_trifft(
        "glandorf", abo_regel.haystack(_doc("Glandorfer Ratssitzung")))


def test_kurzer_term_braucht_wortgrenze():
    # "rat" darf nicht in "Beratung", "Vorrat", "Apparat" anschlagen - sonst
    # trifft ein Abo auf "Rat" praktisch jedes kommunale Dokument.
    hay = abo_regel.haystack(_doc("Beratung über die Vorratsdatenhaltung"))
    assert abo_regel.term_trifft("rat", hay) is False
    assert abo_regel.term_trifft("beratung", hay)


def test_langer_term_matcht_im_kompositum():
    # Umgekehrt MUSS ein langer, spezifischer Stamm mitten im Wort greifen -
    # deutsche Verwaltungssprache klebt alles zusammen.
    hay = abo_regel.haystack(_doc("Feuerwehrgerätehaus Ankum: Erweiterung"))
    assert abo_regel.term_trifft("feuerwehr", hay)
    assert abo_regel.term_trifft("geraetehaus", hay)


def test_volltext_wird_mitdurchsucht():
    # Der entscheidende Fall: das Thema steht nur auf Seite 14 einer Anlage,
    # nicht im Betreff.
    regel = {"any_of": [["windpark"]]}
    doc = _doc("Bauleitplanung; hier: Aufstellungsbeschluss")
    assert abo_regel.matches(regel, doc) is False
    assert abo_regel.matches(
        regel, doc, volltext="... Ausweisung von Flächen für den Windpark ...")


def test_doktyp_filter_greift_nur_wenn_gesetzt():
    regel = dict(REGEL_GRUNDSCHULE, doktypen=["protokoll"])
    vorlage = _doc("Grundschulneubau; hier: Raumprogramm", doktyp="vorlage")
    protokoll = _doc("Grundschulneubau; hier: Raumprogramm", doktyp="protokoll")
    assert abo_regel.matches(regel, vorlage) is False
    assert abo_regel.matches(regel, protokoll)
    # Ohne doktypen-Angabe zählen alle Dokumentarten.
    assert abo_regel.matches(REGEL_GRUNDSCHULE, vorlage)
