"""Tests für die reinen Doktyp-/Kommune-Klassifizierer (doktypen.py).

Verhalten, nicht Implementierung: geprüft wird, dass die realen RIS-Marker
(PR/NÖ/BÜ/PRO/VO ...) und Label-Texte auf die kanonischen Doktyp-Klassen
abgebildet werden. Kein Netzwerk nötig.
"""
import doktypen as D
from tests import portal_cfgs as PC


# ---- classify_doktyp: Marker haben Vorrang vor dem Label -------------------
def test_marker_protokoll_varianten():
    # Session-Marker aus den echten Quellen: PR (Melle), NÖ (GMH), PRO (Bersenbrück)
    assert D.classify_doktyp("Protokoll öffentlich", "PR") == "protokoll"
    assert D.classify_doktyp("Niederschrift", "NÖ") == "protokoll"
    assert D.classify_doktyp("Protokoll Alfhausen", "PRO") == "protokoll"
    assert D.classify_doktyp("Niederschrift nicht öffentlich", "NNÖ") == "protokoll"


def test_marker_beschlussuebersicht_und_tagesordnung_und_vorlage():
    assert D.classify_doktyp("Beschlussübersicht", "BÜ") == "beschlussuebersicht"
    assert D.classify_doktyp("Tagesordnung", "TO") == "tagesordnung"
    assert D.classify_doktyp("Einladung", "EL") == "einladung"
    # 'EI' ist der real beobachtete Session-Marker für Einladungen (Melle/Bersenbrück)
    assert D.classify_doktyp("SG Einladung SGR öffentlich", "EI") == "einladung"
    assert D.classify_doktyp("Beschlussvorlage 01/2026/0027", "VO") == "vorlage"


def test_ohne_marker_wird_das_label_klassifiziert():
    assert D.classify_doktyp("Protokoll gesamt") == "protokoll"
    assert D.classify_doktyp("Niederschrift öffentlich") == "protokoll"
    assert D.classify_doktyp("Beschlussübersicht") == "beschlussuebersicht"
    assert D.classify_doktyp("Tagesordnung zur Ratssitzung") == "tagesordnung"
    assert D.classify_doktyp("Einladung Rat") == "einladung"


def test_beschlussvorlage_ist_vorlage_nicht_beschluss():
    # 'Beschlussvorlage' enthält 'Beschluss' - darf trotzdem NICHT als
    # Beschlussübersicht klassifiziert werden.
    assert D.classify_doktyp("Beschlussvorlage") == "vorlage"
    assert D.classify_doktyp("Mitteilungsvorlage") == "vorlage"
    assert D.classify_doktyp("Antrag der SPD-Fraktion") == "vorlage"


def test_anlagen_und_praesentationen():
    assert D.classify_doktyp("Alle Anlagen") == "anlage"
    assert D.classify_doktyp("Präsentation zur Ausschusssitzung") == "anlage"
    assert D.classify_doktyp("Anlage 2 Vorentwurf BPlan") == "anlage"


def test_unbekanntes_wird_sonstige():
    assert D.classify_doktyp("Irgendein Dokument") == "sonstige"
    assert D.classify_doktyp("") == "sonstige"


# ---- refine_vorlagenart: Änderungsantrag aus dem Titel ableiten ------------
def test_aenderungsantrag_im_titel_ersetzt_die_art():
    # Titel-Keyword schlägt das strukturierte Art-Feld: aus 'Antrag' wird
    # 'Änderungsantrag' (der beobachtete OParl-Fall).
    assert D.refine_vorlagenart(
        "Antrag",
        "Marktstraße / Antrag der SPD-Fraktion - Änderungsantrag der CDU-Fraktion",
    ) == "Änderungsantrag"


def test_ohne_aenderungsantrag_bleibt_die_art_unveraendert():
    # Kein Titel-Marker -> die strukturierte Art wird 1:1 durchgereicht.
    assert D.refine_vorlagenart("Beschlussvorlage", "Neubau Kita Musterstraße") == "Beschlussvorlage"
    assert D.refine_vorlagenart("Antrag", "Antrag der SPD-Fraktion zum Radverkehr") == "Antrag"


