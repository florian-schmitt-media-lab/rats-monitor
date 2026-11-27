"""Tests für protokollauszug.py — Beratungsergebnis erkennen und den passenden
Protokollabschnitt aus dem Sitzungs-Volltext schneiden.

Kein Netz/GCS: alle Helfer sind rein. Die Protokolltexte bilden die Dialekte
der RIS-Familien nach; Orte und Personen der Testportale sind Fantasiewerte.
"""

import protokollauszug as pa


# Wortgetreu gekürzt aus lkos/text/sitzung__1564__protokoll_165014.txt:
# Inhaltsverzeichnis zuerst, danach der Protokollteil mit 'TOP <n>'-Marken.
ALLRIS_PROTOKOLL = (
    "Die Landrätin Osnabrück, 2. März 2026 Sitzung des Ausschusses für "
    "Kinder, Jugend und Familie Protokoll Sitzungstermin: Montag, 01.06.2026 "
    "1.2. Feststellung der Tagesordnung 2. 3. 4. 5. "
    "Förderung von Kindern in Tageseinrichtungen und Kindertagespflege "
    "Vorlage: VO/2026/118 "
    "5.1. Antrag SPD/UWG Gruppe: Mindestens eine I-Gruppe für jede Kita "
    "Vorlage: VO/2026/118-1 "
    "Seite: 3/11 P r o t o k o l l: Öffentlicher Teil: "
    "TOP 1 Sitzungseröffnung Ausschussvorsitzende Olbricht eröffnet die Sitzung. "
    "TOP 5 Förderung von Kindern in Tageseinrichtungen und Kindertagespflege "
    "Vorlage: VO/2026/118 "
    "Anhand einer Präsentation gibt Abteilungsleiterin Erlenbruch Erläuterungen."
    "Beschluss: Der Bericht wird in der vorgelegten Fassung beschlossen. "
    "Abstimmungsergebnis: Einstimmig "
    "TOP 5.1 Antrag SPD/UWG Gruppe: Mindestens eine I-Gruppe für jede Kita "
    "Vorlage: VO/2026/118-1 KA Tolsdorf erläutert den Antrag der SPD/UWG Gruppe."
)


def test_auszug_schneidet_den_top_abschnitt_zur_vorlagennummer():
    auszug = pa.auszug_aus_protokoll(ALLRIS_PROTOKOLL, "VO/2026/118")
    assert auszug is not None
    assert auszug.startswith("TOP 5 Förderung von Kindern")
    assert "Abstimmungsergebnis: Einstimmig" in auszug
    # Der Folge-TOP gehört zu einer ANDEREN Vorlage und darf nicht mitkommen.
    assert "KA Tolsdorf" not in auszug


def test_treffer_nur_im_inhaltsverzeichnis_ergibt_keinen_auszug():
    # VO/2026/999 steht in der Tagesordnung, wurde aber nicht behandelt.
    text = (
        "Tagesordnung 5. Irgendein abgesetzter Punkt Vorlage: VO/2026/999 "
        "P r o t o k o l l: TOP 1 Sitzungseröffnung Nichts weiter."
    )
    assert pa.auszug_aus_protokoll(text, "VO/2026/999") is None


def test_ergaenzungsnummer_gilt_als_eigene_vorlage():
    # 'VO/2026/118' darf nie den Abschnitt von 'VO/2026/118-1' liefern.
    haupt = pa.auszug_aus_protokoll(ALLRIS_PROTOKOLL, "VO/2026/118")
    ergaenzung = pa.auszug_aus_protokoll(ALLRIS_PROTOKOLL, "VO/2026/118-1")
    assert haupt.startswith("TOP 5 Förderung")
    assert ergaenzung.startswith("TOP 5.1 Antrag SPD/UWG")
    assert "SPD/UWG" not in haupt


# OParl-Protokoll im cc-eGov-Dialekt („Zu n"), frei formuliert.
OPARL_PROTOKOLL = (
    "Niederschrift öffentlicher Teil 12. Sitzung des Ausschusses für Mobilität "
    "und Klimaschutz "
    "4.1 Radverkehrsplan Innenstadt - Zwischenbericht BV-26-0418 "
    "4.2 Fahrradstraße Lindenallee - Einrichtung BV-26-0431 "
    "Zu 4.1 Radverkehrsplan Innenstadt - Zwischenbericht BV-26-0418 "
    "Beratungsverlauf: Die Verwaltung erläutert den Planungsstand. Beschluss: Der "
    "Bericht wird zur Kenntnis genommen. Abstimmungsergebnis: Einstimmig angenommen "
    "Zu 4.2 Fahrradstraße Lindenallee - Einrichtung BV-26-0431 "
    "Beratungsverlauf: Fragen zur Parksituation werden beantwortet. Beschluss: Die "
    "Lindenallee wird als Fahrradstraße ausgewiesen. Abstimmungsergebnis: Einstimmig angenommen "
    "Zu 5 Mitteilungen der Verwaltung"
)


def test_auszug_erkennt_auch_die_oparl_schreibweise_zu_nummer():
    auszug = pa.auszug_aus_protokoll(OPARL_PROTOKOLL, "BV-26-0431")
    assert auszug.startswith("Zu 4.2 Fahrradstraße")
    assert auszug.endswith("Einstimmig angenommen")
    assert "Zu 5" not in auszug


def test_abschnitt_mit_reinem_stimmenblock_zaehlt_als_behandlung():
    # Der Landkreis druckt bei Haushaltsvorlagen keinen Beschlusssatz, nur Zahlen.
    text = (
        "P r o t o k o l l: TOP 4 Anderer Punkt Vorlage: VO/2026/001 Nur Bericht. "
        "TOP 5 Produkthaushalt 2026 Teilbudget Soziales Vorlage: VO/2026/002 "
        "Frau Lindhorst stellt den Produkthaushalt vor. "
        "Ja-Stimmen : 15 Nein-Stimmen: 0 Enthaltungen : 0 "
        "TOP 6 Bericht des Vorstandes"
    )
    auszug = pa.auszug_aus_protokoll(text, "VO/2026/002")
    assert auszug.startswith("TOP 5 Produkthaushalt")
    assert pa.hat_ergebnis(auszug)


def test_blosse_erwaehnung_ist_kein_ergebnis():
    text = ("P r o t o k o l l: TOP 3 Anfragen Ein Mitglied verweist auf "
            "Vorlage: VO/2026/007 aus der Vorsitzung. TOP 4 Naechster Punkt")
    auszug = pa.auszug_aus_protokoll(text, "VO/2026/007")
    assert auszug is not None
    assert not pa.hat_ergebnis(auszug)


def test_text_key_spiegelt_den_sidecar_pfad_der_volltext_pipeline():
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "oparla/sitzungen/2210/protokoll_5530.pdf")
    assert (pa.sitzungs_text_key("oparla", url)
            == "oparla/text/sitzung__2210__protokoll_5530.txt")


def test_text_key_ohne_passenden_praefix_ist_none():
    assert pa.sitzungs_text_key("oparla", "https://example.org/fremd.pdf") is None


# --- Fundstellen-Index -----------------------------------------------------
# Fake-Bucket im Hausmuster (test_build_summaries._FakeS3), auf das reduziert,
# was dieses Modul braucht: Sidecars lesen und ein Artefakt schreiben.

class _FakeBlob:
    def __init__(self, s3, key):
        self.name = key
        self._data = s3.objects[key]

    def download_as_bytes(self):
        return self._data


class _FakeS3:
    def __init__(self, objects=None):
        self.objects = {k: (v if isinstance(v, bytes) else v.encode())
                        for k, v in (objects or {}).items()}
        self.gelesen = []

    def get_blob(self, key):
        self.gelesen.append(key)
        return _FakeBlob(self, key) if key in self.objects else None

    def blob(self, key):
        outer = self

        class _W:
            def __init__(self):
                self.cache_control = None

            def upload_from_string(self, data, content_type=None,
                                   if_generation_match=None):
                outer.objects[key] = data if isinstance(data, bytes) else data.encode()

        return _W()


PDF = ("https://storage.googleapis.com/example-ratsmonitor-data/"
       "oparla/sitzungen/2210/protokoll_5530.pdf")
SIDECAR = "oparla/text/sitzung__2210__protokoll_5530.txt"

SITZUNG = {
    "id": "oparla:2210", "slug": "oparla",
    "gremium": "Ausschuss für Mobilität und Klimaschutz",
    "sitzungsdatum": "2026-05-12",
    "dokumente": [{"doktyp": "protokoll", "label": "Protokoll öffentlich",
                   "url": PDF}],
}
VORLAGEN = [
    {"id": "oparla:3302", "slug": "oparla",
     "vorlagennummer": "BV-26-0431"},
    {"id": "oparla:3301", "slug": "oparla",
     "vorlagennummer": "BV-26-0418"},
    {"id": "oparla:3309", "slug": "oparla",
     "vorlagennummer": "BV-26-0999"},          # kommt im Protokoll nicht vor
]


def test_index_findet_die_vorlagen_eines_protokolls():
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL})
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index={}, log=lambda *a: None)

    fundstellen = index["fundstellen"]
    assert set(fundstellen) == {"oparla:3302", "oparla:3301"}
    f = fundstellen["oparla:3302"][0]
    assert f["sitzung_id"] == "oparla:2210"
    assert f["sitzungsdatum"] == "2026-05-12"
    assert f["auszug"].startswith("Zu 4.2 Fahrradstraße")
    assert f["ergebnis"] is True
    assert index["gescannt"][PDF]


def test_index_liest_ein_bereits_gescanntes_protokoll_nicht_erneut():
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL})
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index={}, log=lambda *a: None)
    s3.gelesen.clear()

    pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                          index=index, log=lambda *a: None)
    assert s3.gelesen == []


def test_leeres_sidecar_bleibt_ungescannt_und_wird_nach_dem_ocr_nachgeholt():
    # Bild-Scan: Sidecar existiert, ist aber leer -> darf nicht als erledigt gelten.
    s3 = _FakeS3({SIDECAR: ""})
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index={}, log=lambda *a: None)
    assert index["gescannt"] == {}
    assert index["fundstellen"] == {}

    s3.objects[SIDECAR] = OPARL_PROTOKOLL.encode()
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index=index, log=lambda *a: None)
    assert "oparla:3302" in index["fundstellen"]


def test_max_neu_deckelt_die_protokolle_je_lauf():
    zweite_sitzung = dict(SITZUNG, id="oparla:2211", sitzungsdatum="2026-06-16",
                          dokumente=[{"doktyp": "protokoll", "label": "Protokoll",
                                      "url": PDF.replace("2210", "2211")}])
    s3 = _FakeS3({
        SIDECAR: OPARL_PROTOKOLL,
        SIDECAR.replace("2210", "2211"): OPARL_PROTOKOLL,
    })
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG, zweite_sitzung],
                                  vorlagen=VORLAGEN, index={}, max_neu=1,
                                  log=lambda *a: None)
    assert len(index["gescannt"]) == 1
    # Der Rest laeuft im nächsten Lauf nach.
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG, zweite_sitzung],
                                  vorlagen=VORLAGEN, index=index, max_neu=1,
                                  log=lambda *a: None)
    assert len(index["gescannt"]) == 2
    assert len(pa.fundstellen_fuer(index, "oparla:3302")) == 2


def test_fundstellen_stehen_chronologisch():
    frueh = dict(SITZUNG, id="oparla:2209", sitzungsdatum="2026-04-14",
                 gremium="Ausschuss für Mobilität und Klimaschutz",
                 dokumente=[{"doktyp": "protokoll", "label": "Protokoll",
                             "url": PDF.replace("2210", "2209")}])
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL,
                  SIDECAR.replace("2210", "2209"): OPARL_PROTOKOLL})
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG, frueh], vorlagen=VORLAGEN,
                                  index={}, log=lambda *a: None)
    daten = [f["sitzungsdatum"] for f in pa.fundstellen_fuer(index, "oparla:3302")]
    assert daten == ["2026-04-14", "2026-05-12"]


