"""Tests für `analytics_rollup` — den nächtlichen Rollup der Nutzungs-Analyse.

Der Rollup ist die eine Stelle, an der aus Rohereignissen Kennzahlen werden.
Alles Rechnende ist deshalb eine reine Funktion und wird hier ohne Netz, ohne
Bucket und ohne Uhr geprüft; die Außenkanten kommen als `speicher`-Objekt herein
(Muster `abo_lauf.lauf`), das die Tests als Attrappe stellen.
"""
import datetime
import json

import analytics_journal as aj
import analytics_pseudonym as ap
import analytics_rollup as ar


# ---------------------------------------------------------------------------
# Prefixe: IAM-Kopplung
# ---------------------------------------------------------------------------
def test_journal_prefix_ist_festgenagelt():
    """Der App-SA darf auf dem privaten Bucket NUR unterhalb von `analytics/`
    schreiben (bedingte IAM-Bindung, SPEC §13.4). Wer einen dieser Prefixe
    verschiebt, verliert das Recht still — alle Journal-Schreiber sind
    fail-open (Muster `test_abo_store.py`)."""
    assert aj.PREFIX == "analytics/journal/"
    assert ar.JOURNAL_PREFIX == "analytics/journal/"
    assert ar.TAGE_PREFIX == "analytics/rollup/tage/"
    assert ar.BESTAND_PREFIX == "analytics/rollup/bestand/"
    assert ar.NUTZER_PREFIX == "analytics/nutzer/"
    assert ar.STAND_KEY == "analytics/rollup/stand.json"


# ---------------------------------------------------------------------------
# Seiten-Normalisierung (SPEC §8.1)
# ---------------------------------------------------------------------------
def test_bereich_wurzel_ist_der_explorer():
    assert ar.bereich("/") == "explorer"
    # Auch mit Query-Anhang bleibt die Wurzel die Wurzel (der Tracker schneidet
    # die Query zwar ab, der Rollup verlässt sich nicht darauf).
    assert ar.bereich("/?stadt=Melle") == "explorer"


def test_bereich_ohne_pfad_ist_unbekannt():
    """Ein `seite`-Ereignis ohne `pfad` ist ein kaputter oder künftiger
    Schreiber, KEIN Explorer-Aufruf. Auf „explorer" zu fallen polierte still
    den meistgenutzten Zähler des Hauses — und niemand sähe je, dass da etwas
    schiefläuft."""
    assert ar.bereich("") == ar.BEREICH_UNBEKANNT
    assert ar.bereich(None) == ar.BEREICH_UNBEKANNT
    assert ar.bereich("   ") == ar.BEREICH_UNBEKANNT
    # Relativ und ohne Segment: auch das ist kein Explorer.
    assert ar.bereich("?q=x") == ar.BEREICH_UNBEKANNT


def test_bereich_ist_das_erste_pfadsegment():
    assert ar.bereich("/vorlage/melle/2026-123") == "vorlage"
    assert ar.bereich("/themen-monitoring/neu") == "themen-monitoring"


def test_bereich_bleibt_label_agnostisch():
    """Der Rollup liest die TS-Registry NICHT (SPEC §8.1, ANNAHME am Ende).
    Ein unbekanntes Segment wird roh gezählt; das `unbekannt:`-Etikett entsteht
    erst in `/statistik`."""
    assert ar.bereich("/voellig-neue-seite") == "voellig-neue-seite"


def test_kommune_nur_aus_vorlage_und_sitzung():
    assert ar.kommune_aus_pfad("/vorlage/melle/2026-123") == "melle"
    assert ar.kommune_aus_pfad("/sitzung/lkos/abc") == "lkos"
    assert ar.kommune_aus_pfad("/vorlage") is None
    assert ar.kommune_aus_pfad("/person/p-123") is None


# ---------------------------------------------------------------------------
# Dokument-Schlüssel und Archiv-Tiefe (SPEC §8.2)
# ---------------------------------------------------------------------------
def test_dokument_schluessel_nimmt_key_und_volle_url():
    """`detail.dokument` trägt mal den blanken Objekt-Key, mal die kanonische
    GCS-URL (`resolvePdfSrc` liefert beides). Beide müssen auf denselben
    Schlüssel fallen, sonst zählte dasselbe PDF zweimal."""
    key = "melle/vorlagen/2026-123/00_vorlage.pdf"
    assert ar.dokument_schluessel(key) == key
    assert ar.dokument_schluessel(
        "https://storage.googleapis.com/example-ratsmonitor-data/" + key) == key


def test_dokument_schluessel_dekodiert_prozentzeichen():
    assert ar.dokument_schluessel(
        "https://storage.googleapis.com/example-ratsmonitor-data/"
        "melle/vorlagen/a%20b/00_vorlage.pdf") == "melle/vorlagen/a b/00_vorlage.pdf"


def test_dokument_schluessel_ohne_wert():
    assert ar.dokument_schluessel("") is None
    assert ar.dokument_schluessel(None) is None


def test_datumskarte_joint_vorlagen_und_sitzungen():
    karte = ar.datumskarte(
        [{"freigabedatum": "2026-08-01",
          "pdf_view_url": "https://storage.googleapis.com/b/melle/vorlagen/x/00_vorlage.pdf",
          "dokumente": [{"url": "https://storage.googleapis.com/b/melle/vorlagen/x/01_anlage.pdf"}]}],
        [{"sitzungsdatum": "2025-01-05",
          "dokumente": [{"url": "https://storage.googleapis.com/b/melle/sitzungen/s1/protokoll_7.pdf"}]}])
    assert karte["melle/vorlagen/x/00_vorlage.pdf"] == "2026-08-01"
    assert karte["melle/vorlagen/x/01_anlage.pdf"] == "2026-08-01"
    assert karte["melle/sitzungen/s1/protokoll_7.pdf"] == "2025-01-05"


def test_archiv_bucket_kennt_die_sechs_faecher():
    tag = "2026-08-24"
    assert ar.archiv_bucket("2026-08-20", tag) == "u7t"
    assert ar.archiv_bucket("2026-08-01", tag) == "u30t"
    assert ar.archiv_bucket("2026-06-15", tag) == "u90t"
    assert ar.archiv_bucket("2025-10-01", tag) == "u365t"
    assert ar.archiv_bucket("2019-03-02", tag) == "mehr_als_1j"
    assert ar.archiv_bucket(None, tag) == "unbekannt"
    assert ar.archiv_bucket("kein datum", tag) == "unbekannt"