def test_aenderungsantrag_erkennung_ist_case_insensitive_und_teilstring():
    # Groß-/Kleinschreibung egal; auch als Teil eines Kompositums/Klammerzusatzes.
    assert D.refine_vorlagenart("Antrag", "ÄNDERUNGSANTRAG der CDU zu TOP 5") == "Änderungsantrag"
    assert D.refine_vorlagenart(
        "Antrag", "Stadtbibliothek Musterweg 4 (Änderungsantrag zu Top 7)"
    ) == "Änderungsantrag"


def test_refine_vorlagenart_vertraegt_leeren_betreff():
    # Kein Betreff (None/leer) -> kein Crash, Art bleibt erhalten.
    assert D.refine_vorlagenart("Antrag", "") == "Antrag"
    assert D.refine_vorlagenart("Mitteilungsvorlage", None) == "Mitteilungsvorlage"


# ---- protokoll_status: vorläufig (Entwurf) vs. genehmigt --------------------
def test_protokoll_status_erkennt_genehmigt_und_vorlaeufig():
    assert D.protokoll_status("Genehmigte Niederschrift") == "genehmigt"
    assert D.protokoll_status("Niederschrift (genehmigt)") == "genehmigt"
    assert D.protokoll_status("Vorläufige Niederschrift") == "vorlaeufig"
    assert D.protokoll_status("Niederschrift - Entwurf") == "vorlaeufig"
    # Ohne Hinweis: unbekannt (None)
    assert D.protokoll_status("Protokoll öffentlich") is None
    assert D.protokoll_status("") is None


# ---- kommune_from_dienststelle: Samtgemeinde-Aufsplittung ------------------
def test_kommune_aus_dienststelle_erkennt_mitgliedskommune():
    # Bersenbrück: dienststelle trägt die eigentliche Kommune
    assert D.kommune_from_dienststelle("Stadt Bersenbrück") == "Stadt Bersenbrück"
    assert D.kommune_from_dienststelle("Gemeinde Alfhausen") == "Gemeinde Alfhausen"
    assert D.kommune_from_dienststelle("Samtgemeinde Bersenbrück") == "Samtgemeinde Bersenbrück"
    assert D.kommune_from_dienststelle("Gemeinde Eggermühlen") == "Gemeinde Eggermühlen"


def test_kommune_extrahiert_praefix_aus_langem_freitext():
    # Wenn die Kommune eingebettet ist, wird der kanonische Kopf herausgezogen
    assert D.kommune_from_dienststelle(
        "Stadt Bersenbrück - Fachbereich Bauen") == "Stadt Bersenbrück"


def test_kommune_fallback_auf_stadt_wenn_nicht_erkennbar():
    # Kein Kommune-Präfix erkennbar -> Fallback auf die übergebene Stadt
    assert D.kommune_from_dienststelle("Fachbereich Finanzen", fallback="Musterstadt") == "Musterstadt"
    assert D.kommune_from_dienststelle("", fallback="Melle") == "Melle"
    assert D.kommune_from_dienststelle(None, fallback="Melle") == "Melle"


def test_kommune_nur_mandant_verwirft_eingebettete_fremdkommune():
    # `nur_mandant=True` (Index-Heilung): der Freitext muss GANZ die Kommune sein.
    # Sonst zöge die Heilung aus einem Gremien-/Fachbereichsnamen eine fremde
    # Kommune:
    assert D.kommune_from_dienststelle(
        "FD 8 Gesundheitsdienst für Landkreis und Stadt Osnabrück",
        fallback="Landkreis Osnabrück", nur_mandant=True) == "Landkreis Osnabrück"
    assert D.kommune_from_dienststelle(
        "Rat der Gemeinde Beispielheide", fallback="Beispielheide", nur_mandant=True) == "Beispielheide"
    assert D.kommune_from_dienststelle(
        "Rat der Stadt Probetal am See", fallback="Probetal a. S.", nur_mandant=True) == "Probetal a. S."


def test_kommune_nur_mandant_nimmt_den_reinen_mandanten():
    # Session-Portale tragen im selben Feld den Mandanten - der IST die Kommune.
    for txt in ("Gemeinde Rieste", "Stadt Bersenbrück", "Samtgemeinde Bersenbrück",
                "Stadt Melle", " Gemeinde Alfhausen "):
        assert D.kommune_from_dienststelle(
            txt, fallback="Bersenbrück", nur_mandant=True) == txt.strip()