def test_vorlagennummer_muss_im_kopf_des_abschnitts_stehen():
    # Die Nummer gehört zur TOP-Überschrift. Steht sie erst tief im Fließtext,
    # ist der Abschnitt nur eine Erwähnung — oder die Segmentierung ist an
    # einem "TOP 4" MITTEN im Satz falsch abgebogen (SOMACOS-Protokolle
    # nummerieren "1." "2." "3." und schreiben "TOP" nur im Fließtext).
    text = ("P r o t o k o l l: TOP 3 Ganz anderer Tagesordnungspunkt "
            + "Der Ausschuss diskutiert ausführlich. " * 30
            + "Nebenbei fällt die Vorlage: VO/2026/500. "
            + "Beschluss: Etwas ganz anderes wird beschlossen. "
            "TOP 4 Weiteres")
    assert pa.auszug_aus_protokoll(text, "VO/2026/500") is None


def test_rebuild_wertet_alle_protokolle_erneut_aus():
    # Nötig, sobald sich die Auszug-Regeln ändern (z. B. KOPF_FENSTER): sonst
    # bleiben die alten Auszüge für immer im Index stehen.
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL})
    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index={}, log=lambda *a: None)
    index["fundstellen"]["oparla:3302"] = [{"auszug": "veraltet",
                                                   "pdf_url": PDF,
                                                   "ergebnis": True}]
    s3.gelesen.clear()

    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index=index, rebuild=True, log=lambda *a: None)
    assert s3.gelesen == [SIDECAR]
    assert pa.fundstellen_fuer(index, "oparla:3302")[0]["auszug"].startswith(
        "Zu 4.2 Fahrradstraße")


def test_langer_abschnitt_behaelt_den_schluss_nicht_nur_den_anfang():
    """Der Beschluss steht am ENDE des Abschnitts, die Debatte davor.

    Gemessen am 2026-08-21: von 661 Zusammenfassungen mit Auszug blieben 19 im
    Planungsmodus, weil der Deckel bei langen Haushalts- und Satzungsdebatten
    genau die Hälfte wegschnitt, die das Ergebnis trägt. Der Anfang wird
    trotzdem gebraucht — dort stehen TOP-Überschrift und Vorlagennummer, über
    die der Auszug überhaupt zugeordnet ist. Also beides behalten.
    """
    debatte = "Herr A erläutert das Vorhaben ausführlich. " * 400
    text = ("TOP 5 Baumschutzsatzung Vorlage: VO/2026/118 Beratungsverlauf: "
            + debatte
            + "Abstimmungsergebnis: einstimmig beschlossen")
    auszug = pa.auszug_aus_protokoll(text, "VO/2026/118", maxlen=2000)

    assert len(auszug) <= 2000, "Deckel muss halten"
    assert "VO/2026/118" in auszug, "Kopf mit der Vorlagennummer fehlt"
    assert "Abstimmungsergebnis: einstimmig beschlossen" in auszug, \
        "Schluss mit dem Beschluss fehlt"


def test_kurzer_abschnitt_bleibt_unveraendert():
    text = "TOP 5 Kurz Vorlage: VO/2026/118 Beschluss: einstimmig"
    auszug = pa.auszug_aus_protokoll(text, "VO/2026/118", maxlen=2000)
    assert auszug == text
    assert "..." not in auszug, "ohne Kürzung keine Auslassungsmarke"


def test_reiner_beschlussvorschlag_ist_keine_behandlung():
    """Der abgedruckte Vorschlag belegt kein Ergebnis.

    Gemessen am 2026-08-21 an allen 1.187 Sitzungen: die alte Marke akzeptierte
    schon das Teilwort in "Beschlussvorschlag" — und "Beratungsverlauf", eine
    Zwischenüberschrift, die in JEDEM OParl-Abschnitt steht. Ein Auszug, der nur
    aus Überschrift und "Beratungsverlauf: s." bestand, galt damit als
    protokolliert; das Modell konnte nur den Vorschlag referieren und blieb im
    Planungsmodus.
    """
    nur_vorschlag = ("TOP 9 Ernennung des stellvertretenden Ortsbrandmeisters "
                     "WP 21-26/0904 Beschlussvorschlag: Der Rat der Stadt "
                     "Bramsche beschließt, Herrn Markus Probst zu ernennen.")
    assert not pa.hat_ergebnis(nur_vorschlag)

    nur_ueberschrift = "Zu 7.12 Stellenplan 2027 BV-25-0981 Beratungsverlauf: s."
    assert not pa.hat_ergebnis(nur_ueberschrift)


def test_echte_behandlungen_bleiben_erkannt():
    """Die Gegenprobe: jede Form, in der die RIS ein Ergebnis drucken."""
    for auszug in (
        "TOP 5 X Vorlage: VO/2026/1 Abstimmungsergebnis: einstimmig",
        "TOP 5 X Beschluss: Der Rat folgt der Vorlage.",
        "TOP 5 X Die Vorlage wurde einstimmig beschlossen.",
        "TOP 5 X Der Antrag wurde mehrheitlich abgelehnt.",
        "TOP 5 X Ja-Stimmen : 6 Nein-Stimmen: 9",
        "TOP 5 X Der Ausschuss empfiehlt dem Rat die Zustimmung. Empfehlung: ja",
        "TOP 5 X Die Entscheidung wurde vertagt.",
        "TOP 5 X Der Bericht wurde zur Kenntnis genommen.",
    ):
        assert pa.hat_ergebnis(auszug), auszug


# --- Protokollauszüge: das Dokument IST der Abschnitt -----------------------
# Auszüge als Beschlusstext-Export ("Beschlußtext <Nummer>") und aus OParl
# ("Sammeldokument öffentlich" = TOP-Auszug). Alle drei frei formuliert.
AUSZUG_BESCHLUSSTEXT = (
    "5. \n\nSanierung der Friedhofskapelle; hier: Auftrag für die Dacharbeiten \n\n"
    "Der Rat vergibt die Dacharbeiten an den wirtschaftlichsten Bieter. \n\n"
    "mehrheitlich, 12 Ja, 2 Nein \n\n"
    "Die Kämmerin stellt das Ergebnis der Ausschreibung vor."
)
OPARL_AUSZUG = (
    "Stadt Musterstadt Auszug aus der Niederschrift über die Sitzung des Rates "
    "am 24.02.2026 TOP 4.3. Umbau des ehemaligen Hallenbads zum Bürgerhaus "
    "BV-26-0377 Beratungsverlauf: Die Verwaltung stellt den Kostenrahmen vor. "
    "Beschluss: Dem Umbau wird zugestimmt. Abstimmungsergebnis: Einstimmig angenommen"
)
RIM_AUSZUG = (
    "Wahlperiode 2021-2026 Auszug aus dem Protokoll der 11. Sitzung des "
    "Ausschusses für Feuerwehr und Ordnung vom 03.03.2026 TOP 7 Annahme von "
    "Zuwendungen für die Jugendfeuerwehr Der Ausschuss fasst mit 9 Ja-Stimmen bei "
    "2 Enthaltungen folgenden Beschluss: Die Zuwendungen werden angenommen."
)

AUSZUG_PDF = ("https://storage.googleapis.com/example-ratsmonitor-data/"
              "probehain/sitzungen/2026-04-15_rat/protokollauszug_bt17.pdf")
AUSZUG_SIDECAR = ("probehain/text/"
                  "sitzung__2026-04-15_rat__protokollauszug_bt17.txt")


def _auszug_sitzung(label, url=AUSZUG_PDF):
    return {"id": "probehain:2026-04-15_rat", "slug": "probehain",
            "gremium": "Rat", "sitzungsdatum": "2026-04-15",
            "dokumente": [{"doktyp": "protokollauszug", "label": label, "url": url}]}


