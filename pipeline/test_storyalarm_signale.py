"""Auslöser und Negativfilter der Stufe 1.

Alle Sätze sind für diese Tests formuliert, in der Form kommunaler Vorlagen
und Protokolle; Kommune, Personen, Fraktionen und Nummern sind erfunden.
"""
import json
import pathlib

import storyalarm_signale as sig

HEUTE = "2026-10-12"
FIXTURE = json.loads((pathlib.Path(__file__).parent / "tests" / "fixtures"
                      / "storyalarm-belege.json").read_text(encoding="utf-8"))["status"]
PERSONEN = [  # Form wie personen-index.json, fraktion_je_kommune["Musterstadt"]
    {"name": "Greta Wiesenkamp", "fraktion": "Fraktion Liste Ahorn"},
    {"name": "Ole Ulmenbrook", "fraktion": None},
    {"name": "Ole Ulmenbrook", "fraktion": "Fraktion Liste Ahorn"},
    {"name": "Svenja Krähenfeld", "fraktion": "Fraktion Liste Linde"},
    {"name": "Bernd Erlenbach-Sturm", "fraktion": "Fraktion Liste Linde"},
    {"name": "Jonas Sonnberg", "fraktion": "fraktionslos"},
    {"name": "Leonie Haselhoff", "fraktion": "Fraktion Liste Föhre"},
    {"name": "Tobias Haselhoff", "fraktion": None},
    {"name": "Rainer Tannhäuser", "fraktion": "Gruppe Ahorn/Birke"},
    {"name": "Ida Möwenfeld", "fraktion": "Fraktion Liste Birke"},
    {"name": "Paul Birkholt", "fraktion": "fraktionslos"},
]


def _rec(vid, art="Beschlussvorlage", nummer="DS/2099/0001", betreff="Testvorlage",
         beratungen=None):
    return {"id": vid, "slug": "musterstadt", "vorlagenart": art, "vorlagennummer": nummer,
            "betreff": betreff, "freigabedatum": "2026-01-01",
            "pdf_view_url": f"https://storage.googleapis.com/b/musterstadt/vorlagen/{nummer.replace('/', '_')}/00_vorlage.pdf",
            "beratungen": beratungen or []}


def _belege(vid, rec, eintrag=None, personen=PERSONEN):
    status = {vid: eintrag or FIXTURE[vid]}
    return sig.kandidaten_aus_belegen("musterstadt", status, {vid: rec}, personen, HEUTE)


def _signale(kandidaten):
    return sorted(k["signal"] for k in kandidaten)


# --- Kandidat: Form und Id ---------------------------------------------------

def test_kandidat_traegt_das_vereinbarte_schema_und_eine_stabile_id():
    ks, _, _ = _belege("musterstadt:a01",
                       _rec("musterstadt:a01", "Änderungsantrag", "DS/2024/0871-02"))
    (k,) = [k for k in ks if k["signal"] == "abweichler"]
    assert k["id"].startswith("k-") and len(k["id"]) == 14
    assert k["slug"] == "musterstadt" and k["vorlage_id"] == "musterstadt:a01"
    assert k["datum"] == "2025-04-08" and k["erkannt_am"] == HEUTE and k["status"] == "offen"
    assert k["docid"] == "sitzung__rat-2025-04-08__protokoll"
    assert "Wiesenkamp" in k["fundstelle"] and len(k["fundstelle"]) <= 600
    ks2, _, _ = _belege("musterstadt:a01",
                        _rec("musterstadt:a01", "Änderungsantrag", "DS/2024/0871-02"))
    assert [x["id"] for x in ks2] == [x["id"] for x in ks]


# --- A2 Abweichler -----------------------------------------------------------

def test_vier_ratsmitglieder_neben_einer_fremden_fraktion_sind_abweichler():
    ks, abst, _ = _belege("musterstadt:a01",
                          _rec("musterstadt:a01", "Änderungsantrag", "DS/2024/0871-02"))
    (k,) = [k for k in ks if k["signal"] == "abweichler"]
    assert [p["name"] for p in k["details"]["personen"]] == [
        "Wiesenkamp", "Ulmenbrook", "Krähenfeld", "Erlenbach-Sturm"]
    assert abst[0]["form"] == "akteure" and "abweichler" in abst[0]["signale"]


def test_einzelratsmitglied_ohne_fraktion_ist_kein_abweichler():
    ks, _, stats = _belege("musterstadt:a04", _rec("musterstadt:a04"))
    assert "abweichler" not in _signale(ks)