# ---- protokollauszug: der Auszug ist kein Vollprotokoll --------------------
def test_auszug_schlaegt_den_protokoll_marker():
    # Bersenbrück hängt seinen Auszügen denselben Marker 'PRO' an wie der
    # Niederschrift (live geprüft, 31 Fälle). Der Marker darf hier NICHT
    # gewinnen — sonst ist ein Auszug über einen einzigen TOP nicht vom
    # Vollprotokoll der Sitzung zu unterscheiden.
    assert D.classify_doktyp("Auszug Protokoll TOP 4", "PRO") == "protokollauszug"
    assert D.classify_doktyp("Auszug Protokoll Rat Gehrde Ö11", "PRO") == "protokollauszug"


def test_beschlusstext_ist_ein_auszug_keine_beschlussuebersicht():
    # Gegen die frühere Einordnung als 'beschlussuebersicht'. Ein
    # „Beschlusstext <Vorlagennummer>" ist der Protokollabschnitt EINER Vorlage
    # (Beratungsverlauf + Abstimmungsergebnis), nicht die Ergebnisliste der
    # ganzen Sitzung. Beide Schreibweisen kommen vor: "Beschlußtext" und
    # "Beschlusstext".
    assert D.classify_doktyp("Beschlusstext 2026/0217") == "protokollauszug"
    assert D.classify_doktyp(
        "Beschlußtext BV-12/2026 (öffentlich) Ortsrat Nord 03.03.2026 "
        "(Stand: 10.03.2026)") == "protokollauszug"
    assert D.classify_doktyp(
        "Beschlusstext TOP 4 (öffentlich) Gemeinderat Musterwald 12.05.2026") == "protokollauszug"
    # Die echte Sitzungs-Beschlussübersicht bleibt, was sie war (Melle-Label
    # aus dem Live-Index, 85 Stück).
    assert D.classify_doktyp("Beschlussübersicht öffentlich") == "beschlussuebersicht"
    assert D.classify_doktyp("Beschlussübersicht", "BÜ") == "beschlussuebersicht"


def test_auszug_varianten_aus_den_echten_labels():
    # Alle vier Schreibweisen stehen so im Live-Bestand (SessionNet).
    assert D.classify_doktyp("Protokollauszug - TOP 09") == "protokollauszug"
    assert D.classify_doktyp("Auszug Protokollgenehmigung (Sitzung 07.05.2025)") == "protokollauszug"
    assert D.classify_doktyp("Auszug ProtokollTOP 2") == "protokollauszug"
    assert D.classify_doktyp("Auszug aus der Niederschrift vom 12.03.2026") == "protokollauszug"


def test_ein_blosser_auszug_ist_kein_protokollauszug():
    # "Auszug" allein trägt keine Aussage über ein Protokoll — im Bestand sind
    # das durchweg Karten-, Plan- und Konzeptauszüge als Vorlagen-Anlage.
    assert D.classify_doktyp("Anlage 3 - Kartenauszug") == "anlage"
    assert D.classify_doktyp("Auszug B-Plan mit Baufenster") == "sonstige"
    assert D.classify_doktyp("Auszug Raumordnungsatlas LKOS-UDB") == "sonstige"


# --- kommune_aus_suffix: blanker Ortsname am Ende des Gremiumnamens ---------
# Namen im Stil der Kalender von Amt Eichenwalde und VG Tulpenau-Nelkenfeld.
# Der Genitiv des Kalenders ("Bauausschusses Tulpenau")
# endet auf denselben Ortsnamen wie der Nominativ im Detail.
_EICHENWALDE = ("Gemeinde Moosdorf", "Gemeinde Heideloh", "Gemeinde Lupinenau",
            "Gemeinde Groß Mohnbüll", "Gemeinde Distelkamp")


def test_kommune_aus_suffix_findet_die_gemeinde_am_zeilenende():
    from doktypen import kommune_aus_suffix
    assert kommune_aus_suffix("Gemeindevertretung Moosdorf", _EICHENWALDE, "Amt Eichenwalde") == "Gemeinde Moosdorf"
    assert kommune_aus_suffix("Sitzung des Finanzausschusses Distelkamp", _EICHENWALDE,
                              "Amt Eichenwalde") == "Gemeinde Distelkamp"
    assert kommune_aus_suffix("Sitzung des Ausschusses für Soziales und Kultur Heideloh",
                              _EICHENWALDE, "Amt Eichenwalde") == "Gemeinde Heideloh"
    # Zwei Wörter im Ortsnamen: tokenweise, nicht zeichenweise.
    assert kommune_aus_suffix("Gemeindevertretung Groß Mohnbüll", _EICHENWALDE,
                              "Amt Eichenwalde") == "Gemeinde Groß Mohnbüll"