def test_archiv_bucket_zaehlt_kuenftige_dokumente_als_frisch():
    """Eine Vorlage mit Freigabedatum von morgen ist kein Archivfund."""
    assert ar.archiv_bucket("2026-08-25", "2026-08-24") == "u7t"


# ---------------------------------------------------------------------------
# Deadman (SPEC §8.5)
# ---------------------------------------------------------------------------
def test_lauf_gesund_werktag_ohne_events_ist_ungesund():
    assert ar._lauf_gesund(0, True, 0, 0) is False


def test_lauf_gesund_wochenende_ohne_events_ist_gesund():
    assert ar._lauf_gesund(0, False, 0, 0) is True


def test_lauf_gesund_fehler_schlaegt_alles():
    assert ar._lauf_gesund(5000, True, 1, 12) is False


def test_lauf_gesund_normalfall():
    assert ar._lauf_gesund(120, True, 0, 3) is True


def test_lauf_gesund_werktag_mit_events_aber_ohne_pseudonyme_ist_ungesund():
    """Der stille Ausfall, den die Event-Zahl allein NICHT sieht: fehlt
    `ANALYTICS_PSEUDONYM_SECRET` auf Vercel, nimmt `/api/nutzung` jeden Batch
    weiter an und schreibt ihn mit `nutzer: null`. Events > 0, Lauf grün — und
    WAU, DAU, Funnel und Arbeitszeit stehen dauerhaft auf 0."""
    assert ar._lauf_gesund(2000, True, 0, 0) is False


def test_lauf_gesund_wochenende_ohne_pseudonyme_ist_gesund():
    """Am Wochenende beweist die Redaktion nichts — dieselbe Nachsicht wie bei
    der Event-Zahl, sonst alarmierte der Job jeden Sonntagmorgen."""
    assert ar._lauf_gesund(2000, False, 0, 0) is True


def test_lauf_gesund_ein_einziges_pseudonym_genuegt():
    """Gemessen wird „gibt es überhaupt noch unterscheidbare Nutzer", nicht
    „sind es genug"."""
    assert ar._lauf_gesund(2000, True, 0, 1) is True


def test_ist_werktag():
    assert ar.ist_werktag("2026-08-24") is True   # Montag
    assert ar.ist_werktag("2026-08-22") is False  # Samstag
    assert ar.ist_werktag("2026-08-23") is False  # Sonntag


# ---------------------------------------------------------------------------
# Aggregation (SPEC §8.2) — Attrappen für die Journal-Objekte
# ---------------------------------------------------------------------------
def objekt(events, *, nutzer="aaaaaaaaaaaaaaaa", quelle="web", batch="b1"):
    return aj.objekt(quelle, nutzer, events, batch=batch,
                     empfangen=datetime.datetime(2026, 8, 24, 9, 0, 0,
                                                 tzinfo=datetime.timezone.utc))


TAG = "2026-08-24"


def test_seiten_werden_je_bereich_gezaehlt():
    agg, _ = ar.aggregiere([objekt([
        {"art": "seite", "pfad": "/"},
        {"art": "seite", "pfad": "/vorlage/melle/2026-123"},
        {"art": "seite", "pfad": "/vorlage/melle/2026-124"},
    ])], tag=TAG)
    assert agg["seiten"] == {"explorer": 1, "vorlage": 2}
    assert agg["tag"] == TAG
    assert agg["v"] == 1


def test_nutzer_liste_ist_sortiert_und_dedupliziert():
    agg, _ = ar.aggregiere([
        objekt([{"art": "seite", "pfad": "/"}], nutzer="bbbb", batch="b1"),
        objekt([{"art": "seite", "pfad": "/"}], nutzer="aaaa", batch="b2"),
        objekt([{"art": "seite", "pfad": "/"}], nutzer="bbbb", batch="b3"),
    ], tag=TAG)
    assert agg["nutzer"] == ["aaaa", "bbbb"]


def test_dauer_wird_je_nutzer_summiert():
    agg, _ = ar.aggregiere([objekt([
        {"art": "dauer", "pfad": "/", "dauerMs": 1000},
        {"art": "dauer", "pfad": "/vorlage/melle/x", "dauerMs": 2500},
    ], nutzer="aaaa")], tag=TAG)
    assert agg["zeitMsJeNutzer"] == {"aaaa": 3500}


def test_riesensegment_wird_auf_60_minuten_gekappt():
    """Ein zugeklappter Laptop meldet beim Aufwachen Stunden am Stück.
    Gekappt UND sichtbar gezählt — stille Korrekturen sind vor der
    Chefredaktion nicht verteidigbar."""
    agg, _ = ar.aggregiere([objekt([
        {"art": "dauer", "pfad": "/", "dauerMs": 9 * 3600 * 1000},
        {"art": "dauer", "pfad": "/", "dauerMs": 1000},
    ], nutzer="aaaa")], tag=TAG)
    assert agg["zeitMsJeNutzer"]["aaaa"] == ar.SEGMENT_DECKEL_MS + 1000
    assert agg["verworfen"]["gekappteSegmente"] == 1


def test_gekappt_wird_nur_was_auch_in_die_zeit_eingeht():
    """`gekappteSegmente` ist die Zahl, mit der die Kappung vor der
    Chefredaktion offengelegt wird. Ein anonymes Segment landet nie in
    `zeitMsJeNutzer` — es mitzuzählen behauptete eine Korrektur, die gar nicht
    stattgefunden hat. Also erst zuordnen, dann kappen und zählen."""
    agg, _ = ar.aggregiere([objekt(
        [{"art": "dauer", "pfad": "/", "dauerMs": 9 * 3600 * 1000}], nutzer=None)],
        tag=TAG)
    assert agg["zeitMsJeNutzer"] == {}
    assert agg["verworfen"]["gekappteSegmente"] == 0


def test_doppelter_batch_zaehlt_einmal():
    """Gürtel zum Hosenträger des Objektnamens: kommt das Duplikat in einer
    anderen Sekunde an, liegen zwei Objekte im Bucket."""
    doppelt = objekt([{"art": "seite", "pfad": "/"}], batch="gleich")
    agg, _ = ar.aggregiere([doppelt, dict(doppelt)], tag=TAG)
    assert agg["seiten"] == {"explorer": 1}
    assert agg["verworfen"]["duplikate"] == 1