def test_auszug_wird_ohne_segmentierung_zur_fundstelle():
    # Der Auszug deckt genau EINEN Punkt ab — er IST der Abschnitt. Die
    # TOP-Marken-Segmentierung des Vollprotokolls greift hier nicht: der Export
    # nummeriert bloss "5.", eine Marke "TOP 5" steht nirgends. Zugeordnet wird
    # ueber die Vorlagennummer im LABEL, die das Portal dort mitliefert.
    s3 = _FakeS3({AUSZUG_SIDECAR: AUSZUG_BESCHLUSSTEXT})
    sitzung = _auszug_sitzung(
        "Beschlußtext BV-17/2026 (öffentlich) Rat 15.04.2026 "
        "(exportiert: 29.04.2026)")
    vorlagen = [{"id": "probehain:BV172026", "slug": "probehain",
                 "vorlagennummer": "BV-17/2026", "betreff": "Sanierung der Friedhofskapelle"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    f = index["fundstellen"]["probehain:BV172026"][0]
    assert f["auszug"].startswith("5.")
    assert "mehrheitlich" in f["auszug"]
    assert f["ergebnis"] is True
    assert index["gescannt"][AUSZUG_PDF]


def test_oparl_auszug_wird_ueber_die_nummer_im_kopf_zugeordnet():
    # Musterstadts Auszug nennt die Vorlagennummer in der TOP-Ueberschrift; im
    # Label ("TOP 4.3 · <Betreff>") steht sie nicht.
    sc = "oparla/text/sitzung__2190__protokollauszug_5481.txt"
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "oparla/sitzungen/2190/protokollauszug_5481.pdf")
    s3 = _FakeS3({sc: OPARL_AUSZUG})
    sitzung = {"id": "oparla:2190", "slug": "oparla",
               "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-02-24",
               "dokumente": [{"doktyp": "protokollauszug", "url": url,
                              "label": "TOP 4.3 · Umbau des ehemaligen Hallenbads"}]}
    vorlagen = [{"id": "oparla:3277", "slug": "oparla",
                 "vorlagennummer": "BV-26-0377", "betreff": "Bürgerhaus"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    f = index["fundstellen"]["oparla:3277"][0]
    assert f["quelle"] == "protokollauszug"
    assert f["ergebnis"] is True
    assert "Abstimmungsergebnis" in f["auszug"]


def test_rim_auszug_wird_ueber_den_betreff_im_label_zugeordnet():
    # RIM (Testportal oparlb) nennt im Auszug KEINE Vorlagennummer — weder im Text
    # noch im Dateinamen. Bleibt nur der Betreff, den adapter_oparl ins Label
    # schreibt.
    sc = "oparlb/text/sitzung__42__protokollauszug_ax17.txt"
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "oparlb/sitzungen/42/protokollauszug_ax17.pdf")
    s3 = _FakeS3({sc: RIM_AUSZUG})
    sitzung = {"id": "oparlb:42", "slug": "oparlb",
               "gremium": "Ausschuss für Feuerwehr und Ordnung",
               "sitzungsdatum": "2026-03-03",
               "dokumente": [{"doktyp": "protokollauszug", "url": url,
                              "label": "TOP 7 · Annahme von Zuwendungen für die Jugendfeuerwehr"}]}
    vorlagen = [{"id": "oparlb:900", "slug": "oparlb", "vorlagennummer": "BV/2026/12",
                 "betreff": "Annahme von Zuwendungen für die Jugendfeuerwehr"},
                {"id": "oparlb:901", "slug": "oparlb",
                 "vorlagennummer": "BV/2026/13", "betreff": "Neubau der Turnhalle"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    assert set(index["fundstellen"]) == {"oparlb:900"}


def test_rubin_auszug_wird_ueber_die_vorlage_am_top_zugeordnet():
    # more! rubin (Dornum): Vorlagen ohne Nummer, das Label nennt nur den TOP
    # („Beschluss von TOP 6 Sitzung des Gemeinderates Dornum"), der Text nur
    # die TOP-Überschrift. Die Zuordnung trägt der Adapter am Dokument mit
    # (`submission_id` des Punktes).
    sc = "dornum/text/sitzung__2026-12-71__protokollauszug_17080610022515.txt"
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "dornum/sitzungen/2026-12-71/protokollauszug_17080610022515.pdf")
    s3 = _FakeS3({sc: "TOP 6 Feuerwehrbedarfsplan Beschluss: einstimmig beschlossen."})
    sitzung = {"id": "dornum:2026-12-71", "slug": "dornum",
               "gremium": "Gemeinderat Dornum", "sitzungsdatum": "2026-06-11",
               "dokumente": [{"doktyp": "protokollauszug", "url": url,
                              "label": "Beschluss von TOP 6 Sitzung des Gemeinderates Dornum",
                              "vorlage_source_id": "81706100225"}]}
    vorlagen = [{"id": "dornum:81706100225", "slug": "dornum", "vorlagennummer": None,
                 "betreff": "Feuerwehrbedarfsplan der Gemeinde Dornum"},
                {"id": "dornum:81706100226", "slug": "dornum", "vorlagennummer": None,
                 "betreff": "Haushalt 2026"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    assert set(index["fundstellen"]) == {"dornum:81706100225"}
    assert index["fundstellen"]["dornum:81706100225"][0]["ergebnis"] is True


def test_vorlage_am_top_ohne_bekannte_vorlage_ordnet_nicht_zu():
    # Eine Vorlage, die nicht im Suchbestand ist (andere Art, außerhalb des
    # Fensters), bekommt keine Fundstelle: der Index kennt nur gesuchte Ids.
    sc = "dornum/text/sitzung__2026-12-71__protokollauszug_1.txt"
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "dornum/sitzungen/2026-12-71/protokollauszug_1.pdf")
    s3 = _FakeS3({sc: "TOP 7 Bericht Beschluss: zur Kenntnis genommen."})
    sitzung = {"id": "dornum:2026-12-71", "slug": "dornum",
               "gremium": "Gemeinderat Dornum", "sitzungsdatum": "2026-06-11",
               "dokumente": [{"doktyp": "protokollauszug", "url": url,
                              "label": "Beschluss von TOP 7", "vorlage_source_id": "999"}]}
    vorlagen = [{"id": "dornum:81706100225", "slug": "dornum", "vorlagennummer": None,
                 "betreff": "Feuerwehrbedarfsplan der Gemeinde Dornum"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    assert index["fundstellen"] == {}


def test_vorlage_am_top_beendet_die_suche_auch_ohne_treffer():
    # Nennt die Quelle die Vorlage des Punktes, und die ist nicht gesucht
    # (andere Art), darf keine Textregel eine ANDERE Vorlage einsetzen: der
    # Betreff im Label passte sonst auf die gesuchte Nachbarvorlage.
    sc = "dornum/text/sitzung__2026-12-71__protokollauszug_2.txt"
    url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
           "dornum/sitzungen/2026-12-71/protokollauszug_2.pdf")
    s3 = _FakeS3({sc: "TOP 8 Bericht zum Feuerwehrbedarfsplan (s. BV/2026/12). Zur Kenntnis genommen."})
    sitzung = {"id": "dornum:2026-12-71", "slug": "dornum",
               "gremium": "Gemeinderat Dornum", "sitzungsdatum": "2026-06-11",
               "dokumente": [{"doktyp": "protokollauszug", "url": url,
                              "label": "Beschluss von TOP 8 Feuerwehrbedarfsplan der Gemeinde Dornum",
                              "vorlage_source_id": "81706100299"}]}
    vorlagen = [{"id": "dornum:81706100225", "slug": "dornum", "vorlagennummer": "BV/2026/12",
                 "betreff": "Feuerwehrbedarfsplan der Gemeinde Dornum"}]
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    assert index["fundstellen"] == {}


def test_kurzer_betreff_ordnet_nicht_zu():
    # "Bericht" steht in jeder zweiten Sitzung — ein solcher Betreff darf nicht
    # als Zuordnungsschluessel dienen.
    assert pa.vorlage_fuer_auszug("TOP 3 · Bericht", "irgendein Text",
                                  [("BV/1", "Bericht", "x:1")]) is None


def test_mehrdeutige_zuordnung_bleibt_ohne_treffer():
    # Zwei Vorlagen mit demselben Betreff im Label -> lieber keine Fundstelle
    # als eine falsche (dieselbe Regel wie in beratungstermine).
    kandidaten = [("BV/1", "Neubau der Turnhalle", "x:1"),
                  ("BV/2", "Neubau der Turnhalle", "x:2")]
    assert pa.vorlage_fuer_auszug("TOP 4 · Neubau der Turnhalle", "", kandidaten) is None


def test_vollprotokoll_verdraengt_den_auszug_derselben_sitzung():
    # Der Auszug erscheint Wochen vor der Niederschrift; sobald beide vorliegen,
    # darf derselbe Beschluss NICHT zweimal im Modell-Input stehen. Das
    # Vollprotokoll gewinnt (ganzer Beratungsverlauf, genehmigter Endstand).
    auszug_url = AUSZUG_PDF
    proto_url = ("https://storage.googleapis.com/example-ratsmonitor-data/"
                 "probehain/sitzungen/2026-04-15_rat/protokoll_ns.pdf")
    proto_sc = ("probehain/text/"
                "sitzung__2026-04-15_rat__protokoll_ns.txt")
    vollprotokoll = (
        "Niederschrift Rat 15.04.2026 P r o t o k o l l: "
        "TOP 5 Sanierung der Friedhofskapelle Vorlage: BV-17/2026 "
        "Aussprache zu den Angeboten. Beschluss: Der Auftrag wird erteilt. "
        "Abstimmungsergebnis: mehrheitlich")
    vorlagen = [{"id": "probehain:BV172026", "slug": "probehain",
                 "vorlagennummer": "BV-17/2026", "betreff": "Sanierung der Friedhofskapelle"}]
    label = "Beschlußtext BV-17/2026 (öffentlich) Rat 15.04.2026"

    # Erst der Auszug allein.
    s3 = _FakeS3({AUSZUG_SIDECAR: AUSZUG_BESCHLUSSTEXT})
    index = pa.aktualisiere_index(s3, sitzungen=[_auszug_sitzung(label)],
                                  vorlagen=vorlagen, index={}, log=lambda *a: None)
    assert index["fundstellen"]["probehain:BV172026"][0]["quelle"] == "protokollauszug"

    # Wochen spaeter kommt die Niederschrift dazu.
    s3.objects[proto_sc] = vollprotokoll.encode()
    sitzung = _auszug_sitzung(label)
    sitzung["dokumente"].append({"doktyp": "protokoll", "label": "Niederschrift",
                                 "url": proto_url})
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index=index, log=lambda *a: None)
    fs = index["fundstellen"]["probehain:BV172026"]
    assert len(fs) == 1
    assert fs[0]["quelle"] == "protokoll"
    assert fs[0]["pdf_url"] == proto_url


def test_bei_geschachtelten_nummern_gewinnt_die_laengste():
    # Manche Portale führen die Ergänzung als eigene Vorlage mit eigener Nummer:
    # "BV-31/2025" und "BV-31/2025 Erg. 1" stehen beide im Bestand. Im Label
    # "Beschlußtext BV-31/2025 Erg. 1 (öffentlich) …" matchen deshalb BEIDE —
    # der Lookahead von _nummer_muster greift hier nicht, weil auf die kürzere
    # Nummer ein Leerzeichen folgt. Als Mehrdeutigkeit behandelt kostete das
    # 151 von 2.804 Auszügen ihre Zuordnung, obwohl die Antwort eindeutig ist:
    # die längere Nummer ist die spezifischere.
    kandidaten = [("BV-31/2025", "Neubau", "b:kurz"),
                  ("BV-31/2025 Erg. 1", "Neubau, Ergänzung", "b:lang")]
    label = "Beschlußtext BV-31/2025 Erg. 1 (öffentlich) Rat 10.09.2025"
    assert pa.vorlage_fuer_auszug(label, "", kandidaten) == "b:lang"
    # Umgekehrt: nennt das Label nur die kurze Nummer, gewinnt die kurze.
    assert pa.vorlage_fuer_auszug(
        "Beschlußtext BV-31/2025 (öffentlich) Rat", "", kandidaten) == "b:kurz"


def test_zwei_unabhaengige_nummern_bleiben_mehrdeutig():
    # Nur eine ECHTE Schachtelung (die kürzere ist Präfix der längeren) wird
    # aufgelöst. Nennt ein Auszug zwei verschiedene Vorlagen, ist die Lage
    # wirklich mehrdeutig und es bleibt bei keinem Treffer.
    kandidaten = [("BV-31/2025", "A", "b:1"), ("BV-32/2025", "B", "b:2")]
    label = "Beschlußtext BV-31/2025 und BV-32/2025 (öffentlich) Rat"
    assert pa.vorlage_fuer_auszug(label, "", kandidaten) is None


def test_die_ergaenzung_mit_bindestrich_bleibt_getrennt():
    # Die bestehende Regel bleibt unangetastet: bei "VO/2026/118-1" verhindert
    # der Lookahead schon den Treffer von "VO/2026/118", es gibt also gar keine
    # Mehrdeutigkeit aufzulösen.
    kandidaten = [("VO/2026/118", "A", "o:1"), ("VO/2026/118-1", "B", "o:2")]
    assert pa.vorlage_fuer_auszug("TOP 5.1 · Antrag VO/2026/118-1", "", kandidaten) == "o:2"
    assert pa.vorlage_fuer_auszug("TOP 5 · Vorlage VO/2026/118", "", kandidaten) == "o:1"


def test_eine_nummer_darf_nicht_als_suffix_einer_anderen_treffen():
    # Manche Portale nummerieren ihre Vorlagen OHNE Präfix ("47/2026"). Ohne
    # linken Wortanker trifft "7/2026" mitten in "47/2026" — gemessen an den
    # Auszug-Labels 19-mal. Bisher rettete das nur die Mehrdeutigkeitsregel:
    # stünde die längere Nummer nicht im Bestand, hätte die kürzere still die
    # falsche Vorlage zugeordnet. Der Anker ist symmetrisch zum Lookahead, der
    # "VO/2026/118" schon immer von "VO/2026/118-1" fernhält.
    label = "Beschlusstext 47/2026 (öffentlich) Rat 21.05.2026"
    assert pa._nummer_muster("7/2026").search(label) is None
    assert pa._nummer_muster("47/2026").search(label) is not None
    kandidaten = [("47/2026", "A", "h:47"), ("7/2026", "B", "h:7")]
    assert pa.vorlage_fuer_auszug(label, "", kandidaten) == "h:47"


def test_der_anker_laesst_die_ueblichen_schreibweisen_durch():
    # Gegenprobe an den real vorkommenden Umgebungen der Nummer.
    for umgebung in ("TOP 5 Förderung Vorlage: VO/2026/118 Beschluss:",
                     "Beschlußtext BV-17/2026 (öffentlich) Rat",
                     "…Umbau zum Bürgerhaus BV-26-0377 Beratungsverlauf:",
                     "(VO/2026/118)"):
        nummer = next(n for n in ("VO/2026/118", "BV-17/2026", "BV-26-0377")
                      if n in umgebung)
        assert pa._nummer_muster(nummer).search(umgebung) is not None, umgebung

# ---- Querverweis im Fließtext schneidet nicht (Dialekt- und Verweis-Regel) ----
#
# OParl-Protokoll eines Fachausschusses, frei formuliert nach dem Muster eines
# gemeldeten Falls: die Beschlussvorlage stand im Ratsmonitor auf "abgelehnt",
# obwohl das Protokoll für sie "Mehrheitlich angenommen" ausweist — das
# "abgelehnt" gehörte dem Änderungsantrag im Unterpunkt.
OPARL_MIT_QUERVERWEIS = (
    "Niederschrift über die 9. Sitzung des Ausschusses für Schule und Sport, "
    "öffentlicher Teil TOP 6.2 Betreff Sportstättenkonzept 2030 "
    "Zu 6.2 Sportstättenkonzept 2030 für die Stadt Musterstadt BV-26-0502 "
    "Beratungsverlauf: Die Verwaltung stellt die Prioritätenliste vor und "
    "beantwortet Fragen zur Finanzierung. "
    "Beschluss: Der Rat der Stadt Musterstadt beschließt das Sportstättenkonzept "
    "2030 als Rahmenplanung. "
    "Abstimmungsergebnis: Mehrheitlich angenommen bei 3 Gegenstimmen Seite 7 von 19 "
    "Zu 6.2.1 Sportstättenkonzept 2030 für die Stadt Musterstadt - Änderungsantrag "
    "der Fraktion Die Linke BV-26-0502-01 "
    "Beratungsverlauf: Keine Aussprache; Siehe TOP 6.2 "
    "Beschluss: Der Rat der Stadt Musterstadt beschließt das Konzept (Anlage zur "
    "Vorlage BV-26-0502) mit der Maßgabe, die Kunstrasenplätze vorzuziehen. "
    "Abstimmungsergebnis: Mehrheitlich abgelehnt bei 3 Ja-Stimmen "
    "Zu 6.3 Benennung der Sporthalle am Schulzentrum BV-26-0517 Beratungsverlauf: "
    "Keine Aussprache Abstimmungsergebnis: Einstimmig angenommen"
)

def test_verweis_im_fliesstext_schneidet_den_abschnitt_nicht_auf():
    # "Siehe TOP 6.2" mitten im Satz ist ein Querverweis. Schnitte er, verlöre
    # der Änderungsantrag sein eigenes Abstimmungsergebnis.
    teile = pa.abschnitte(OPARL_MIT_QUERVERWEIS)
    assert not any(a.startswith("TOP 6.2 Beschluss") for a in teile)
    assert sum(a.startswith("Zu 6.2.1") for a in teile) == 1


def test_aenderungsantrag_behaelt_sein_eigenes_ergebnis():
    auszug = pa.auszug_aus_protokoll(OPARL_MIT_QUERVERWEIS, "BV-26-0502-01")
    assert auszug.startswith("Zu 6.2.1 Sportstättenkonzept")
    assert "Mehrheitlich abgelehnt" in auszug
    assert pa.hat_ergebnis(auszug)


def test_ursprungsvorlage_erbt_nicht_das_ergebnis_ihres_aenderungsantrags():
    # Der Abschnitt des Änderungsantrags NENNT die Ursprungsvorlage ("Anlage zur
    # Vorlage BV-26-0502") und ist der spätere — stünde die Nummer damit im
    # Kopf, gewänne er, und die Beschlussvorlage stünde auf "abgelehnt".
    auszug = pa.auszug_aus_protokoll(OPARL_MIT_QUERVERWEIS, "BV-26-0502")
    assert auszug.startswith("Zu 6.2 Sportstättenkonzept")
    assert "Mehrheitlich angenommen" in auszug
    assert "Mehrheitlich abgelehnt" not in auszug


def test_nur_der_vorherrschende_dialekt_stellt_die_gliederung():
    # 3x "Zu n" gegen 1x "TOP 6.2" (Tagesordnungszeile) -> nur "Zu" schneidet.
    starts = pa._marken(OPARL_MIT_QUERVERWEIS)
    assert [OPARL_MIT_QUERVERWEIS[s:s + 8].split()[1] for s in starts] == \
        ["6.2", "6.2.1", "6.3"]


def test_bei_gleichstand_der_dialekte_schneiden_beide():
    # Nichts entschieden -> nichts wegwerfen (eine Marke je Dialekt).
    text = ("TOP 1 Erster Punkt Vorlage: A/1 Beschluss: angenommen. "
            "Zu 2 Zweiter Punkt A/2 Beschluss: angenommen.")
    assert len(pa.abschnitte(text)) == 2


def test_kopf_endet_an_der_rumpf_marke():
    # "Beschluss:" beendet die Ueberschrift — was dahinter steht, ist Zitat.
    a = "Zu 6.2.1 Betreff hier BV-26-0502-01 Beschluss: … Vorlage BV-26-0502 …"
    assert pa.kopf_ende(a) == a.index("Beschluss:")
    # Ohne Rumpf-Marke bleibt es beim festen Fenster.
    assert pa.kopf_ende("Zu 5 Betreff ohne Marke VO/2026/1") == pa.KOPF_FENSTER


def test_rumpf_marke_kann_das_fenster_nur_kuerzen_nie_verlaengern():
    a = "Zu 5 " + ("Wort " * 300) + "Beschluss: VO/2026/1"
    assert pa.kopf_ende(a) == pa.KOPF_FENSTER


def test_geschachtelte_nummer_teilt_sich_den_abschnitt_weiterhin():
    # Manche Portale fuehren die Ergaenzung als eigene Vorlage; beide Nummern stehen in
    # DERSELBEN Ueberschrift und meinen wirklich denselben Abschnitt.
    text = ("P r o t o k o l l: TOP 4 Vorheriger Punkt BV-30/2025 Nur Bericht. "
            "TOP 5 Antrag auf Befreiung BV-31/2025 Erg. 1 "
            "Beschluss: Dem Antrag wird nicht zugestimmt. "
            "Abstimmungsergebnis: Einstimmig")
    for nr in ("BV-31/2025", "BV-31/2025 Erg. 1"):
        auszug = pa.auszug_aus_protokoll(text, nr)
        assert auszug is not None and auszug.startswith("TOP 5 Antrag")


def test_sammel_top_bleibt_allen_genannten_vorlagen_erhalten():
    # Eine Sammel-Ueberschrift fuehrt mehrere Vorlagen NEBENEINANDER auf; die
    # gehoeren wirklich alle dazu. Eine Regel "die erste Nummer gewinnt" kostete
    # am Korpus 58 Auszuege, 44 davon mit dem eigenen Betreff im Text.
    text = ("P r o t o k o l l: TOP 3.4 Zuschussanträge der Vereine "
            "VO/2026/1 VO/2026/2 VO/2026/3 "
            "Beschluss: Die Zuschüsse werden bewilligt. "
            "Abstimmungsergebnis: Einstimmig")
    for nr in ("VO/2026/1", "VO/2026/2", "VO/2026/3"):
        auszug = pa.auszug_aus_protokoll(text, nr)
        assert auszug is not None and auszug.startswith("TOP 3.4 Zuschussanträge")


# ---- Der kleingeschriebene zu-Dialekt und seine Schranken ------------------
#
# OParl-Ratsprotokoll mit Kleinschreibung, frei formuliert. Diese Protokolle
# gliedern mit KLEINEM „zu" und kennen kein großes; ohne die Marke hatten sie gar
# keine Abschnitte.
OPARL_KLEINSCHRIFT = (
    "Seite: 3/17 P r o t o k o l l: Öffentlicher Teil: "
    "zu 1 Genehmigung der Niederschrift der letzten Sitzung BV-24-0310 "
    "Die Niederschrift wird ohne Änderungen genehmigt. "
    "Abstimmungsergebnis: Einstimmig angenommen. "
    "zu 2 Darlehen an die Stadtwerke Musterstadt für das Wärmenetz BV-24-0327 "
    "Beschluss: Die Stadt gewährt den Stadtwerken ein Gesellschafterdarlehen von "
    "bis zu 2.400.000 Euro für den ersten Bauabschnitt des Wärmenetzes. "
    "Abstimmungsergebnis: Mehrheitlich angenommen bei 4 Gegenstimmen. "
    "zu 3 Änderung der Gebührensatzung der Musikschule BV-24-0333 Nur Bericht."
)


def test_kleingeschriebener_zu_dialekt_gliedert_mit():
    # Drei Überschriften, kein großes "Zu" im Dokument.
    assert len(pa.abschnitte(OPARL_KLEINSCHRIFT)) == 3


def test_bis_zu_geldbetrag_zerschneidet_den_beschluss_nicht():
    """Der Befund, der die naive Kleinschreib-Marke unbrauchbar machte: „von bis
    zu 2.400.000 Euro" sieht aus wie „zu <Zahl> <Großbuchstabe>". Schnitte die
    Marke dort, verlöre der Darlehens-Beschluss seine Abstimmungszeile."""
    auszug = pa.auszug_aus_protokoll(OPARL_KLEINSCHRIFT, "BV-24-0327")
    assert auszug.startswith("zu 2 Darlehen")
    assert "Abstimmungsergebnis: Mehrheitlich angenommen" in auszug
    assert "2.400.000 Euro" in auszug


def test_geldbetraege_gewinnen_nie_gegen_den_echten_dialekt():
    # Protokoll mit grossem Zu-Dialekt UND Geldbetraegen im Beschlusstext (der
    # gemessene Fall: ein Finanzausschuss mit neun "bis zu N Euro" in einem
    # einzigen Beschluss).
    text = ("Zu 1 Erster Punkt VO/2026/1 Beschluss: Folgende Zuschüsse werden "
            "bewilligt: Musikschule e. V. bis zu 12.500 Euro, Tafel e. V. bis zu "
            "8.000 Euro, Bürgerbusverein bis zu 140.000 Euro. "
            "Abstimmungsergebnis: Einstimmig angenommen "
            "Zu 2 Zweiter Punkt VO/2026/2 Nur Bericht.")
    assert len(pa.abschnitte(text)) == 2
    auszug = pa.auszug_aus_protokoll(text, "VO/2026/1")
    assert "Abstimmungsergebnis: Einstimmig angenommen" in auszug


def test_einheitswort_hinter_der_zahl_ist_keine_ueberschrift():
    # Kein echter Dialekt im Dokument -> die Geldbetraege duerfen nicht als
    # Gliederung einspringen.
    text = ("Der Rat beschliesst Zuschuesse von bis zu 24 Stunden Betreuung "
            "und Gebuehren bis zu 50.000 Euro sowie Container bis zu 999 Litern "
            "und Wertungen bis zu 3 Punkte.")
    assert pa.abschnitte(text) == []


def test_praeposition_vor_der_zahl_ist_keine_ueberschrift():
    assert pa._marken("Die Abstimmung endete mit 4 zu 3 Stimmen Mehrheit.") == []
    assert pa._marken("Die Sanierung dauert von 2024 bis zu 2030 Jahren.") == []


def test_rebuild_raeumt_eine_fundstelle_weg_die_es_nicht_mehr_gibt():
    """Der Kern des Rebuilds: wenn die reparierten Regeln in DIESEM Protokoll
    für DIESE Vorlage nichts mehr finden, muss der alte Auszug verschwinden.

    Gemessen am Prod-Index nach dem Rebuild vom 2026-09-16: 35 Vollprotokoll-
    Segmente überlebten, deren eigene Vorlagennummer gar nicht im Kopf steht
    („TOP 9 wird verwiesen. Beschlussvorschlag: …") — alle 35 mit
    `ergebnis: True`, also mit einem Urteil im Filter. `_eintragen` räumt nur
    auf, wenn es für dasselbe Paar wieder einen Treffer gibt; findet es keinen,
    blieb der Geister-Abschnitt liegen."""
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL})
    # Eine Vorlage, die in diesem Protokoll NICHT vorkommt, trägt einen
    # Alt-Auszug aus diesem Protokoll.
    index = pa.leerer_index()
    index["fundstellen"]["oparla:9999"] = [
        {"auszug": "TOP 9 wird verwiesen. Beschluss: fremder Punkt.",
         "pdf_url": PDF, "sitzung_id": "s1", "ergebnis": True,
         "quelle": "protokoll"}]

    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index=index, rebuild=True, log=lambda *a: None)
    assert pa.fundstellen_fuer(index, "oparla:9999") == []


def test_rebuild_laesst_fundstellen_anderer_protokolle_stehen():
    """Aufgeräumt wird NUR das Dokument, das gerade neu gelesen wird —
    „additiv" gilt weiter für alles, was der Lauf nicht anfasst."""
    s3 = _FakeS3({SIDECAR: OPARL_PROTOKOLL})
    fremd = {"auszug": "aus einem anderen Protokoll", "pdf_url": PDF + ".andere",
             "sitzung_id": "s2", "ergebnis": True, "quelle": "protokoll"}
    index = pa.leerer_index()
    index["fundstellen"]["oparla:9999"] = [dict(fremd)]

    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index=index, rebuild=True, log=lambda *a: None)
    assert pa.fundstellen_fuer(index, "oparla:9999") == [fremd]