# Ein Amt mit Doppelnamen: der amtliche Ortsname trägt einen Zusatz,
# die Registry den Kurznamen. Ohne Zusatz-Abgleich landeten Rat und Fraktionen
# von Efeuberg und Hopfenwisch auf dem Amt.
_DOPPELAMT = ("Gemeinde Efeuberg", "Gemeinde Hopfenwisch", "Gemeinde Brombeerau")


def test_kommune_aus_suffix_ueberspringt_den_ortszusatz():
    from doktypen import kommune_aus_suffix
    amt = "Amt Efeuberg-Brombeerau"
    assert kommune_aus_suffix("SPD-Fraktion Efeuberg (Musterland)", _DOPPELAMT, amt) == "Gemeinde Efeuberg"
    assert kommune_aus_suffix("Gemeindevertretung Efeuberg (Musterland)", _DOPPELAMT, amt) == "Gemeinde Efeuberg"
    assert kommune_aus_suffix("Gemeindevertretung Hopfenwisch b.M.", _DOPPELAMT, amt) == "Gemeinde Hopfenwisch"
    assert kommune_aus_suffix("KWV Kommunale Wählervereinigung Hopfenwisch b.M.",
                              _DOPPELAMT, amt) == "Gemeinde Hopfenwisch"
    assert kommune_aus_suffix("Schulverband Efeuberg (Musterland)", _DOPPELAMT, amt) == amt


def test_kommune_aus_suffix_amtseigenes_bleibt_beim_portal():
    from doktypen import kommune_aus_suffix
    for g in ("Sitzung des Hauptausschusses des Amtes Eichenwalde",
              "Sitzung des Amtsausschusses des Amtes Eichenwalde",
              "Schulverband Grundschule Haferkoog",
              "Verbandsversammlung Zweckverband Lupinenau"):
        assert kommune_aus_suffix(g, _EICHENWALDE, "Amt Eichenwalde") == "Amt Eichenwalde", g


def test_kommune_aus_suffix_ohne_treffer_oder_ohne_namen_faellt_zurueck():
    from doktypen import kommune_aus_suffix
    assert kommune_aus_suffix("Jugendbeirat", _EICHENWALDE, "Amt Eichenwalde") == "Amt Eichenwalde"
    assert kommune_aus_suffix("Gemeindevertretung Moosdorf", (), "Amt Eichenwalde") == "Amt Eichenwalde"
    assert kommune_aus_suffix("", _EICHENWALDE, None) is None


def test_kommune_aus_suffix_stadt_als_mitglied():
    from doktypen import kommune_aus_suffix
    namen = ("Stadt Tulpenau", "Gemeinde Salbeikamp", "Gemeinde Moosbrand-Nelkenfeld")
    assert kommune_aus_suffix("Bauausschusses Tulpenau", namen, "Amt Nelkenfeld") == "Stadt Tulpenau"
    assert kommune_aus_suffix("Bau- und Wegeausschusses Moosbrand-Nelkenfeld", namen,
                              "Amt Nelkenfeld") == "Gemeinde Moosbrand-Nelkenfeld"
    # "Amtsausschuss Nelkenfeld" endet auf keinem Gemeindenamen UND ist amtseigen.
    assert kommune_aus_suffix("Amtsausschuss Nelkenfeld", namen,
                              "Amt Nelkenfeld") == "Amt Nelkenfeld"


def test_sitzungsdokument_bekanntmachung_ist_die_einladung():
    """An der SITZUNG ist die „Bekanntmachung" die Ladung (ALLRIS classic und
    net); allgemein bleibt sie „sonstige" (Auslegung eines Bebauungsplans)."""
    assert D.classify_sitzungsdoktyp("Bekanntmachung") == "einladung"
    assert D.classify_sitzungsdoktyp("Öffentliche Bekanntmachung") == "einladung"
    assert D.classify_doktyp("Öffentliche Bekanntmachung") == "sonstige"
    # Eichenwalde kürzt die Niederschrift ab.
    assert D.classify_sitzungsdoktyp("Nied. öffentl.") == "protokoll"
    assert D.classify_sitzungsdoktyp("Niederschrift öffentlich") == "protokoll"
    assert D.classify_sitzungsdoktyp("Tagesordnung") == "tagesordnung"