def test_batch_vom_vortag_zaehlt_nicht_erneut():
    """Über die Tagesgrenze geliefertes Duplikat (SPEC §4.4)."""
    agg, _ = ar.aggregiere([objekt([{"art": "seite", "pfad": "/"}], batch="gestern")],
                           tag=TAG, bekannte_batches={"gestern"})
    assert agg["seiten"] == {}
    assert agg["verworfen"]["duplikate"] == 1


def test_ausgeschlossene_pseudonyme_fliegen_raus():
    """Eigen-Traffic (SPEC §5.5). Sichtbar verworfen, nicht still gelöscht."""
    agg, profile = ar.aggregiere([
        objekt([{"art": "seite", "pfad": "/"}], nutzer="ich", batch="b1"),
        objekt([{"art": "seite", "pfad": "/"}], nutzer="andere", batch="b2"),
    ], tag=TAG, ausschluss={"ich"})
    assert agg["nutzer"] == ["andere"]
    assert agg["verworfen"]["ausgeschlossen"] == 1
    assert "ich" not in profile


def test_kaputte_events_fallen_einzeln():
    agg, _ = ar.aggregiere([objekt([
        {"art": "seite", "pfad": "/"},
        "kein objekt",
        {"kein": "art"},
    ])], tag=TAG)
    assert agg["seiten"] == {"explorer": 1}
    assert agg["verworfen"]["kaputt"] == 2


def test_features_kommunen_und_dokumente():
    agg, _ = ar.aggregiere([objekt([
        {"art": "feature", "name": "pdf_opened",
         "detail": {"dokument": "melle/vorlagen/x/00_vorlage.pdf",
                    "weg": "inline", "kommune": "melle"}},
        {"art": "seite", "pfad": "/vorlage/lkos/2026-1"},
    ])], tag=TAG)
    assert agg["features"] == {"pdf_opened": 1}
    assert agg["topDokumente"] == [{"id": "melle/vorlagen/x/00_vorlage.pdf", "n": 1}]
    assert agg["topKommunen"] == [{"slug": "lkos", "n": 1}, {"slug": "melle", "n": 1}]


def test_top_dokumente_sind_gedeckelt():
    events = [{"art": "feature", "name": "pdf_opened",
               "detail": {"dokument": f"melle/vorlagen/{i:03d}/00_vorlage.pdf"}}
              for i in range(30)]
    agg, _ = ar.aggregiere([objekt(events)], tag=TAG)
    assert len(agg["topDokumente"]) == ar.TOP_DOKUMENTE


def test_archivtiefe_joint_gegen_die_datumskarte():
    karte = {"melle/vorlagen/alt/00_vorlage.pdf": "2019-01-01",
             "melle/vorlagen/neu/00_vorlage.pdf": "2026-08-23"}
    agg, _ = ar.aggregiere([objekt([
        {"art": "feature", "name": "pdf_opened",
         "detail": {"dokument": "melle/vorlagen/alt/00_vorlage.pdf"}},
        {"art": "feature", "name": "pdf_opened",
         "detail": {"dokument": "melle/vorlagen/neu/00_vorlage.pdf"}},
        {"art": "feature", "name": "pdf_opened",
         "detail": {"dokument": "melle/vorlagen/fremd/00_vorlage.pdf"}},
    ])], tag=TAG, karte=karte)
    assert agg["archivTiefe"]["mehr_als_1j"] == 1
    assert agg["archivTiefe"]["u7t"] == 1
    assert agg["archivTiefe"]["unbekannt"] == 1


def test_suchen_kommen_nur_vom_suchdienst():
    """Eine Quelle je Zahl (SPEC §7): der Client zählt Suchen nicht mit."""
    agg, _ = ar.aggregiere([
        objekt([{"art": "feature", "name": "search_performed", "detail": {"treffer": 12}}],
               quelle="search", batch="b1"),
        objekt([{"art": "feature", "name": "filter_used"}], quelle="web", batch="b2"),
    ], tag=TAG)
    assert agg["suchen"] == 1
    assert agg["features"]["search_performed"] == 1


def test_mailklicks_je_aussendung():
    agg, _ = ar.aggregiere([objekt([
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "20260824-a1b2", "zielart": "pdf"}},
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "20260824-a1b2"}},
    ], quelle="mail")], tag=TAG)
    assert agg["klicksMail"] == {"gesamt": 2, "jeMail": {"20260824-a1b2": 2},
                                 "jeArt": {"thema": 0, "person": 0, "gremium": 0,
                                           "storyalarm": 0, "unbekannt": 2}}


def test_mailklicks_je_abo_art():
    """Klicks aus Tokens vor der Aufteilung tragen keine Art: sie stehen als
    `unbekannt` da, statt einer Art zugeschlagen zu werden."""
    agg, _ = ar.aggregiere([objekt([
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "m1", "abo_art": "thema"}},
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "m2", "abo_art": "person"}},
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "m2", "abo_art": "person"}},
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "m3", "abo_art": "quatsch"}},
        {"art": "feature", "name": "abo_klick", "detail": {"mail": "m4", "abo_art": "gremium"}},
    ], quelle="mail")], tag=TAG)
    assert agg["klicksMail"]["jeArt"] == {"thema": 1, "person": 2, "gremium": 1,
                                          "storyalarm": 0, "unbekannt": 1}


def test_versand_wird_aufsummiert():
    agg, _ = ar.aggregiere([objekt(
        [{"art": "versand", "detail": {"mails": 12, "empfaenger": 5, "dokumente": 19}}],
        quelle="abo-lauf", nutzer=None)], tag=TAG)
    assert agg["versand"] == {"mails": 12, "empfaenger": 5, "dokumente": 19,
                              "mails_thema": 0, "mails_person": 0,
                              "empfaenger_thema": 0, "empfaenger_person": 0,
                              "dokumente_thema": 0, "dokumente_person": 0,
                              "mails_gremium": 0, "empfaenger_gremium": 0,
                              "dokumente_gremium": 0, "mails_storyalarm": 0,
                              "empfaenger_storyalarm": 0, "dokumente_storyalarm": 0}


def test_versand_je_abo_art_wird_aufsummiert():
    agg, _ = ar.aggregiere([objekt(
        [{"art": "versand", "detail": {"mails": 3, "empfaenger": 2, "dokumente": 7,
                                        "mails_thema": 1, "mails_person": 2,
                                        "empfaenger_thema": 1, "empfaenger_person": 2,
                                        "dokumente_thema": 4, "dokumente_person": 3}},
         {"art": "versand", "detail": {"mails": 1, "empfaenger": 1, "dokumente": 1,
                                        "mails_thema": 1, "empfaenger_thema": 1,
                                        "dokumente_thema": 1}}],
        quelle="abo-lauf", nutzer=None)], tag=TAG)
    v = agg["versand"]
    assert (v["mails_thema"], v["mails_person"]) == (2, 2)
    assert (v["empfaenger_thema"], v["empfaenger_person"]) == (2, 2)
    assert (v["dokumente_thema"], v["dokumente_person"]) == (5, 3)