def test_mehrdeutiger_nachname_wird_nicht_gemeldet():
    # Zwei Krähenfeld mit verschiedenen Fraktionen: lieber schweigen als raten.
    personen = PERSONEN + [{"name": "Uwe Krähenfeld", "fraktion": "Fraktion Liste Föhre"}]
    eintrag = {"ergebnis": "angenommen", "mehrheit": "mehrheitlich", "stufe": "protokoll",
               "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2024-02-20",
               "beleg": "Abstimmungsergebnis: Angenommen, mehrheitlich gegen Frau Krähenfeld",
               "pdf_url": "https://storage.googleapis.com/b/musterstadt/sitzungen/1/protokoll_2.pdf"}
    ks, _, stats = _belege("musterstadt:9", _rec("musterstadt:9"), eintrag, personen)
    assert ks == []
    assert stats["personen_mehrdeutig"] == 1


def test_person_mit_eigener_fraktion_im_selben_teil_ist_kein_abweichler():
    eintrag = {"ergebnis": "angenommen", "mehrheit": "mehrheitlich", "stufe": "protokoll",
               "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2024-02-20",
               "beleg": "Abstimmungsergebnis: Mehrheitlich gegen die Fraktion Liste Linde und Frau Krähenfeld angenommen",
               "pdf_url": None}
    ks, _, _ = _belege("musterstadt:9", _rec("musterstadt:9"), eintrag)
    assert "abweichler" not in _signale(ks)


def test_ausschuss_ohne_akteursnennung_meldet_nichts():
    eintrag = dict(FIXTURE["musterstadt:a01"], gremium="Schul- und Sportausschuss")
    ks, _, stats = _belege("musterstadt:a01", _rec("musterstadt:a01"), eintrag)
    assert ks == []
    assert stats["gremium_ohne_akteure"] == 1


def test_abwesenheit_im_beleg_unterdrueckt_abstimmungssignale():
    eintrag = dict(FIXTURE["musterstadt:a01"],
                   beleg="Abstimmungsergebnis: Herr Tannhäuser ist bei der Abstimmung nicht anwesend. "
                         "Mehrheitlich gegen Frau Wiesenkamp angenommen")
    ks, _, _ = _belege("musterstadt:a01", _rec("musterstadt:a01"), eintrag)
    assert ks == []


# --- A1 Koalitionsbruch ------------------------------------------------------

def test_liste_foehre_gegen_den_rest_der_mehrheitsgruppe_ist_ein_bruch():
    # Fraktion Liste Föhre im Gegenteil, Gruppe Ahorn/Birke und Bürgerunion nicht.
    ks, _, _ = _belege("musterstadt:a03", _rec("musterstadt:a03", "Antrag"))
    (k,) = [k for k in ks if k["signal"] == "koalitionsbruch"]
    assert k["details"]["gruppe"] == "Ahorn/Birke/Föhre/BU"
    assert k["details"]["teile_abweichend"] == ["foehre"]


def test_vor_der_wahlperiode_kein_bruch_aber_ein_grund_in_der_statistik():
    ks, _, stats = _belege("musterstadt:a08", _rec("musterstadt:a08"))
    assert "koalitionsbruch" not in _signale(ks)
    assert any("2021-11-01" in g for g in stats["a1_aus"])


def test_aenderungsantrag_bricht_nur_als_zaehler():
    eintrag = dict(FIXTURE["musterstadt:a03"])
    ks, _, stats = _belege("musterstadt:a03",
                           _rec("musterstadt:a03", "Änderungsantrag", "DS/2026/0815-01"), eintrag)
    assert "koalitionsbruch" not in _signale(ks)
    assert stats["koalitionsbruch_aenderungsantrag"] == 1


def test_wahl_im_betreff_ist_kein_bruch():
    ks, _, _ = _belege("musterstadt:a03",
                       _rec("musterstadt:a03", betreff="Umbesetzung im Werksausschuss"))
    assert "koalitionsbruch" not in _signale(ks)


# --- A3 Verwaltungsspitze ----------------------------------------------------

def test_buergermeister_im_gegenteil_einer_verwaltungsvorlage():
    ks, _, _ = _belege("musterstadt:a05", _rec("musterstadt:a05"),
                       dict(FIXTURE["musterstadt:a05"], ergebnis="abgelehnt"))
    assert "verwaltungsspitze_unterlegen" in _signale(ks)