def test_ein_leeres_sidecar_raeumt_nichts_weg():
    """Ein Bild-Scan vor dem OCR-Lauf liefert leeren Text. Würde er dabei
    aufräumen, verlöre die Vorlage ihren gültigen Auszug — und der Scan gilt
    nicht als gescannt, der Verlust wäre also dauerhaft."""
    s3 = _FakeS3({SIDECAR: "   "})
    gut = {"auszug": "Zu 4.2 gültiger Alt-Auszug", "pdf_url": PDF,
           "sitzung_id": "s1", "ergebnis": True, "quelle": "protokoll"}
    index = pa.leerer_index()
    index["fundstellen"]["oparla:3302"] = [dict(gut)]

    index = pa.aktualisiere_index(s3, sitzungen=[SITZUNG], vorlagen=VORLAGEN,
                                  index=index, rebuild=True, log=lambda *a: None)
    assert pa.fundstellen_fuer(index, "oparla:3302") == [gut]


# ---- „TOP n." mit Punkt (SessionNet) und der Tabellenkopf „TOP 1. Betreff" ----
# Manche SessionNet-Portale setzen hinter die Nummer einen Punkt, und der
# Betreff darf selbst mit einer Ordnungszahl beginnen („TOP 7. 2. Änderung …").
# Frei formuliert.
PUNKT_PROTOKOLL = (
    "TOP 1. Eröffnung und Begrüßung Die Vorsitzende begrüßt die Anwesenden um "
    "18:30 Uhr. TOP 2. Feststellung der Beschlussfähigkeit Es sind 21 von 23 "
    "Mitgliedern anwesend. TOP 3. Genehmigung der Tagesordnung Die Tagesordnung "
    "wird ohne Änderungen genehmigt. Abstimmung: einstimmig Ja 21 Nein 0 "
    "Enthaltung 0 TOP 7. 2. Änderung der Hundesteuersatzung Vorlage: SV 2026/031 "
    "Die Kämmerin stellt die neuen Steuersätze vor. Die Satzung wird in der "
    "vorgelegten Fassung beschlossen. Abstimmung: mehrheitlich beschlossen Ja 17 "
    "Nein 4 Enthaltung 0 TOP 8. Prüfbericht über die Jahresrechnung 2025 "
    "Vorlage: SV 2026/029 Der Bericht wird zur Kenntnis genommen. TOP 9. "
    "Anfragen TOP 9.1. Beleuchtung am Bahnübergang Kirchweg Ein Mitglied fragt "
    "nach dem Zeitplan."
)