def test_versand_des_gremien_laufs_zaehlt_als_eigene_art():
    """Der Gremien-Lauf schreibt sein eigenes `versand`-Objekt; die Summen
    wachsen über beide Läufe, die Art-Felder bleiben getrennt."""
    agg, _ = ar.aggregiere([
        objekt([{"art": "versand", "detail": {"mails": 2, "empfaenger": 2, "dokumente": 5,
                                               "mails_thema": 2}}],
               quelle="abo-lauf", nutzer=None),
        objekt([{"art": "versand", "detail": {"mails": 3, "empfaenger": 2, "dokumente": 9,
                                               "mails_gremium": 3, "empfaenger_gremium": 2,
                                               "dokumente_gremium": 9}}],
               quelle="gremien-abo-lauf", nutzer=None, batch="b2"),
    ], tag=TAG)
    v = agg["versand"]
    assert (v["mails"], v["mails_thema"], v["mails_gremium"]) == (5, 2, 3)
    assert (v["empfaenger_gremium"], v["dokumente_gremium"]) == (2, 9)


def test_klick_arten_folgen_den_abo_arten():
    """Eine neue Abo-Art braucht keinen zweiten Eintrag im Klick-Zähler."""
    assert set(ar._leeres_aggregat(TAG)["klicksMail"]["jeArt"]) == {
        *ar.ABO_ARTEN, "unbekannt"}


def test_logins_werden_gezaehlt():
    agg, _ = ar.aggregiere([objekt([{"art": "feature", "name": "login"}])], tag=TAG)
    assert agg["logins"] == 1


def test_profil_traegt_die_tageswerte():
    agg, profile = ar.aggregiere([objekt([
        {"art": "dauer", "pfad": "/", "dauerMs": 11 * 60 * 1000},
        {"art": "feature", "name": "pdf_opened", "detail": {"dokument": "a/b.pdf"}},
        {"art": "feature", "name": "search_performed"},
    ], nutzer="aaaa", quelle="web")], tag=TAG)
    tages = profile["aaaa"]
    assert tages["zeitMs"] == 11 * 60 * 1000
    assert tages["events"] == 3
    assert tages["pdf"] == 1
    assert tages["arbeit"] is True


def test_arbeit_ist_die_aktion_haelfte_der_funnel_regel():
    """`arbeit` beantwortet NUR „gab es an diesem Tag eine Aktion" (SPEC §12.1).

    Die Zehn-Minuten-Schwelle gehört bewusst nicht hierher: sie zählt über den
    ganzen ausgewählten Zeitraum, nicht je Tag (fünf Minuten am Montag plus
    sechs am Dienstag sind gearbeitet), und sie steht als EINE Konstante im
    Leser (`frontend/lib/analytics/kennzahlen.ts`). Der Tag trägt deshalb die
    Aktion, der Leser die Zeit."""
    _, nur_zeit = ar.aggregiere([objekt(
        [{"art": "dauer", "pfad": "/", "dauerMs": 20 * 60 * 1000}], nutzer="aaaa")], tag=TAG)
    assert nur_zeit["aaaa"]["arbeit"] is False
    _, mit_aktion = ar.aggregiere([objekt(
        [{"art": "feature", "name": "pdf_opened"}], nutzer="aaaa")], tag=TAG)
    assert mit_aktion["aaaa"]["arbeit"] is True


def test_profil_traegt_die_feature_namen_des_tages():
    """Damit der Leser das Registry-Flag `arbeit: true` exakt anwenden kann,
    ohne dass dieser Job die Registry kennt (label-agnostisch, SPEC §8.1)."""
    _, profile = ar.aggregiere([objekt(
        [{"art": "feature", "name": "pdf_opened"},
         {"art": "feature", "name": "login"}], nutzer="aaaa")], tag=TAG)
    assert profile["aaaa"]["features"] == {"pdf_opened": 1, "login": 1}


def test_anonyme_objekte_zaehlen_mit_aber_ohne_profil():
    """Eine Suche ohne gültige Kennung zählt anonym weiter (SPEC §7)."""
    agg, profile = ar.aggregiere([objekt(
        [{"art": "feature", "name": "search_performed"}], nutzer=None, quelle="search")],
        tag=TAG)
    assert agg["suchen"] == 1
    assert agg["nutzer"] == []
    assert profile == {}


# ---------------------------------------------------------------------------
# Batch-Ids, Protokoll, Bestand, Profile (SPEC §8.3, §8.4, §12.1)
# ---------------------------------------------------------------------------
def test_batch_ids_kommen_aus_den_objektnamen():
    """Für den Vortags-Dedupe genügt das LISTING: die Batch-Id steht im
    Objektnamen. Ein Download je Vortags-Objekt wäre reine Verschwendung."""
    assert ar.batch_ids_aus_namen([
        "analytics/journal/2026-08-23/111530-8f41abcd.json",
        "analytics/journal/2026-08-23/235959-deadbeef.json",
        "analytics/journal/2026-08-23/kaputt",
    ]) == {"8f41abcd", "deadbeef"}


def test_protokoll_zaehlt_nur_die_abo_arten():
    """Die Abo-Anlagen des Recherche-Outputs (SPEC §12.1) stehen im
    Klartext-Protokoll, nicht im Journal."""
    assert ar.protokoll_zaehlung([
        {"art": "abo_angelegt"}, {"art": "abo_angelegt"},
        {"art": "person_abo_angelegt"}, {"art": "abo_geloescht"},
        {"art": "vorschau"}, "kaputt",
    ]) == {"abo_angelegt": 2, "person_abo_angelegt": 1, "abo_geloescht": 1}