def test_kirschfeld_kuerzt_die_niederschrift_noch_kuerzer_ab():
    """Kirschfeld schreibt „Nie. öffentlich" an die Sitzung (to010_r).
    Unerkannt fehlte dort jedes Protokoll."""
    assert D.classify_sitzungsdoktyp("Nie. öffentlich") == "protokoll"
    # Nur die Abkürzung am Anfang, kein beliebiges Wort mit „Nie".
    assert D.classify_sitzungsdoktyp("Niendorfer Straße, Lageplan") == "sonstige"


def test_sessionnet_bekanntmachung_bm_ist_die_einladung():
    """SessionNet markiert die Ladung mit „BM" (22 von 27 Portalen, 2026-09-24
    an je zwei PDFs geprüft: Datum, Uhrzeit, Tagesordnung). Ein Inselportal nennt sie
    „Aushang"; der Marker entscheidet."""
    assert D.classify_sitzungsdoktyp("Öffentliche Bekanntmachung", "BM") == "einladung"
    assert D.classify_sitzungsdoktyp("Aushang Ausschüsse", "BM") == "einladung"
    assert D.classify_sitzungsdoktyp("", "BM") == "einladung"
    # Andere Marker behalten Vorrang wie bisher.
    assert D.classify_sitzungsdoktyp("Niederschrift", "NÖ") == "protokoll"


def test_absage_und_pressemitteilung_sind_keine_einladung():
    """Belm meldet einen Sitzungsausfall als Bekanntmachung, Fürstenau hängt
    eine Pressemitteilung unter BM. Beides ist keine Ladung; als Einladung
    geführt, behauptete die Ansicht eine Sitzung, die nicht stattfindet."""
    assert D.classify_sitzungsdoktyp("Öffentliche Bekanntmachung Sitzungsausfall", "BM") == "sonstige"
    assert D.classify_sitzungsdoktyp("Bekanntmachung: Sitzung entfällt") == "sonstige"
    assert D.classify_sitzungsdoktyp("Pressemitteilung", "BM") == "sonstige"
    assert D.classify_sitzungsdoktyp("Absage der Sitzung", "BM") == "sonstige"
    assert D.classify_sitzungsdoktyp("Bekanntmachung Ausfall der Sitzung", "BM") == "sonstige"
    # Eine geänderte Ladung bleibt eine Ladung: nur die Absage der SITZUNG zählt.
    assert D.classify_sitzungsdoktyp("Amtliche Bekanntmachung (TOP 5 entfällt)", "BM") == "einladung"
    assert D.classify_sitzungsdoktyp("Bekanntmachung Stromausfall-Übung", "BM") == "einladung"


def test_amtseigen_aus_der_registry_schlaegt_den_suffix():
    """Ein Verband, dessen Name auf einer Gemeinde endet, gehört dem Amt, wenn
    die Registry ihn unter `amtseigen` nennt. Die Regel steht an EINER Stelle,
    damit ALLRIS classic, ALLRIS net und regisafe sie gleich anwenden."""
    namen = ("Gemeinde Haferkoog", "Gemeinde Moosdorf")
    assert D.kommune_aus_suffix("Gemeindevertretung Haferkoog", namen, "Amt Eichenwalde",
                                amtseigen=("Grundschule Haferkoog",)) == "Gemeinde Haferkoog"
    assert D.kommune_aus_suffix("Schulverband der Grundschule Haferkoog", namen, "Amt Eichenwalde",
                                amtseigen=("Grundschule Haferkoog",)) == "Amt Eichenwalde"


def test_vorlagenart_karte_der_registry():
    """Stand 2026-10-07: wo die Sammelart nachweislich immer ein Beschluss
    ist (Volltext: Papenburg 80/80, Efeuberg-Brombeerau 100 %), führt die Pipeline
    sie als Beschlussvorlage."""
    from doktypen import vorlagenart_nach_karte
    import adapter_gremieninfo as GI
    for cfg, roh in ((GI.CITIES["papenburg"], "Sitzungsvorlage"),
                     (PC.cfg("allrisnetm"), "Vorlage")):
        assert vorlagenart_nach_karte(cfg, roh) == "Beschlussvorlage", cfg["slug"]
        assert vorlagenart_nach_karte(cfg, "Mitteilungsvorlage") == "Mitteilungsvorlage"
    assert vorlagenart_nach_karte(GI.CITIES["dornum"], "Sitzungsvorlage") == "Sitzungsvorlage"