# Wortgetreu gekürzt aus georgsmarienhuette/text/sitzung__13469__protokoll_241428.txt.
# Das „TOP 1." ist der Kopf der Tagesordnungs-TABELLE (Spalten „TOP" und
# „Betreff", die erste Zeilennummer klebt daran) — keine Überschrift. Die
# übrigen Nummern der Tabelle stehen gebündelt vor den Betreffs. Der
# Protokollteil nummeriert nackt („6. Abgrenzung …").
GMH_PROTOKOLL = (
    "Beginn: 18:15 Uhr Ende: 19:48 Uhr T a g e s o r d n u n g TOP 1. Betreff "
    "Eröffnung, Begrüßung, Feststellung der Ordnungsmäßigkeit der Ladung, der "
    "Anwesenheit, der Beschlussfähigkeit und der Tagesordnung 2. 3. 4. 5. 6. "
    "Bekanntgabe der in der nichtöffentlichen Sitzung am 09.10.2025 gefassten "
    "Beschlüsse Ausscheiden der Ratsfrau Sabrina Rosemann und Nachrücken einer "
    "Ersatzperson Vorlage: BV/253/2025 Neubesetzung von Gremien Vorlage: "
    "BV/264/2025 Ernennung des Betriebsleiters Eigenbetrieb Abwasser Vorlage: "
    "BV/236/2025 Abgrenzung der Wahlbereiche zur Kommunalwahl am 13.09.2026 "
    "Vorlage: BV/262/2025 "
    "1. Eröffnung, Begrüßung, Feststellung der Ordnungsmäßigkeit der Ladung, der "
    "Anwesenheit, der Beschlussfähigkeit und der Tagesordnung Der "
    "Ratsvorsitzende Hebbelmann eröffnet die öffentliche Sitzung des Rates. "
    "2. Bekanntgabe der in der nichtöffentlichen Sitzung am 09.10.2025 "
    "gefassten Beschlüsse Die Bekanntgabe wird verschoben. 3. Ausscheiden der "
    "Ratsfrau Sabrina Rosemann und Nachrücken einer Ersatzperson Vorlage: "
    "BV/253/2025 Bürgermeisterin Bahlo verpflichtet das nachrückende "
    "Ratsmitglied. 4. Neubesetzung von Gremien Vorlage: BV/264/2025 "
    "Ratsvorsitzender Hebbelmann eröffnet den Tagesordnungspunkt und verliest "
    "den Beschlussvorschlag. Die Beschlüsse werden einstimmig gefasst. "
    "5. Ernennung des Betriebsleiters Eigenbetrieb Abwasser Vorlage: BV/236/2025 "
    "Folgender Beschluss wird einstimmig bei 37 Ja-Stimmen gefasst: Herr Jörg "
    "Probst wird ab dem 01.12.2025 zum Betriebsleiter ernannt. 6. Abgrenzung "
    "der Wahlbereiche zur Kommunalwahl am 13.09.2026 9 Vorlage: BV/262/2025 "
    "Ratsvorsitzender Hebbelmann eröffnet den Tagesordnungspunkt. Die "
    "Einzelbeschlüsse werden einstimmig gefasst."
)


def test_top_marke_mit_punkt_hinter_der_nummer_gliedert():
    auszug = pa.auszug_aus_protokoll(PUNKT_PROTOKOLL, "SV 2026/029")
    assert auszug is not None
    assert auszug.startswith("TOP 8. Prüfbericht über die Jahresrechnung")
    assert "Kirchweg" not in auszug


def test_ordnungszahl_am_betreffanfang_bleibt_ueberschrift():
    auszug = pa.auszug_aus_protokoll(PUNKT_PROTOKOLL, "SV 2026/031")
    assert auszug.startswith("TOP 7. 2. Änderung")
    assert pa.hat_ergebnis(auszug)
    assert "Prüfbericht" not in auszug


def test_tabellenkopf_top_betreff_ist_keine_ueberschrift():
    # Schnitte hier „TOP 1.", würde der Rest des Protokolls ein einziger
    # Abschnitt, und jede Vorlage aus den ersten 600 Zeichen der Tagesordnung
    # bekäme ihn samt fremdem Ergebnis. Gemessen am Bestand: alle 27 neuen
    # Georgsmarienhütte-Fundstellen der ungeschützten Regel waren von dieser Art.
    assert not any(a.startswith("TOP 1.") for a in pa.abschnitte(GMH_PROTOKOLL))
    auszug = pa.auszug_aus_protokoll(GMH_PROTOKOLL, "BV/236/2025")
    assert auszug.startswith("5. Ernennung des Betriebsleiters")
    assert "Wahlbereiche" not in auszug


# Dieselbe Schreibweise als Verweis im Satz: hier gliedert sie nicht.
VERWEIS_PROTOKOLL = (
    "Die Verwaltung bittet, die Tagesordnung zu ändern: Die Wahl der "
    "Schiedsperson wird als TOP 6. behandelt, und der unter TOP 14. "
    "vorgesehene Antrag zur Schulwegsicherung am Kirchplatz (Vorlage 118/2026) "
    "wird vertagt, weil die Stellungnahme der Polizei noch aussteht. Der "
    "Änderung wird einstimmig zugestimmt."
)


def test_top_mit_punkt_als_verweis_im_satz_gliedert_nicht():
    assert pa.abschnitte(VERWEIS_PROTOKOLL) == []
    assert pa.auszug_aus_protokoll(VERWEIS_PROTOKOLL, "118/2026") is None


# ---- Nackte Nummern „N. Betreff" (SessionNet Sande, GMH-Rumpf) ----
# Wortgetreu gekürzt aus sande/text/sitzung__2385__protokoll_60480.txt: erst die
# Tagesordnung mit denselben Nummern (samt Lücke „4. 5. 6."), dann der
# Protokollteil. Kein „TOP", kein „Zu" — nur die Zahl mit Punkt.
SANDE_PROTOKOLL = (
    "Tagesordnung: 1. Eröffnung der Sitzung, Feststellung der ordnungsgemäßen "
    "Einladung 2. Einwohnerfragestunde 3. Genehmigung der Niederschrift Nr. 37 "
    "vom 13.11.2025 4. 5. 6. Vorstellung des Vorentwurfes des Bebauungsplans "
    "Nr. 54 \"Wasserstoffpark Friesland in Sande\" Vorlage: 167/2025 Vorstellung "
    "des Vorentwurfes des Bebauungsplans Nr. 55 \"Industriegebiet/Eisenbau\" "
    "Vorlage: 166/2025 1. Änderung des Bebauungsplans Nr. 15 \"Posener Straße\" "
    "Vorlage: 169/2025 Beginn: 17:00 Uhr Zur Tagesordnung wurde wie folgt "
    "verhandelt: 1. Eröffnung der Sitzung, Feststellung der ordnungsgemäßen "
    "Einladung Die Ausschussvorsitzende eröffnete die Sitzung. 2. "
    "Einwohnerfragestunde Der Vorschlag wurde mit 6 Gegenstimmen abgelehnt. 3. "
    "Genehmigung der Niederschrift Nr. 37 vom 13.11.2025 Die Fassung der "
    "Niederschrift wurde genehmigt. Abstimmungsergebnis: Einstimmig 4. "
    "Vorstellung des Vorentwurfes des Bebauungsplans Nr. 54 \"Wasserstoffpark "
    "Friesland in Sande\" Vorlage: 167/2025 Die Verwaltung fasste die Ziele "
    "zusammen. Abstimmungsergebnis: Einstimmig 5. Vorstellung des Vorentwurfes "
    "des Bebauungsplans Nr. 55 \"Industriegebiet/Eisenbau\" Vorlage: 166/2025 Das "
    "Planungsbüro stellte den Vorentwurf vor. Abstimmungsergebnis: Einstimmig 6. "
    "1. Änderung des Bebauungsplans Nr. 15 \"Posener Straße\" Vorlage: 169/2025 "
    "Der Rat beschließt die 1. Änderung des Bebauungsplans als Satzung. "
    "Abstimmungsergebnis: Einstimmig"
)