def test_bestand_snapshot_rechnet_pseudonyme():
    """Der Funnel-Schritt „abonniert" joint über Pseudonyme, nie über Adressen."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"email": "A@redaktion.example", "typ": "person"},
        {"email": "a@redaktion.example", "aktiv": True},
        {"email": "b@redaktion.example", "aktiv": False},
        {"email": "beispiel@redaktion.example", "beispiel": True},
    ], tag=TAG, secret=secret)
    assert schnapp["tag"] == TAG
    assert schnapp["themenAbos"] == 2
    assert schnapp["personenAbos"] == 1
    assert schnapp["aktiveAbos"] == 2
    assert schnapp["nutzerMitAbo"] == sorted({ap.pseudonym("a@redaktion.example", secret),
                                              ap.pseudonym("b@redaktion.example", secret)})
    assert schnapp["nutzerMitThemenAbo"] == sorted({ap.pseudonym("a@redaktion.example", secret),
                                                    ap.pseudonym("b@redaktion.example", secret)})
    assert schnapp["nutzerMitPersonenAbo"] == [ap.pseudonym("a@redaktion.example", secret)]


def test_bestand_snapshot_zaehlt_gremien_und_sitzungs_abos_nicht_als_themen():
    """Gremien- und Sitzungs-Abos sind eine eigene Art: als Thema gezählt,
    blähten sie „Themen-Abos" auf, ohne dass jemand ein Thema angelegt hat."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"email": "a@redaktion.example", "typ": "gremium", "titel": "Rat der Stadt Melle"},
        {"email": "a@redaktion.example", "typ": "sitzung", "titel": "Schulausschuss"},
        {"email": "b@redaktion.example"},
    ], tag=TAG, secret=secret)
    assert schnapp["themenAbos"] == 1
    assert schnapp["gremienAbos"] == 2
    assert schnapp["nutzerMitGremienAbo"] == [ap.pseudonym("a@redaktion.example", secret)]
    assert {a["art"] for a in schnapp["abos"]} == {"thema", "gremium"}


def test_bestand_snapshot_fuehrt_gremien_abos_mit_typ_takt_und_gremium():
    """Gremien-Abos tragen `takt` statt `rhythmus`; ohne Rückfall stünde in
    PostHog bei jedem Gremien-Abo „kein Rhythmus". Typ, Gremium und Kommune
    beantworten, WELCHE Gremien und Sitzungen verfolgt werden."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"id": "g1", "email": "a@redaktion.example", "typ": "gremium", "titel": "Bauausschuss",
         "takt": "taeglich", "aktiv": True,
         "gremium": {"slug": "melle", "stadt": "Melle", "id": "melle:gr-3",
                     "name": "Bauausschuss", "kommune": None}},
        {"id": "s1", "email": "a@redaktion.example", "typ": "sitzung", "titel": "Schulausschuss",
         "takt": "sofort", "rhythmus": "woechentlich", "gremium": None},
    ], tag=TAG, secret=secret)
    g1, s1 = schnapp["abos"]
    assert (g1["typ"], g1["rhythmus"], g1["gremium_name"], g1["kommune"]) == (
        "gremium", "taeglich", "Bauausschuss", "melle")
    # Additiv: ein vorhandener Rhythmus gewinnt, ein fehlendes Gremium bleibt weg.
    assert (s1["typ"], s1["rhythmus"]) == ("sitzung", "woechentlich")
    assert "gremium_name" not in s1 and "kommune" not in s1


def test_bestand_snapshot_fuehrt_die_abos_einzeln():
    """Welche Themen und Mandatsträger abonniert sind (Florian, 2026-09-25):
    je Abo Pseudonym, Art und Titel — nie die Adresse, nie die Regel."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"id": "t1", "email": "a@redaktion.example", "titel": "Windkraft", "aktiv": True,
         "rhythmus": "taeglich", "satz": "Was tut sich bei Windkraft?",
         "regel": {"any_of": [["wind"]]}},
        {"id": "p1", "email": "a@redaktion.example", "typ": "person", "titel": "Gesa Tiedemann",
         "person_id": "oparla:42", "kommunen": ["Musterstadt"], "aktiv": False},
        {"id": "x", "email": "beispiel@redaktion.example", "titel": "Beispiel", "beispiel": True},
    ], tag=TAG, secret=secret)
    p = ap.pseudonym("a@redaktion.example", secret)
    assert schnapp["abos"] == [
        {"id": "p1", "pseudonym": p, "art": "person", "titel": "Gesa Tiedemann",
         "aktiv": False, "rhythmus": None, "person_id": "oparla:42",
         "kommunen": ["Musterstadt"]},
        {"id": "t1", "pseudonym": p, "art": "thema", "titel": "Windkraft",
         "aktiv": True, "rhythmus": "taeglich"},
    ]
    assert "a@redaktion.example" not in json.dumps(schnapp)
    assert "Was tut sich" not in json.dumps(schnapp)


def test_bestand_snapshot_ohne_secret_fuehrt_keine_abos():
    """Ohne Pseudonym gäbe es niemanden, dem das Abo zuzuordnen wäre."""
    assert ar.bestand_snapshot([{"id": "t1", "email": "a@redaktion.example", "titel": "X"}],
                               tag=TAG, secret="")["abos"] == []


def test_bestand_snapshot_ohne_secret_nennt_keine_adressen():
    """Fail-open ohne Klartext-Rückfall — dieselbe Regel wie überall (SPEC §6.3)."""
    schnapp = ar.bestand_snapshot([{"email": "a@redaktion.example"}], tag=TAG, secret="")
    assert schnapp["nutzerMitAbo"] == []
    assert "a@redaktion.example" not in json.dumps(schnapp)


def test_bestand_snapshot_laesst_eigen_traffic_weg():
    """Eigen-Traffic zaehlt auch im Bestand nicht: die Karte „Aktive Abos" steht
    auf /statistik neben den Nutzungszahlen und meint dieselbe Redaktion."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"email": "a@redaktion.example", "aktiv": True},
        {"email": "flo@redaktion.example", "aktiv": True, "typ": "person"},
    ], tag=TAG, secret=secret,
        ausschluss={ap.pseudonym("flo@redaktion.example", secret)})
    assert schnapp["themenAbos"] == 1
    assert schnapp["personenAbos"] == 0
    assert schnapp["aktiveAbos"] == 1
    assert schnapp["nutzerMitAbo"] == [ap.pseudonym("a@redaktion.example", secret)]


def test_bestand_snapshot_laesst_abnahme_identitaeten_weg():
    """Test-Identitäten (`abnahme-…@`) sind nie Nutzung — auch ohne
    Ausschlussliste. Hier liegt die Adresse vor, also greift das Muster."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"email": "a@redaktion.example", "aktiv": True},
        {"email": "abnahme-x@redaktion.example", "aktiv": True},
    ], tag=TAG, secret=secret)
    assert schnapp["themenAbos"] == 1
    assert schnapp["aktiveAbos"] == 1
    assert schnapp["nutzerMitAbo"] == [ap.pseudonym("a@redaktion.example", secret)]