def test_buergermeister_unterlegen_bei_antrag_nur_zaehler():
    ks, _, stats = _belege("musterstadt:a05", _rec("musterstadt:a05", "Antrag"))
    assert "verwaltungsspitze_unterlegen" not in _signale(ks)
    assert stats["verwaltungsspitze_antrag"] == 1


# --- A5 Verwaltungsvorlage abgelehnt ------------------------------------------

def test_abgelehnte_beschlussvorlage_ja_abgelehnter_antrag_nein():
    eintrag = {"ergebnis": "abgelehnt", "mehrheit": "unklar", "stufe": "beratungsfolge",
               "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-03-24"}
    ks, _, _ = _belege("musterstadt:5", _rec("musterstadt:5"), eintrag)
    assert _signale(ks) == ["verwaltungsvorlage_abgelehnt"]
    ks, _, _ = _belege("musterstadt:5", _rec("musterstadt:5", "Antrag"), eintrag)
    assert ks == []


# --- A6 Wiederholt abgesetzt -------------------------------------------------

def test_zweimal_vertagt_ist_ein_kandidat_einmal_nicht():
    zweimal = [{"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-10-14", "beschluss": "vertagt"},
               {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-12-02", "beschluss": "zurückgezogen"},
               {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-02-17", "beschluss": "ungeändert beschlossen"}]
    rec = _rec("musterstadt:7", beratungen=zweimal)
    ks = sig.kandidaten_absetzungen("musterstadt", [rec], HEUTE)
    (k,) = ks
    assert k["signal"] == "wiederholt_abgesetzt" and k["datum"] == "2025-12-02"
    rec1 = _rec("musterstadt:8", beratungen=zweimal[:1])
    assert sig.kandidaten_absetzungen("musterstadt", [rec1], HEUTE) == []


# --- Familie B ---------------------------------------------------------------

def _meta(**kw):
    m = {"slug": "musterstadt", "vorlage_id": "musterstadt:1", "sitzung_id": None,
         "datum": "2026-01-01", "betreff": "Test", "vorlagenart": "Beschlussvorlage",
         "rolle": "vorlage", "vorlagennummer": "DS/2026/0001", "erkannt_am": HEUTE,
         "ergebnis": None, "nummer_zu_id": {}}
    m.update(kw)
    return m


def _text_signale(text, **kw):
    return _signale(sig.kandidaten_aus_text("DS_2026_0001__00_vorlage", text, _meta(**kw)))


def test_aufsicht_eingeschraenkt_genehmigt_aber_nicht_uneingeschraenkt():
    assert _text_signale("Die Kommunalaufsicht beim Landkreis hat den Haushalt 2024 nur "
                         "eingeschränkt genehmigt und die Kreditermächtigung gekürzt.") == [
        "aufsichts_konflikt"]
    assert _text_signale("Der Wirtschaftsplan des Abwasserbetriebs wurde uneingeschränkt "
                         "genehmigt.") == []


def test_aufsicht_dauernde_leistungsfaehigkeit_ueber_silbentrennung():
    # „fest- gestellt“: Trennung am Zeilenende
    assert _text_signale("Nach Auffassung der Aufsichtsbehörde ist die dauernde Leistungsfähigkeit "
                         "der Stadt für den gesamten Planungszeitraum nicht mehr fest- gestellt.") == [
        "aufsichts_konflikt"]


def test_aufsicht_verneint_oder_pruefvermerk_ist_kein_konflikt():
    assert _text_signale("Die Prüfung der Jahresrechnung hat nach unserem Urteil keinen Anlass "
                         "zu Beanstandungen gegeben.") == []
    assert _text_signale("Im Prüfbericht des Rechnungsprüfungsamtes für 2023 sind keine "
                         "Beanstandungen vermerkt.") == []
    assert _text_signale("Laut Prüfungsmitteilung wurde der Bestätigungsvermerk ohne "
                         "Einschränkung erteilt.") == []


def test_aufsicht_rechtswidrig_als_rednerbehauptung_im_protokoll_zaehlt_nicht():
    text = ("TOP 7 Beratungsverlauf: Ein Ratsmitglied erinnert daran, das Verwaltungsgericht habe "
            "die alte Gebührensatzung für rechtswidrig erklärt. Beschluss: Die Vorlage wird zur "
            "Kenntnis genommen.")
    assert _text_signale(text, rolle="protokoll", vorlage_id=None) == []
    assert _text_signale("Das Oberverwaltungsgericht hat die Satzung für rechtswidrig erklärt.") == [
        "aufsichts_konflikt"]


def test_vorhaben_aufgegeben_betreff_streichliste():
    ks = sig.kandidaten_aus_text("DS_2024_0207__00_vorlage",
                                 "Beschluss: Die in der Anlage genannten Anträge aus dem Rat sind "
                                 "erledigt und werden nicht weiter bearbeitet.",
                                 _meta(betreff="Bearbeitung von Ratsanträgen"))
    assert _signale(ks) == ["vorhaben_aufgegeben"]


def test_vorhaben_im_feld_f_alternativen_ist_kein_abbruch():
    text = ("Beschluss: Der Neubau entsteht am Standort Schulstraße. E. Auswirkungen auf "
            "Arbeitsplätze: keine F. Ggf. Alternativen zum Beschlussvorschlag: Ein Neubau am "
            "Bahnhofsplatz. Dieser Standort wird nicht weiterverfolgt, weil die Fläche zu klein ist. "
            "Den Ratsbeschluss vom 12.05.2020 (DS/2020/0311) hält die Verwaltung damit für nicht "
            "weiterzuverfolgen. G. Beteiligte Stellen: Fachdienst Hochbau")
    assert _text_signale(text) == []


def test_vorhaben_mittlerer_ausloeser_braucht_ratsbeschluss_im_satz():
    assert _text_signale("Der im Ratsbeschluss vom 09.11.2018 vorgesehene Fußgängersteg über den "
                         "Mühlbach wird nicht weiter verfolgt.",
                         vorlagenart="Mitteilungsvorlage") == ["vorhaben_aufgegeben"]
    # „aufgehoben“ ohne Ratsbeschluss im Satz ist Alltag
    assert _text_signale("Die Satzung über die Benutzungsgebühr des Jugendtreffs wird "
                         "aufgehoben.") == []


def test_vorhaben_abgelehnter_antrag_meldet_nichts():
    text = "Beschluss: Die Verwaltung wird beauftragt, das Bauleitplanverfahren einzustellen."
    assert _text_signale(text, vorlagenart="Antrag", ergebnis="abgelehnt") == []
    assert _text_signale(text, vorlagenart="Antrag", ergebnis="angenommen") == ["vorhaben_aufgegeben"]


def test_kostensprung_betragspaar_um_auf():
    # 1.538.000 € → 1.950.000 € (+27 %)
    ks = sig.kandidaten_aus_text(
        "DS_2025_0388__00_vorlage",
        "Beschluss: Der Zuschuss an den Sportverein für den Neubau des Vereinsheims wird um "
        "412.000 € auf insgesamt 1.950.000 € erhöht.",
        _meta(betreff="Kostensteigerung beim Neubau des Vereinsheims"))
    (k,) = ks
    assert k["signal"] == "kostensprung"
    assert k["details"]["betrag_alt"] == 1538000 and k["details"]["betrag_neu"] == 1950000


def test_kostensprung_unter_zehn_prozent_aber_ueber_100000_euro():
    # +164.250,80 € auf 2.871.300,80 € (+6 %)
    assert _text_signale("Die Baukosten steigen um 164.250,80 € auf nunmehr 2.871.300,80 €.") == [
        "kostensprung"]


def test_kostensprung_gebuehr_ist_kein_kostensprung():
    assert _text_signale("Das Entgelt je Saunagang steigt von 4,00 € auf 4,80 €.") == []


def test_kostensprung_mehrbedarf_ohne_paar():
    assert _text_signale("Für die Sanierung der Stadthalle entsteht ein Mehrbedarf von "
                         "rund 760.000 €.") == ["kostensprung"]


def test_kostensprung_nicht_aus_anlagen():
    assert _text_signale("wird um 412.000 € auf insgesamt 1.950.000 € erhöht.", rolle="anlage") == []


def test_eilentscheidung_im_kopf_einer_vorlage():
    assert _text_signale("Beschluss: Der Bürgermeister hat am 14.08.2025 im Wege der "
                         "Eilentscheidung nach § 89 NKomVG überplanmäßige Mittel von 85.000 € "
                         "freigegeben.") == ["eilentscheidung"]
    assert _text_signale("Zuständigkeit für Eilentscheidungen nach § 89 NKomVG",
                         betreff="Änderung der Hauptsatzung") == []


def test_kontrolle_abgegeben_vergabebeirat_aufgeloest():
    assert _text_signale("Beschluss: Der Vergabebeirat wird zum Jahresende aufgelöst; seine "
                         "Aufgaben übernimmt der Finanzausschuss.") == ["kontrolle_abgegeben"]


def test_kontrolle_wertgrenze_ohne_aenderung_ist_routine():
    # KomHKVO-Verweis, keine Änderung einer Wertgrenze
    assert _text_signale("Nach § 12 KomHKVO ist für Investitionen oberhalb der Wertgrenze von "
                         "500.000 € ein Wirtschaftlichkeitsvergleich vorzulegen.") == []


def test_fraktionswechsel_per_betreff():
    ks = sig.kandidaten_aus_text("DS_2025_0142__00_vorlage",
                                 "Beschluss: Nach dem Austritt zweier Mitglieder aus der Fraktion "
                                 "Stadtliste wird die neue Sitzverteilung im Rat festgestellt.",
                                 _meta(betreff="Neufeststellung der Sitzverteilung"))
    (k,) = ks
    assert k["signal"] == "fraktionswechsel"
    assert k["details"]["betrieb"] == "Gruppen-Registry prüfen"


def test_mitwirkungsverbot_im_protokoll_mit_vorlage_davor():
    text = ("zu 4.1 Zuschuss an den Förderverein der Grundschule Am Deich für ein neues Spielgerät "
            "DS/2024/0533 Ö Beratungsverlauf: Ratsfrau Möwenfeld nimmt an Beratung und Abstimmung "
            "nicht teil. Der Ausschuss empfiehlt einstimmig die Annahme.")
    ks = sig.kandidaten_aus_text("sitzung__jha-2024-06__protokoll", text,
                                 _meta(rolle="protokoll", vorlage_id=None, sitzung_id="musterstadt:jha-2024-06",
                                       vorlagennummer=None, betreff="Jugendhilfeausschuss",
                                       nummer_zu_id={"DS/2024/0533": "musterstadt:v-0533"}))
    (k,) = ks
    assert k["signal"] == "mitwirkungsverbot"
    assert k["vorlage_id"] == "musterstadt:v-0533"
    assert k["sitzung_id"] == "musterstadt:jha-2024-06"


def test_mitwirkungsverbot_nicht_in_einer_vorlage():
    assert _text_signale("Frau Möwenfeld nimmt an Beratung und Abstimmung nicht teil.") == []


def test_einladung_wird_nie_durchsucht():
    assert _text_signale("eingeschränkt genehmigt", rolle="einladung") == []


def test_dedup_je_vorlage_und_signal_bevorzugt_die_vorlage():
    a = sig.kandidaten_aus_text("X__01_anlage", "Die Satzung wird für rechtswidrig erklärt.",
                                _meta(rolle="anlage"))
    b = sig.kandidaten_aus_text("X__00_vorlage", "Das Gericht hat den Beschluss für rechtswidrig erklärt.",
                                _meta(rolle="vorlage"))
    (k,) = sig.dedup(a + b)
    assert k["docid"] == "X__00_vorlage"


def test_absetzungen_behalten_ihre_id_wenn_eine_station_dazukommt():
    st = [{"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-10-14", "beschluss": "vertagt"},
          {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-12-02", "beschluss": "vertagt"}]
    (k2,) = sig.kandidaten_absetzungen("musterstadt", [_rec("musterstadt:7", nummer="DS/2025/0466", beratungen=st)], HEUTE)
    dritte = st + [{"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-02-17", "beschluss": "vertagt"}]
    (k3,) = sig.kandidaten_absetzungen("musterstadt", [_rec("musterstadt:7", nummer="DS/2025/0466", beratungen=dritte)], HEUTE)
    assert k3["id"] == k2["id"] and k3["details"]["anzahl"] == 3


def test_absetzungen_familienwechsel_ist_derselbe_kandidat():
    st = [{"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-10-14", "beschluss": "vertagt"},
          {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2025-12-02", "beschluss": "vertagt"}]
    a = sig.kandidaten_absetzungen("musterstadt", [_rec("musterstadt:7", nummer="DS/2025/0466-02", beratungen=st)], HEUTE)
    neu = {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-02-17", "beschluss": "zurückgezogen"}
    b = sig.kandidaten_absetzungen("musterstadt", [_rec("musterstadt:7", nummer="DS/2025/0466-02", beratungen=st),
                                                  _rec("musterstadt:8", nummer="DS/2025/0466-03", beratungen=[neu])], HEUTE)
    assert [k["id"] for k in a] == [k["id"] for k in b]
    assert set(b[0]["details"]["vorlage_ids"]) == {"musterstadt:7", "musterstadt:8"}