def test_nackte_nummern_gliedern_den_protokollteil():
    auszug = pa.auszug_aus_protokoll(SANDE_PROTOKOLL, "167/2025")
    assert auszug is not None
    assert auszug.startswith("4. Vorstellung des Vorentwurfes")
    assert "Die Verwaltung fasste die Ziele zusammen" in auszug
    assert "Industriegebiet" not in auszug


# Wortgetreu gekürzt aus melle/text/sitzung__7121__beschlussuebersicht_137308.txt.
# Die Aufzählung im Beschlussvorschlag nummeriert ebenfalls „2. … 3. … 4.", und
# Schuljahre wie „2028/2029" sehen aus wie Vorlagennummern.
MELLE_AUFZAEHLUNG = (
    "TOP 6.2 Öffentlich-rechtliche Vereinbarung mit dem Landkreis Osnabrück "
    "Vorlage: 01/2026/0034 Abstimmung: einstimmig empfohlen TOP 6.3 Städtischer "
    "Zuschuss zum schulischen Ganztag ab dem 01.08.2026 Vorlage: 01/2026/0031 "
    "Abstimmung: mit Änderung einstimmig empfohlen Beschlussvorschlag: 1. Die "
    "Grundschulen werden gefördert. 2. Zur Kompensation erfolgt zum Schuljahr "
    "2028/2029 eine einmalige Anpassung der o.g. Beträge um 5%. 3. Die o.g. "
    "Finanzerung gilt ab dem 01.08.2026 bereits für alle vier Jahrgänge. 4. Bei "
    "dem Zuschuss handelt es sich um einen Höchstbetrag. 5. Das o.g. "
    "Bezuschussungsmodell wird im Jahr 2029 evaluiert, um für das Schuljahr "
    "2030/2031 ggf. Anpassungen vornehmen zu können. 6. Für die Übergangszeit der "
    "Schuljahre 2026/27 bis 2028/29 gewährt die Stadt Melle einen Zuschuss."
)


def test_aufzaehlung_im_beschlusstext_gliedert_nicht():
    auszug = pa.auszug_aus_protokoll(MELLE_AUFZAEHLUNG, "01/2026/0031")
    assert auszug.startswith("TOP 6.3 Städtischer Zuschuss")
    assert "Übergangszeit" in auszug


# Protokoll eines Fachausschusses, frei formuliert: Unterpunkte „4.1", „4.2"
# ohne Punkt dahinter, und die Tagesordnung bricht eine Nummer um
# („SV 118/2026- 01").
UNTERPUNKT_PROTOKOLL = (
    "Tagesordnung 4.8 Satzung über die Erhebung von Parkgebühren, 1. Änderung "
    "(SV 118/2026- 01) 4.9 Anfragen 4. Bauen, Planen und Verkehr Niederschrift "
    "(öffentlich), Sitzung Nr. 14 4.1 Neugestaltung des Bahnhofsvorplatzes - "
    "Ergebnis der Bürgerbeteiligung - SV 104/2026-01 Das Planungsbüro fasst die "
    "Rückmeldungen zusammen. Empfehlung: Der Verwaltungsausschuss beschließt die "
    "Variante B. Abstimmungsergebnis angenommen, bei 9 Ja-Stimme(n), 2 "
    "Gegenstimme(n), 0 Stimmenthaltung(en) 4.2 Erwerb einer Teilfläche an der "
    "Mühlenstraße für einen Wendehammer SV 107/2026-01 Der Bürgermeister "
    "erläutert den Kaufpreis. Abstimmungsergebnis angenommen, bei 11 "
    "Ja-Stimme(n), 0 Gegenstimme(n), 0 Stimmenthaltung(en) 4.3 Bericht zu "
    "laufenden Bauvorhaben MV 21/2026-01 Die Verwaltung erläutert die Übersicht. "
    "4.8 Satzung über die Erhebung von Parkgebühren, 1. Änderung SV 118/2026-01 "
    "Die Änderung wird empfohlen. Abstimmungsergebnis angenommen, bei 10 "
    "Ja-Stimme(n)"
)


def test_unterpunkte_gliedern_je_fuer_sich():
    auszug = pa.auszug_aus_protokoll(UNTERPUNKT_PROTOKOLL, "SV 104/2026-01")
    assert auszug.startswith("4.1 Neugestaltung des Bahnhofsvorplatzes")
    assert "9 Ja-Stimme(n)" in auszug
    assert "Erwerb einer Teilfläche" not in auszug


def test_umgebrochene_nummer_in_der_tagesordnung_bleibt_tagesordnung():
    auszug = pa.auszug_aus_protokoll(UNTERPUNKT_PROTOKOLL, "SV 118/2026-01")
    assert auszug.startswith("4.8 Satzung über die Erhebung")
    assert "Die Änderung wird empfohlen" in auszug


# Wortgetreu gekürzt aus badessen/text/sitzung__1311__protokoll_54109.txt: die
# Tagesordnung nummeriert nackt, der Protokollteil mit „zu 11." — die
# Tagesordnung darf keine eigenen Abschnitte bilden.
BAD_ESSEN_PROTOKOLL = (
    "Tagesordnung: 11. Annahme und Vermittlung von Spenden 2025 Vorlage: "
    "BV/FD2/2025/770 12. Jahresabschluss 2024 der Kinderland Bad Essen gGmbH "
    "Vorlage: BV/FD1/2025/764 13. Mobilitätskonzept Wittlager Land Vorlage: "
    "BV/FD3/2025/771 14. Beantwortung schriftlicher Anfragen P r o t o k o ll : "
    "zu 11. Annahme und Vermittlung von Spenden 2025 Vorlage: BV/FD2/2025/770 "
    "Ratsvorsitzende Gottlieb erläutert den Sachverhalt. Abstimmungsergebnis: Ja: "
    "Nein: Enthaltung: 31 0 1 zu 12. Jahresabschluss 2024 der Kinderland Bad "
    "Essen gGmbH Vorlage: BV/FD1/2025/764 Abstimmungsergebnis: einstimmig zu 13. "
    "Mobilitätskonzept Wittlager Land Vorlage: BV/FD3/2025/771 Zur Kenntnis genommen."
)


def test_nackt_nummerierte_tagesordnung_bildet_keine_abschnitte():
    assert not any(a.startswith(("11. Annahme", "12. Jahresabschluss"))
                   for a in pa.abschnitte(BAD_ESSEN_PROTOKOLL))


def test_protokollnummer_in_der_fusszeile_ist_keine_vorlagennummer():
    # Manche Portale drucken „Protokoll Nr. 3/2026" auf jede Seite. Als Vorlagennummer
    # gelesen, kehrte sie „später im Kopf" wieder, und jede Überschrift davor
    # galt als Tagesordnung.
    fuss = " Protokoll Nr. 3/2026 – Ausschuss für Umwelt und Bauen Blatt 2 "
    text = (
        "6. Satzung über Werbeanlagen Vorlagen-Nr. UA 41/2026 Der Ausschuss "
        "empfiehlt einstimmig." + fuss + "7. Bauantrag Lagerhalle Ziegeleiweg "
        "Vorlagen-Nr. UA 44/2026 Einstimmig beschlossen." + fuss +
        "8. Parkraumkonzept Vorlagen-Nr. UA 47/2026 Mehrheitlich "
        "abgelehnt." + fuss + "9. Mitteilungen Keine.")
    auszug = pa.auszug_aus_protokoll(text, "UA 44/2026")
    assert auszug.startswith("7. Bauantrag Lagerhalle Ziegeleiweg")
    assert "abgelehnt" not in auszug


def test_aufzaehlung_innerhalb_eines_top_verdraengt_die_top_gliederung_nicht():
    # Aus dem Stop-Gate-Review: drei echte TOP-Abschnitte, im letzten ein
    # nummerierter Beschlussvorschlag mit Vorlagen-Verweisen. Die Aufzählung
    # liegt ganz INNERHALB eines Abschnitts und darf die Gliederung nicht
    # übernehmen.
    text = (
        "TOP 1 Erster Punkt Vorlage: A-1 Beschluss: einstimmig angenommen. "
        "TOP 2 Zweiter Punkt Vorlage: A-2 Beschluss: einstimmig angenommen. "
        "TOP 3 Dritter Punkt Vorlage: A-3 Beschlussvorschlag: "
        "1. Zustimmung zur Vorlage: B-1 und zum Plan 17/2025 "
        "2. Weiterleitung der Vorlage: B-2 an den Kreis 18/2025 "
        "3. Kenntnisnahme der Vorlage: B-3 Bericht 19/2025 "
        "Beschluss: mehrheitlich abgelehnt.")
    teile = pa.abschnitte(text)
    assert [t[:5] for t in teile] == ["TOP 1", "TOP 2", "TOP 3"]


# ---- „TOP n:" mit Doppelpunkt (SessionNet PHP, Amt Itzehoe-Land) ----
# Wortgetreu gekürzt aus itzehoeland/text/sitzung__2026-09-17_GV_Peissen__
# protokoll_112598.txt. Ohne den Doppelpunkt fand keiner der Dialekte eine
# Marke: 38 von 76 Itzehoe-Land-Protokollen ergaben 0 Abschnitte, keine der
# 319 Vorlagen bekam einen Beschluss-Status (2026-10-01).
PEISSEN_PROTOKOLL = (
    "TOP 4: Bericht des Bürgermeisters 4.1 11.05.2026 Teilnahme am "
    "Amtsausschuss des Amtes Itzehoe-Land. TOP 5: Jahresabschluss der Gemeinde "
    "Peissen für das Jahr 2025 Vorlage: Pei/AfF/1931/2026 Ausschussvorsitzende "
    "Hülsing berichtet von der Sitzung des Rechungsprüfungsausschusses am "
    "31.08.2026. Beschluss: Die Gemeindevertretung beschließt, der "
    "Jahresabschluss 2025 und der Lagebericht 2025 werden in der vorgelegten "
    "Fassung beschlossen. Abstimmungsergebnis: 8 dafür TOP 6: Abschluss eines "
    "Vertrages zur finanziellen Beteiligung der Gemeinde Peissen gemäß § 6 EEG "
    "Vorlage: Pei/AfF/1936/2026 Bürgermeister Bahr berichtet, dass Gemeinden "
    "vom Anlagenbetreiber finanziell beteiligt werden sollen. Beschluss: Die "
    "Gemeindevertretung stimmt dem Abschluss des Vertrages zu. "
    "Abstimmungsergebnis: 8 dafür TOP 7: Kenntnisnahme einer Eilentscheidung "
    "Vorlage: Pei/BA/0864/2026"
)


def test_top_marke_mit_doppelpunkt_gliedert():
    auszug = pa.auszug_aus_protokoll(PEISSEN_PROTOKOLL, "Pei/AfF/1931/2026")
    assert auszug is not None
    assert auszug.startswith("TOP 5: Jahresabschluss")
    assert pa.hat_ergebnis(auszug)
    assert "Windpark" not in auszug and "EEG" not in auszug


# ALLRIS-net-Protokoll, frei formuliert: „zu TOP 7:" ist hier der Verweis eines
# Teilbeschlusses auf den eigenen Punkt. Als Marke gelesen, endete der Abschnitt
# vor dem Abstimmungsergebnis.
VERWEIS_ZU_TOP_PROTOKOLL = (
    "TOP 6 Mitteilungen Es liegen keine Mitteilungen vor. TOP 7 Satzung über die "
    "Benutzung der Obdachlosenunterkünfte BV/2026/041 Die Amtsverwaltung "
    "erläutert die beiden Änderungen. Über die Änderungen wird getrennt "
    "abgestimmt. Beschluss 2 zu TOP 7: Die Gebühr je Platz wird auf 180 Euro im "
    "Monat festgesetzt. Abstimmungsergebnis: Seite: 4/12 Ja-Stimmen Nein-Stimmen "
    "Enthaltungen 11 2 0 Damit ist die Satzung beschlossen. TOP 8 Bauvoranfrage "
    "Gewerbegebiet Nord BV/2026/044 Der Bauausschuss hat vorberaten."
)