def test_profil_haelt_eine_tagesmap():
    alt = {"v": 1, "pseudonym": "aaaa", "ersterTag": "2026-08-01",
           "letzterTag": "2026-08-01", "tage": {"2026-08-01": {"events": 3}}}
    neu = ar.profil_aktualisiert(alt, "aaaa", TAG, {"events": 7})
    assert neu["tage"][TAG] == {"events": 7}
    assert neu["ersterTag"] == "2026-08-01"
    assert neu["letzterTag"] == TAG


def test_profil_ist_idempotent():
    """Ein doppelt verarbeiteter Tag darf das Profil nicht verändern — genau
    dafür ist es eine Map und keine fortgeschriebene Summe (SPEC §4.6)."""
    einmal = ar.profil_aktualisiert(None, "aaaa", TAG, {"events": 7})
    zweimal = ar.profil_aktualisiert(einmal, "aaaa", TAG, {"events": 7})
    assert einmal == zweimal
    assert einmal["ersterTag"] == TAG


# ---------------------------------------------------------------------------
# Tages-Auswahl (SPEC §8.1)
# ---------------------------------------------------------------------------
def test_tage_holt_die_luecke_nach():
    assert ar.tage_zum_verarbeiten({"letzterTag": "2026-08-20"}, "2026-08-24") == \
        ["2026-08-21", "2026-08-22", "2026-08-23", "2026-08-24"]


def test_tage_ohne_stand_nur_gestern():
    """Kaltstart: ohne Marker gibt es keine untere Grenze. Einen ganzen Bucket
    rückwärts zu lesen wäre ein Backfill, kein Catch-up — der geht per
    `--von/--bis` und von Hand."""
    assert ar.tage_zum_verarbeiten({}, "2026-08-24") == ["2026-08-24"]


def test_tage_sind_gedeckelt():
    tage = ar.tage_zum_verarbeiten({"letzterTag": "2026-01-01"}, "2026-08-24")
    assert len(tage) == ar.MAX_NACHHOLTAGE
    assert tage[0] == "2026-01-02"   # die ÄLTESTEN zuerst, der Rest folgt morgen


def test_tage_leer_wenn_schon_verarbeitet():
    assert ar.tage_zum_verarbeiten({"letzterTag": "2026-08-24"}, "2026-08-24") == []


# ---------------------------------------------------------------------------
# Der Lauf (SPEC §8.3) — alle Außenkanten als Attrappe (Muster `abo_lauf.lauf`)
# ---------------------------------------------------------------------------
class FakeSpeicher:
    """Steht für den privaten Bucket UND die zwei öffentlichen Indexe."""

    def __init__(self, journal=None, abos=None, protokoll=None, karte=None,
                 stand_=None, wirft_bei=None):
        self._journal = journal or {}          # tag -> [objekt, ...]
        self._abos = abos or []
        self._protokoll = protokoll or {}      # tag -> [eintrag, ...]
        self._karte = karte or {}
        self._stand = stand_ or {}
        self._wirft_bei = wirft_bei
        self.geschrieben = []                  # [(key, objekt), ...] in Reihenfolge

    def stand(self):
        return dict(self._stand)

    def journal_namen(self, tag):
        return [f"analytics/journal/{tag}/090000-{o['batch']}.json"
                for o in self._journal.get(tag, [])]

    def journal_objekte(self, tag):
        if tag == self._wirft_bei:
            raise RuntimeError("GCS ist gerade schlecht gelaunt")
        return list(self._journal.get(tag, []))

    def protokoll_eintraege(self, tag):
        return list(self._protokoll.get(tag, []))

    def abos(self):
        return list(self._abos)

    def datumskarte(self):
        return dict(self._karte)

    def profil(self, pseudonym):
        for key, obj in reversed(self.geschrieben):
            if key == f"analytics/nutzer/{pseudonym}.json":
                return obj
        return None

    def schreibe(self, key, obj):
        self.geschrieben.append((key, json.loads(json.dumps(obj))))

    def keys(self):
        return [k for k, _ in self.geschrieben]

    def objekt(self, key):
        for k, o in reversed(self.geschrieben):
            if k == key:
                return o
        return None


JETZT = datetime.datetime(2026, 8, 25, 4, 45, tzinfo=datetime.timezone.utc)


def test_lauf_schreibt_aggregat_profil_bestand_und_stand_zuletzt():
    sp = FakeSpeicher(
        journal={TAG: [objekt([{"art": "seite", "pfad": "/"}], nutzer="aaaa")]},
        abos=[{"email": "a@redaktion.example"}],
        stand_={"letzterTag": "2026-08-23"})
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim")
    assert bericht["tage"] == [TAG]
    assert sp.keys() == [
        f"analytics/rollup/tage/{TAG}.json",
        "analytics/nutzer/aaaa.json",
        f"analytics/rollup/bestand/{TAG}.json",
        "analytics/rollup/stand.json",
    ]
    assert sp.objekt("analytics/rollup/stand.json")["letzterTag"] == TAG


def test_erzwungener_lauf_schreibt_keinen_bestands_snapshot():
    """`--tag`/`--von/--bis` fahren einen ALTEN Tag nach — `speicher.abos()`
    liefert dabei aber immer den Bestand von HEUTE.

    Ihn unter dem Alt-Tag abzulegen überschriebe den echten Snapshot mit
    erfundener Historie: die Abo-Wachstumskurve und der Funnel-Schritt
    „abonniert" wären für den ganzen nachgefahrenen Zeitraum rückwirkend
    verfälscht, und das Original ist danach weg. Ein Re-Run ist ein
    ausdrücklich vorgesehener Betriebsfall (SPEC §8.4) und darf nichts
    kaputtmachen."""
    sp = FakeSpeicher(
        journal={"2026-08-01": [objekt([{"art": "seite", "pfad": "/"}], nutzer="aaaa")]},
        abos=[{"email": "a@redaktion.example"}, {"email": "b@redaktion.example"}])
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim", tage=["2026-08-01"])
    assert bericht["tage"] == ["2026-08-01"]
    assert [k for k in sp.keys() if k.startswith(ar.BESTAND_PREFIX)] == []
    # Im Bericht sichtbar, sonst sähe ein Re-Run wie ein vollständiger Lauf aus.
    assert bericht["bestand"] == "uebersprungen"


