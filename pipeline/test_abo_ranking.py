"""Reihenfolge und Deckel — hier entscheidet sich, was gar nicht erst geprüft wird."""

import abo_ranking

REGEL = {"orte": ["glandorf"],
         "any_of": [["grundschul", "schulanbau"], ["erweiter", "neubau"]]}


def _doc(id_, betreff, datum="2026-01-01"):
    return {"id": id_, "betreff": betreff, "datum": datum, "slug": "glandorf"}


def test_betreff_schlaegt_volltext():
    # Steht das Thema im Betreff, ist es das Thema des Dokuments. Ein
    # Protokoll, das es nur beiläufig erwähnt, rangiert dahinter.
    im_betreff = _doc("a", "Erweiterung der Grundschule Glandorf")
    nur_erwaehnt = _doc("b", "Niederschrift Ratssitzung")
    volltexte = {"b": "Grundschule " * 40}
    assert (abo_ranking.score(REGEL, im_betreff)
            > abo_ranking.score(REGEL, nur_erwaehnt, volltexte["b"]))


def test_dichte_statt_absoluter_zahl():
    # Ein 80-seitiges Protokoll nennt den Begriff öfter als eine dreiseitige
    # Vorlage, die von nichts anderem handelt - trotzdem ist die Vorlage
    # relevanter.
    kurz = _doc("kurz", "Sachstand")
    lang = _doc("lang", "Sachstand")
    dicht = "grundschule saniert " * 5
    duenn = "grundschule " * 10 + "beliebiger anderer text " * 400
    assert (abo_ranking.score(REGEL, kurz, dicht)
            > abo_ranking.score(REGEL, lang, duenn))


def test_deckel_schneidet_nicht_nach_datum():
    # Der eigentliche Fehler aus dem Praxislauf: Ein relevantes, aber älteres
    # Dokument darf nicht vom Deckel getroffen werden, während 400 belanglose
    # neuere durchkommen.
    relevant_alt = _doc("relevant", "Erweiterung der Grundschule Glandorf",
                        datum="2025-01-01")
    belanglos_neu = [_doc(f"neu{i}", "Vergabe von Reinigungsleistungen",
                          datum="2026-08-0" + str(i % 9))
                     for i in range(50)]
    geordnet = abo_ranking.vorsortiere(REGEL, belanglos_neu + [relevant_alt])
    assert geordnet[0]["id"] == "relevant"


def test_bei_gleichem_rang_gewinnt_das_neuere():
    alt = _doc("alt", "Grundschule Glandorf", datum="2025-01-01")
    neu = _doc("neu", "Grundschule Glandorf", datum="2026-08-01")
    assert abo_ranking.vorsortiere(REGEL, [alt, neu])[0]["id"] == "neu"


def test_ortsname_im_betreff_hebt_gegen_gleichnamiges_anderswo():
    hier = _doc("hier", "Grundschule Glandorf: Anbau")
    woanders = _doc("woanders", "Grundschule Am Lindenhof: Anbau")
    assert abo_ranking.score(REGEL, hier) > abo_ranking.score(REGEL, woanders)