def test_top_mit_doppelpunkt_hinter_zu_ist_ein_verweis():
    auszug = pa.auszug_aus_protokoll(VERWEIS_ZU_TOP_PROTOKOLL, "BV/2026/041")
    assert auszug.startswith("TOP 7 Satzung über die Benutzung")
    assert "Enthaltungen 11 2 0" in auszug
    assert pa.hat_ergebnis(auszug)


def test_nummerierter_beschlussvorschlag_verdraengt_doppelpunkt_tops_nicht():
    """Die Doppelpunkt-Überschrift ist eine „Überschrift mit Vorlage im Kopf"
    wie „TOP 1 Betreff": eine Aufzählung im Beschlussvorschlag darf sie nicht
    überstimmen (Review 2026-10-01)."""
    text = (
        "TOP 1: Haushalt 2027 Vorlage: A/1/2026 Beschlussvorschlag: 1. Erster "
        "Punkt Vorlage: B/1/2026 2. Zweiter Punkt Vorlage: B/2/2026 3. Dritter "
        "Punkt Vorlage: B/3/2026 4. Vierter Punkt Vorlage: B/4/2026 "
        "Abstimmungsergebnis: einstimmig TOP 2: Sonstiges Vorlage: A/2/2026 "
        "Beschluss: zur Kenntnis genommen")
    assert pa.auszug_aus_protokoll(text, "A/1/2026").startswith("TOP 1: Haushalt")
    assert pa.auszug_aus_protokoll(text, "A/2/2026").startswith("TOP 2: Sonstiges")


# ---- „Zu N." und der Betreff als Anker (ALLRIS net, Amtsportale) ----
# Die Tagesordnung gliedert mit „TOP N", der Protokollteil mit „Zu N."; die
# Vorlagennummer steht NUR in der Tagesordnung. Der TOP-Dialekt hatte die
# Mehrheit, zerlegt wurde die Tagesordnung, und Hunderte Fundstellen trugen nur
# deren Zeile. Frei formuliert.
ZU_PUNKT_PROTOKOLL = (
    "Tagesordnung, öffentlich TOP 1 Begrüßung und Feststellung der "
    "ordnungsgemäßen Ladung TOP 2 Fragen der Einwohnerinnen und Einwohner TOP 3 "
    "Beschaffung eines Mannschaftstransportwagens für die Freiwillige Feuerwehr "
    "GV/031/2025 TOP 4 Sanierung des Dorfgemeinschaftshauses: Auftrag für die "
    "Heizungsanlage GV/034/2025 TOP 5 Bericht der Bürgermeisterin TOP 6 "
    "Verschiedenes Seite 2 Niederschrift, öffentlicher Teil Zu 1. Begrüßung und "
    "Feststellung der ordnungsgemäßen Ladung Die Bürgermeisterin begrüßt die "
    "Anwesenden und stellt die Ladung fest. Abstimmungsergebnis: Einstimmig. "
    "Zu 2. Fragen der Einwohnerinnen und Einwohner Eine Anwohnerin fragt nach dem "
    "Winterdienst. Zu 3. Beschaffung eines Mannschaftstransportwagens für die "
    "Freiwillige Feuerwehr Der Wehrführer begründet den Bedarf. Beschluss Die "
    "Gemeindevertretung beschließt die Beschaffung eines Mannschaftstrans￿ "
    "portwagens bis 65.000 Euro. Abstimmungsergebnis Einstimmig Zu 4. Sanierung "
    "des Dorfgemeinschaftshauses: Auftrag für die Heizungsanlage Seite 3 Die "
    "Angebote liegen noch nicht vollständig vor. Beschluss Die Entscheidung wird "
    "vertagt."
)


# Wortgetreu gekürzt aus badessen/text/sitzung__1311__protokoll_54109.txt: die
# Tagesordnung nummeriert nackt, der Protokollteil mit kleinem „zu 1." — als
# Kette gliedert er auch die Punkte ohne Vorlage.
ZU_KETTE_PROTOKOLL = (
    "T a g e so rd nu n g: Öffentlicher Teil 1. 2. 3. 4. Eröffnung der Sitzung "
    "Feststellung der ordnungsgemäßen Ladung und der anwesenden Ratsmitglieder "
    "Feststellung der Beschlussfähigkeit Feststellung der Tagesordnung "
    "11. Annahme und Vermittlung von Spenden 2025 Vorlage: BV/FD2/2025/770 "
    "12. Jahresabschluss 2024 der Kinderland Bad Essen gGmbH Vorlage: "
    "BV/FD1/2025/764 zu 1. Eröffnung der Sitzung Ratsvorsitzende Gottlieb eröffnet "
    "die Sitzung und begrüßt die anwesenden Ratsmitglieder. zu 2. Feststellung der "
    "ordnungsgemäßen Ladung und der anwesenden Ratsmitglieder Die Vorsitzende "
    "stellt die ordnungsgemäße Ladung fest. zu 3. Feststellung der "
    "Beschlussfähigkeit Die Ratsvorsitzende stellt die Beschlussfähigkeit des "
    "Rates fest. zu 4. Feststellung der Tagesordnung Die Tagesordnung wird in der "
    "vorliegenden geänderten Fassung einstimmig festgestellt. zu 11. Annahme und "
    "Vermittlung von Spenden 2025 Vorlage: BV/FD2/2025/770 Ratsvorsitzende "
    "Gottlieb erläutert den Sachverhalt. Abstimmungsergebnis: Ja: Nein: "
    "Enthaltung: 31 0 1 Seite 8 von 14 zu 12. Jahresabschluss 2024 der Kinderland "
    "Bad Essen gGmbH Vorlage: BV/FD1/2025/764 Beschluss: Der Rat der Gemeinde Bad "
    "Essen fasst folgende Beschlüsse:"
)


def test_kleine_zu_kette_gliedert_den_protokollteil():
    teile = pa.abschnitte(ZU_KETTE_PROTOKOLL)
    assert [t[:5] for t in teile] == ["zu 1.", "zu 2.", "zu 3.", "zu 4.",
                                      "zu 11", "zu 12"]
    auszug = pa.auszug_aus_protokoll(ZU_KETTE_PROTOKOLL, "BV/FD2/2025/770")
    assert auszug.startswith("zu 11. Annahme")
    assert "BV/FD1/2025/764" not in auszug and pa.hat_ergebnis(auszug)


def test_zu_kette_gliedert_den_protokollteil_nicht_die_tagesordnung():
    teile = pa.abschnitte(ZU_PUNKT_PROTOKOLL)
    assert [t[:5] for t in teile] == ["Zu 1.", "Zu 2.", "Zu 3.", "Zu 4."]


def _zu_sitzung(slug, sid, gremium, datum):
    url = (f"https://storage.googleapis.com/example-ratsmonitor-data/"
           f"{slug}/sitzungen/{sid}/protokoll_doc1.pdf")
    return url, f"{slug}/text/sitzung__{sid}__protokoll_doc1.txt", {
        "id": f"{slug}:{sid}", "slug": slug, "gremium": gremium, "sitzungsdatum": datum,
        "dokumente": [{"doktyp": "protokoll", "label": "Niederschrift", "url": url}]}


def _zu_vorlage(slug, sid, nummer, betreff, gremium, datum):
    return {"id": f"{slug}:{sid}", "slug": slug, "vorlagennummer": nummer,
            "betreff": betreff,
            "beratungen": [{"gremium": gremium, "sitzungsdatum": datum}]}


GV_PROBSTEDT = "Gemeindevertretung Probstedt"
MTW = "Beschaffung eines Mannschaftstransportwagens für die Freiwillige Feuerwehr"


def test_vorlage_ohne_nummer_im_abschnitt_findet_ihn_ueber_den_betreff():
    gv = GV_PROBSTEDT
    _url, key, sitzung = _zu_sitzung("allrisnetl", "5120", gv, "2025-11-18")
    vorlagen = [
        _zu_vorlage("allrisnetl", "1", "GV/031/2025", MTW, gv, "2025-11-18"),
        # Derselbe Betreff in einer anderen Sitzung am selben Tag: kein Kandidat.
        _zu_vorlage("allrisnetl", "2", "BA/012/2025",
                    "Sanierung des Dorfgemeinschaftshauses: Auftrag für die Heizungsanlage",
                    "Bauausschuss Probstedt", "2025-11-18"),
    ]
    index = pa.aktualisiere_index(_FakeS3({key: ZU_PUNKT_PROTOKOLL}), sitzungen=[sitzung],
                                  vorlagen=vorlagen, index={}, log=lambda *a: None)

    assert set(index["fundstellen"]) == {"allrisnetl:1"}
    f = index["fundstellen"]["allrisnetl:1"][0]
    assert f["auszug"].startswith("Zu 3. Beschaffung eines Mannschaftstransportwagens")
    assert f["ergebnis"] is True


# Die Tagesordnungs-Tabelle zerfällt beim Extrahieren in Spalten (Betreffs, dann
# Nummern, dann Vorlagen), der Betreff im Abschnitt trägt Trennstriche. Frei
# formuliert.
TRENNSTRICH_PROTOKOLL = (
    "Neufassung der Friedhofssatzung Anfragen der Gemeindevertreter 2 3 4 5 6 "
    "Vorlage GV/2025/071 GV/2025/072 GV/2025/074 GV/2025/077 Seite 2/11 Gemeinde "
    "Achterholm Niederschrift Öffentlicher Teil Zu 1. Eröffnung, Begrüßung und "
    "Feststellung der Beschluss- fähigkeit Die Bürgermeisterin eröffnet die "
    "Sitzung. Zu 2. Einwohnerfragestunde Es liegen keine Fragen vor. Zu 3. "
    "Bericht der Bürgermeisterin Die Bürgermeisterin berichtet über den "
    "Breitbandausbau. Zu 5. Zuschuss an den Sportverein für die Erneuerung der "
    "Flutlichtanlage Der Finanzausschuss hat einen Zuschuss von 6.000 € empfohlen. "
    "Beschluss: Die Gemeindevertretung gewährt einen Zuschuss von 6.000 €. "
    "Abstimmungsergebnis: Ja-Stimmen: 9 Nein-Stimmen: 0 Enthaltungen: 1 Zu 8. "
    "Beschlussfassung über die 1. Nachtragshaushalts- satzung und den 1. "
    "Nachtragshaushaltsplan für das Haushaltsjahr 2026 Die Kämmerin erläutert die "
    "Veränderungen. Beschluss: Die Gemeindevertretung beschließt die 1. "
    "Nachtragshaushaltssatzung 2026. Abstimmungsergebnis: Ja-Stimmen: 9 "
    "Nein-Stimmen: 1 Enthaltungen: 0 Zu 9. Neufassung der Friedhofssatzung Die "
    "Amtsverwaltung stellt den Entwurf vor."
)