def test_normaler_lauf_schreibt_den_bestand_und_meldet_ihn():
    sp = FakeSpeicher(journal={TAG: [objekt([{"art": "seite", "pfad": "/"}])]},
                      abos=[{"email": "a@redaktion.example"}],
                      stand_={"letzterTag": "2026-08-23"})
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim")
    assert bericht["bestand"] == TAG
    assert sp.objekt(f"{ar.BESTAND_PREFIX}{TAG}.json")["themenAbos"] == 1


def test_lauf_haengt_die_abo_ereignisse_aus_dem_protokoll_an():
    sp = FakeSpeicher(journal={TAG: [objekt([{"art": "seite", "pfad": "/"}])]},
                      protokoll={TAG: [{"art": "abo_angelegt"}, {"art": "vorschau"}]},
                      stand_={"letzterTag": "2026-08-23"})
    ar.lauf(sp, jetzt=JETZT, secret="geheim")
    agg = sp.objekt(f"analytics/rollup/tage/{TAG}.json")
    assert agg["aboEreignisse"] == {"abo_angelegt": 1}
    # …und zusätzlich in derselben Feature-Karte, aus der der Leser den
    # Recherche-Output summiert (SPEC §12.1, `kennzahlen.FEATURE_ABO_ANGELEGT`).
    assert agg["features"]["abo_angelegt"] == 1


def test_lauf_verwirft_ausgeschlossene_adressen():
    """Der Rollup rechnet die Ausschlussliste in Pseudonyme um — nur er sieht
    auch die Ereignisse, die ohne Vercel-Session entstehen (SPEC §5.5)."""
    ich = ap.pseudonym("flo@redaktion.example", "geheim")
    sp = FakeSpeicher(journal={TAG: [
        objekt([{"art": "seite", "pfad": "/"}], nutzer=ich, batch="b1"),
        objekt([{"art": "seite", "pfad": "/"}], nutzer="andere", batch="b2"),
    ]}, stand_={"letzterTag": "2026-08-23"})
    ar.lauf(sp, jetzt=JETZT, secret="geheim", ausschluss_emails=[" FLO@redaktion.example "])
    agg = sp.objekt(f"analytics/rollup/tage/{TAG}.json")
    assert agg["nutzer"] == ["andere"]
    assert agg["verworfen"]["ausgeschlossen"] == 1
    assert f"analytics/nutzer/{ich}.json" not in sp.keys()


def test_lauf_verwirft_das_abnahme_konto_auch_ohne_env_liste(monkeypatch):
    """Das Abnahme-Konto (`frontend/scripts/abnahme-cookie.mjs`) ist nie
    Nutzung — auch wenn `ANALYTICS_AUSSCHLUSS_EMAILS` leer ist. Gerechnet wie
    in `main`: Adressen aus `ausschluss_aus_env()`."""
    monkeypatch.setitem(ar.s3util._ENV, "ANALYTICS_AUSSCHLUSS_EMAILS", "")
    test = ap.pseudonym("abnahme-claude@redaktion.example", "geheim")
    sp = FakeSpeicher(journal={TAG: [
        objekt([{"art": "seite", "pfad": "/"}], nutzer=test, batch="b1"),
        objekt([{"art": "seite", "pfad": "/"}], nutzer="andere", batch="b2"),
    ]}, stand_={"letzterTag": "2026-08-23"})
    ar.lauf(sp, jetzt=JETZT, secret="geheim", ausschluss_emails=ar.ausschluss_aus_env())
    agg = sp.objekt(f"analytics/rollup/tage/{TAG}.json")
    assert agg["nutzer"] == ["andere"]
    assert agg["verworfen"]["ausgeschlossen"] == 1
    assert f"analytics/nutzer/{test}.json" not in sp.keys()


def test_lauf_laesst_eigene_abos_aus_dem_bestand():
    """Die Liste greift auch auf den Bestands-Snapshot durch — sonst stuende die
    eigene Testerei in der Karte „Aktive Abos"."""
    sp = FakeSpeicher(journal={TAG: []}, stand_={"letzterTag": "2026-08-23"},
                      abos=[{"email": "a@redaktion.example", "aktiv": True},
                            {"email": "flo@redaktion.example", "aktiv": True}])
    ar.lauf(sp, jetzt=JETZT, secret="geheim", ausschluss_emails=["flo@redaktion.example"])
    schnapp = sp.objekt(f"analytics/rollup/bestand/{TAG}.json")
    assert schnapp["aktiveAbos"] == 1
    assert schnapp["nutzerMitAbo"] == [ap.pseudonym("a@redaktion.example", "geheim")]


def test_lauf_dedupt_gegen_den_vortag():
    sp = FakeSpeicher(journal={
        "2026-08-23": [objekt([{"art": "seite", "pfad": "/"}], batch="wandert")],
        TAG: [objekt([{"art": "seite", "pfad": "/"}], batch="wandert")],
    }, stand_={"letzterTag": "2026-08-23"})
    ar.lauf(sp, jetzt=JETZT, secret="geheim")
    agg = sp.objekt(f"analytics/rollup/tage/{TAG}.json")
    assert agg["verworfen"]["duplikate"] == 1
    assert agg["seiten"] == {}


def test_lauf_ist_idempotent():
    """Derselbe Tag zweimal verarbeitet ergibt dasselbe Profil (SPEC §4.6)."""
    def einmal():
        sp = FakeSpeicher(journal={TAG: [objekt(
            [{"art": "dauer", "pfad": "/", "dauerMs": 1000},
             {"art": "feature", "name": "pdf_opened"}], nutzer="aaaa")]},
            stand_={"letzterTag": "2026-08-23"})
        ar.lauf(sp, jetzt=JETZT, secret="geheim")
        return sp.objekt("analytics/nutzer/aaaa.json")
    assert einmal() == einmal()