def test_betreff_mit_trennstrich_und_mehrdeutigkeit():
    gv = "Gemeindevertretung Achterholm"
    _url, key, sitzung = _zu_sitzung("allrisnetn", "4400", gv, "2025-12-09")
    nachtrag = ("Beschlussfassung über die 1. Nachtragshaushaltssatzung und den 1. "
                "Nachtragshaushaltsplan für das Haushaltsjahr 2026")
    vorlagen = [
        _zu_vorlage("allrisnetn", "7303", "GV/2025/074", nachtrag, gv, "2025-12-09"),
        _zu_vorlage("allrisnetn", "4953", "GV/2025/071",
                    "Zuschuss an den Sportverein für die Erneuerung der Flutlichtanlage",
                    gv, "2025-12-09"),
        # Zwei Vorlagen, ein Abschnitt: keiner bekommt ihn.
        _zu_vorlage("allrisnetn", "6270", "GV/2025/077",
                    "Neufassung der Friedhofssatzung", gv, "2025-12-09"),
        _zu_vorlage("allrisnetn", "6271", "GV/2025/077-1",
                    "Neufassung der Friedhofssatzung", gv, "2025-12-09"),
    ]
    index = pa.aktualisiere_index(_FakeS3({key: TRENNSTRICH_PROTOKOLL}),
                                  sitzungen=[sitzung], vorlagen=vorlagen, index={},
                                  log=lambda *a: None)

    assert set(index["fundstellen"]) == {"allrisnetn:7303", "allrisnetn:4953"}
    assert index["fundstellen"]["allrisnetn:7303"][0]["auszug"].startswith("Zu 8.")
    assert index["fundstellen"]["allrisnetn:4953"][0]["ergebnis"] is True


# „Zu 1. einstimmig …" ist die Liste der Einzelabstimmungen INNERHALB eines
# Punkts, keine Gliederung. Als Kette gelesen, warf sie alles davor als
# Tagesordnung weg (Simulation 2026-10-06: fünf Fundstellen mit
# Ergebnis verloren). Frei formuliert.
EINZELABSTIMMUNG_PROTOKOLL = (
    "5. Erweiterung der Mensa an der Lindenschule um einen zweiten Speiseraum "
    "BV-0412/2026 Die Schulleitung stellt den Raumbedarf dar. Abstimmungsergebnis: "
    "Einstimmig 6. Schulwegplan für die Grundschulen: Fortschreibung und neue "
    "Beschilderung BV-0419/2026 Die Verwaltung erläutert die vier "
    "Beschlusspunkte. Abstimmungsergebnis: Zu 1. einstimmig Zu 2. mehrheitlich "
    "bei 3 Gegenstimmen Zu 3. abgelehnt Zu 4. mehrheitlich bei 2 Enthaltungen "
    "7. Ganztagsangebot an der Waldschule: Auswertung der Elternbefragung "
    "BV-0423/2026 Die Verwaltung berichtet. Abstimmungsergebnis: Einstimmig"
)


def test_einzelabstimmungen_mit_zu_sind_keine_gliederung():
    auszug = pa.auszug_aus_protokoll(EINZELABSTIMMUNG_PROTOKOLL, "BV-0412/2026")
    assert auszug is not None and auszug.startswith("5. Erweiterung der Mensa")
    auszug = pa.auszug_aus_protokoll(EINZELABSTIMMUNG_PROTOKOLL, "BV-0419/2026")
    assert auszug.startswith("6. Schulwegplan")
    assert "Zu 4. mehrheitlich" in auszug


def test_betreff_weg_fuellt_nur_luecken():
    """Hat die Vorlage für diese Sitzung schon einen Protokollauszug, bleibt er:
    der Betreff-Weg ersetzt keine Fundstelle, die über die Nummer belegt ist
    (Simulation 2026-10-06: zehn Auszüge eines OParl-Portals verdrängt)."""
    gv = GV_PROBSTEDT
    url, key, sitzung = _zu_sitzung("allrisnetl", "5120", gv, "2025-11-18")
    auszug_url = url.replace("protokoll_doc1", "protokollauszug_doc2")
    sitzung["dokumente"].append({"doktyp": "protokollauszug", "url": auszug_url,
                                 "label": "Auszug GV/031/2025"})
    auszug_key = key.replace("protokoll_doc1", "protokollauszug_doc2")
    vorlagen = [_zu_vorlage("allrisnetl", "1", "GV/031/2025", MTW, gv, "2025-11-18")]
    s3 = _FakeS3({key: ZU_PUNKT_PROTOKOLL,
                  auszug_key: f"Zu 3. {MTW} GV/031/2025 Beschluss: wird beschlossen."})
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)

    [f] = index["fundstellen"]["allrisnetl:1"]
    assert f["quelle"] == "protokollauszug"


# Gemeindevertretung eines Amtsportals, frei formuliert: „TOP 4" ist hier der
# Kopf der Tagesordnung, der Betreff steht nur IN ihrer Aufzählung. Der Betreff
# muss die Überschrift sein, nicht irgendwo im Kopf.
TAGESORDNUNG_IM_KOPF = (
    "TOP 1 Begrüßung TOP 4 Tagesordnung: 1 . 2 . 3 . 4 . 5 . 6 . 7 . "
    "Eröffnung und Feststellung der Beschlussfähigkeit Fragestunde für Einwohner "
    "Vorhabenbezogener Bebauungsplan Nr. 12 \"Ferienhäuser am Strandweg\" der "
    "Gemeinde Probsee; hier: Abwägung der Stellungnahmen und Satzungsbeschluss "
    "Bericht der Bürgermeisterin Anfragen Eröffnung und Feststellung der "
    "Beschlussfähigkeit Die Bürgermeisterin eröffnet die Sitzung. Beschluss: "
    "einstimmig TOP 5 Anfragen"
)


def test_betreff_muss_die_ueberschrift_sein():
    betreff = ("Vorhabenbezogener Bebauungsplan Nr. 12 \"Ferienhäuser am Strandweg\" "
               "der Gemeinde Probsee; hier: Abwägung der Stellungnahmen und "
               "Satzungsbeschluss")
    teile = pa.abschnitte(TAGESORDNUNG_IM_KOPF)
    assert pa.vorlagen_ueber_betreff(teile, [("BP 12/2026", betreff, "sessiong:310")]) == {}


# ALLRIS net, Änderung der Tagesordnung, frei formuliert. Die Marke ist ein
# Querverweis, der Betreff steht in Anführungszeichen dahinter, und so hängt an
# ihm kein eigener Abschnitt (Simulation 2026-10-06).
TO_AENDERUNG = (
    "TOP 1 Eröffnung 2. TOP 12 „Neubau eines Bolzplatzes am Sportzentrum“ und "
    "TOP 13 „Konzept für Trinkwasserbrunnen“ zu vertagen, weil die "
    "Kostenschätzung noch fehlt. Dem Vorschlag wird gefolgt. "
    "Abstimmungsergebnis: Ja-Stimmen 19 Nein-Stimmen 0 Enthaltungen 1"
)
TO_KANDIDATEN = [("Q/1", "Neubau eines Bolzplatzes am Sportzentrum", "allrisnetd:610"),
                 ("Q/2", "Konzept für Trinkwasserbrunnen", "allrisnetd:611")]


def test_betreff_in_anfuehrungszeichen_ist_ein_verweis():
    teile = pa.abschnitte(TO_AENDERUNG)
    assert pa.vorlagen_ueber_betreff(teile, TO_KANDIDATEN) == {}


# ---- Review 2026-10-06 zum Betreff-Weg ----
def test_kurzer_betreff_trifft_keine_laengere_ueberschrift():
    teile = ['Zu 5. Bebauungsplan Nr. 80 "Am Deich" Beschluss: Abstimmungsergebnis: einstimmig',
             "Zu 7. 1. Nachtragshaushaltssatzung 2026 Beschluss: Abstimmungsergebnis: einstimmig"]
    kandidaten = [("BV/1", "Bebauungsplan Nr. 8", "x:1"),
                  ("BV/2", "Haushaltssatzung 2026", "x:2")]
    assert pa.vorlagen_ueber_betreff(teile, kandidaten) == {}


def test_querverweis_ohne_anfuehrungszeichen_ist_keine_fundstelle():
    text = ("TOP 1 Eröffnung 2. TOP 12 Neubau eines Bolzplatzes am Sportzentrum und "
            "TOP 13 Konzept für Trinkwasserbrunnen zu vertagen, weil die "
            "Kostenschätzung noch fehlt. Dem Vorschlag wird gefolgt. "
            "Abstimmungsergebnis: Ja-Stimmen 19 Nein-Stimmen 0 Enthaltungen 1")
    assert pa.vorlagen_ueber_betreff(pa.abschnitte(text), TO_KANDIDATEN) == {}


def test_spaeterer_auszug_verdraengt_die_betreff_fundstelle():
    """Der Auszug kommt im nächsten Lauf: die Nummer schlägt den Betreff."""
    gv = GV_PROBSTEDT
    url, key, sitzung = _zu_sitzung("allrisnetl", "5120", gv, "2025-11-18")
    vorlagen = [_zu_vorlage("allrisnetl", "1", "GV/031/2025", MTW, gv, "2025-11-18")]
    s3 = _FakeS3({key: ZU_PUNKT_PROTOKOLL})
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index={}, log=lambda *a: None)
    assert index["fundstellen"]["allrisnetl:1"][0]["quelle"] == "protokoll"

    auszug_url = url.replace("protokoll_doc1", "protokollauszug_doc2")
    sitzung["dokumente"].append({"doktyp": "protokollauszug", "url": auszug_url,
                                 "label": "Auszug GV/031/2025"})
    s3.objects[key.replace("protokoll_doc1", "protokollauszug_doc2")] = (
        f"Zu 3. {MTW} GV/031/2025 Beschluss: beschlossen.".encode())
    index = pa.aktualisiere_index(s3, sitzungen=[sitzung], vorlagen=vorlagen,
                                  index=index, log=lambda *a: None)
    [f] = index["fundstellen"]["allrisnetl:1"]
    assert f["quelle"] == "protokollauszug"


def test_ergaenzung_mit_gleichem_betreff_bekommt_den_abschnitt_nicht_allein():
    """Hat die Stammvorlage schon eine Fundstelle, ist die Lage trotzdem
    mehrdeutig: zwei Vorlagen, ein Abschnitt."""
    teile = ["Zu 4. Neufassung der Friedhofssatzung Beschluss: einstimmig beschlossen"]
    alle = [("GV/2025/077", "Neufassung der Friedhofssatzung", "k:1"),
            ("GV/2025/077-1", "Neufassung der Friedhofssatzung", "k:2")]
    assert pa.vorlagen_ueber_betreff(teile, alle, offen={"k:2"}) == {}


# „zu TOP 7.5" ist in manchem Portal die Überschrift, kein Querverweis; die
# Nummer steht erst hinter „Beschluss:", also nur der Betreff als Anker. Frei
# formuliert.
ZU_TOP_PROTOKOLL = (
    "zu TOP 7.4 Haushalt 2026 - Budget Jugendpflege, Grundansatz Nach kurzer "
    "Aussprache: Der Antrag hat sich mit der Entscheidung zum TOP 7.3 erledigt "
    "und wird zurückgezogen. zu TOP 7.5 Haushalt 2026 - Budget Jugendpflege; "
    "Antrag der Grünen-Fraktion auf eine zusätzliche halbe Stelle Die Fraktion "
    "begründet den Antrag. Beschluss: HH-2026/14 Die halbe Stelle wird "
    "eingerichtet. Abstimmungsergebnis: einstimmig"
)


def test_zu_vor_der_marke_ist_eine_ueberschrift():
    kandidaten = [("HH-2026/14", "Haushalt 2026 - Budget Jugendpflege; Antrag der "
                                 "Grünen-Fraktion auf eine zusätzliche halbe Stelle",
                   "allrisnetk:520")]
    treffer = pa.vorlagen_ueber_betreff(pa.abschnitte(ZU_TOP_PROTOKOLL), kandidaten)
    assert list(treffer) == ["allrisnetk:520"]
    assert treffer["allrisnetk:520"].startswith("TOP 7.5 Haushalt 2026")