def test_dry_run_schreibt_nichts():
    sp = FakeSpeicher(journal={TAG: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-08-23"})
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim", dry_run=True)
    assert sp.keys() == []
    assert bericht["tage"] == [TAG]


def test_gescheiterter_tag_haelt_den_stand_zurueck():
    """Sonst wäre der Tag für immer übersprungen — der Marker ist das einzige
    Gedächtnis des Jobs."""
    sp = FakeSpeicher(journal={"2026-08-23": [], TAG: []},
                      stand_={"letzterTag": "2026-08-22"},
                      wirft_bei="2026-08-23")
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim")
    assert bericht["fehler"]
    assert sp.objekt("analytics/rollup/stand.json") is None
    assert bericht["gesund"] is False


def test_deadman_haengt_am_juengsten_werktag():
    """Ein stiller Totalausfall des Clients sieht wie ein sauberer Lauf aus —
    außer man misst die Ereignisse (SPEC §8.5)."""
    sp = FakeSpeicher(journal={"2026-08-21": [], "2026-08-22": [], "2026-08-23": []},
                      stand_={"letzterTag": "2026-08-20"})
    # gestern = 2026-08-23 (Sonntag); jüngster Werktag im Lauf ist Freitag, der 21.
    bericht = ar.lauf(sp, jetzt=datetime.datetime(2026, 8, 24, 4, 45,
                                                  tzinfo=datetime.timezone.utc),
                      secret="geheim")
    assert bericht["letzterWerktag"] == "2026-08-21"
    assert bericht["gesund"] is False


def test_fehlendes_pseudonym_secret_faellt_dem_deadman_auf():
    """Der Ausfall, den die Event-Zahl allein nie sieht (SPEC §8.5): ohne
    `ANALYTICS_PSEUDONYM_SECRET` auf Vercel schreibt `/api/nutzung` jeden Batch
    mit `nutzer: null` weiter. Es kommen also Events an, aber kein einziges
    Pseudonym — und WAU, DAU, Funnel und Arbeitszeit stehen wochenlang
    unbemerkt auf 0."""
    sp = FakeSpeicher(journal={TAG: [
        objekt([{"art": "seite", "pfad": "/"}], nutzer=None, batch="b1"),
        objekt([{"art": "feature", "name": "pdf_opened"}], nutzer=None, batch="b2"),
    ]}, stand_={"letzterTag": "2026-08-23"})
    bericht = ar.lauf(sp, jetzt=JETZT, secret="geheim")
    assert bericht["events"] == 2
    assert bericht["gesund"] is False


def test_wochenende_ohne_ereignisse_alarmiert_nicht():
    sp = FakeSpeicher(journal={"2026-08-23": []}, stand_={"letzterTag": "2026-08-22"})
    bericht = ar.lauf(sp, jetzt=datetime.datetime(2026, 8, 24, 4, 45,
                                                  tzinfo=datetime.timezone.utc),
                      secret="geheim")
    assert bericht["gesund"] is True


# ---------------------------------------------------------------------------
# Deadman-Verdrahtung und CLI
# ---------------------------------------------------------------------------
def test_deadman_pingt_nur_bei_gesundem_lauf(monkeypatch):
    """Kein /fail-Ping (Projektregel): bei einem kranken Lauf bleibt der
    Erfolgs-Ping schlicht aus, und die Grace-Zeit tut den Rest."""
    gepingt = []
    monkeypatch.setattr(ar.hc, "ping_success", lambda slug: gepingt.append(slug))
    ar.deadman({"gesund": False})
    assert gepingt == []
    ar.deadman({"gesund": True})
    assert gepingt == [ar.DEADMAN_SLUG]


def test_ausschluss_liste_wird_zerlegt():
    # Das Abnahme-Konto hängt immer hinten an (`ap.TESTKONTEN`).
    assert ar.ausschluss_aus_env(" a@redaktion.example , b@redaktion.example ,, ") == \
        ["a@redaktion.example", "b@redaktion.example", "abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]


def test_spanne_ist_inklusiv():
    assert ar._spanne("2026-08-23", "2026-08-25") == \
        ["2026-08-23", "2026-08-24", "2026-08-25"]


def test_kein_klartext_in_den_ausgaben():
    """Die Ausgaben des Rollups dürfen NIRGENDS eine Adresse tragen — sie sind
    die Grundlage der Position gegenüber einem Betriebsrat (SPEC §15)."""
    sp = FakeSpeicher(journal={TAG: [objekt(
        [{"art": "seite", "pfad": "/"}], nutzer=ap.pseudonym("a@redaktion.example", "geheim"))]},
        abos=[{"email": "a@redaktion.example"}], stand_={"letzterTag": "2026-08-23"})
    ar.lauf(sp, jetzt=JETZT, secret="geheim")
    assert "redaktion.example" not in json.dumps(sp.geschrieben)


def test_portale_zahl_zaehlt_ris_slugs():
    """Zwilling von `zaehlePortale` (frontend/lib/kommunen-zahl.ts): der Nenner
    von „X von N Portalen angesehen"."""
    assert ar.portale_zahl([{"slug": "melle"}, {"slug": "melle"}, {"slug": "belm"},
                            {"slug": ""}, {}, "kaputt"]) == 2


def test_storyalarm_ist_eine_eigene_abo_art_in_bestand_versand_und_klicks():
    """Ohne eigene Art liefe ein Storyalarm-Abo als „Thema" (kein `typ`-Fall)
    und blähte die Themen-Abos auf."""
    secret = "geheim"
    schnapp = ar.bestand_snapshot([
        {"id": "s1", "email": "a@redaktion.example", "typ": "storyalarm", "titel": "Storyalarm",
         "aktiv": True, "gebiete": ["osnabrueck", "emsland"],
         "kategorien": ["geld", "personen"], "nur_stark": True,
         "takt": {"art": "woche", "wochentag": 1, "stunde": 8},
         "zustellung": {"geliefert": {"f-1": "x"}}},
        {"email": "b@redaktion.example"},
    ], tag=TAG, secret=secret)
    assert schnapp["themenAbos"] == 1 and schnapp["storyalarmAbos"] == 1
    assert schnapp["nutzerMitStoryalarmAbo"] == [ap.pseudonym("a@redaktion.example", secret)]
    s1 = next(a for a in schnapp["abos"] if a["id"] == "s1")
    assert s1["art"] == "storyalarm" and s1["rhythmus"] == "woche"
    assert s1["gebiete"] == ["osnabrueck", "emsland"]
    assert s1["kategorien"] == ["geld", "personen"] and s1["nur_stark"] is True
    assert "zustellung" not in s1
    agg, _ = ar.aggregiere([
        objekt([{"art": "versand", "detail": {"mails": 2, "empfaenger": 2, "dokumente": 3,
                                               "mails_storyalarm": 2,
                                               "empfaenger_storyalarm": 2,
                                               "dokumente_storyalarm": 3}}],
               quelle="storyalarm-abo-lauf", nutzer=None),
        objekt([{"art": "feature", "name": "abo_klick",
                 "detail": {"mail": "m1", "abo_art": "storyalarm"}}], quelle="mail",
               batch="b2"),
    ], tag=TAG)
    assert agg["versand"]["mails_storyalarm"] == 2
    assert agg["klicksMail"]["jeArt"]["storyalarm"] == 1
