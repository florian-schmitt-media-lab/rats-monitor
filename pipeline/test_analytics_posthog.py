"""Tests für `analytics_posthog` — die nächtliche Weiterleitung des Journals an PostHog.

Drei Prüfstellen (mit Florian abgestimmt, 2026-09-23):
1. die Umsetzung Journal-Objekt -> PostHog-Ereignisse (rein, ohne Netz),
2. der Sender gegen eine gefälschte HTTP-Schnittstelle,
3. der Lauf mit Speicher- und Sender-Attrappe (Marker, Probelauf, Bremse, Deadman).
"""
import json
import uuid

import analytics_posthog as aph

BASIS = "https://ratsmonitor.example"
PSEUDO = "aaaaaaaaaaaaaaaa"


def objekt(events, *, nutzer=PSEUDO, quelle="web", batch="b1",
           empfangen="2026-09-22T06:39:36Z"):
    return {"v": 1, "batch": batch, "empfangen": empfangen, "quelle": quelle,
            "nutzer": nutzer, "events": events}


def umsetzen(obj, **kw):
    kw.setdefault("tag", "2026-09-22")
    kw.setdefault("basis_url", BASIS)
    return aph.ereignisse_aus_objekt(obj, **kw)


# ---------------------------------------------------------------------------
# 1. Journal -> PostHog
# ---------------------------------------------------------------------------
def test_seitenaufruf_wird_pageview_des_pseudonyms():
    [ev] = umsetzen(objekt([{"art": "seite", "zeit": "2026-09-22T06:39:35Z",
                             "pfad": "/vorlage/melle/2026-123"}]))
    assert ev["event"] == "$pageview"
    assert ev["distinct_id"] == PSEUDO
    p = ev["properties"]
    assert p["$current_url"] == "https://ratsmonitor.example/vorlage/melle/2026-123"
    assert p["$pathname"] == "/vorlage/melle/2026-123"
    assert p["bereich"] == "vorlage"
    assert p["kommune"] == "melle"


def test_wiederholung_liefert_dieselbe_uuid_und_denselben_zeitstempel():
    """PostHog dedupliziert über uuid + Zeitstempel + Name + distinct_id. Nur
    wenn ein zweiter Lauf über denselben Tag exakt dieselben Werte erzeugt,
    zählt eine Wiederholung (Re-Run, Backfill-Überlappung) nicht doppelt."""
    obj = objekt([{"art": "seite", "pfad": "/"}, {"art": "seite", "pfad": "/themen"}])
    erster, zweiter = umsetzen(obj), umsetzen(obj)
    assert [e["uuid"] for e in erster] == [e["uuid"] for e in zweiter]
    assert erster[0]["uuid"] != erster[1]["uuid"]
    uuid.UUID(erster[0]["uuid"])  # gültige UUID


def test_zeitstempel_ist_die_empfangszeit_mit_millisekunden_versatz():
    """Server-Empfangszeit ist die Wahrheit (SPEC §4); der Versatz je Position
    hält die Reihenfolge innerhalb eines Batches für die Pfad-Analyse."""
    obj = objekt([{"art": "seite", "pfad": "/", "zeit": "2020-01-01T00:00:00Z"},
                  {"art": "seite", "pfad": "/themen"}],
                 empfangen="2026-09-22T06:39:36Z")
    a, b = umsetzen(obj)
    assert a["timestamp"] == "2026-09-22T06:39:36.000Z"
    assert b["timestamp"] == "2026-09-22T06:39:36.001Z"
    assert a["properties"]["client_zeit"] == "2020-01-01T00:00:00Z"


def test_feature_heisst_wie_im_journal_und_traegt_sein_detail():
    [ev] = umsetzen(objekt([{"art": "feature", "name": "pdf_opened", "pfad": "/",
                             "detail": {"weg": "inline", "kommune": "bramsche",
                                        "dokument": "https://storage.googleapis.com/b/bramsche/x.pdf"}}]))
    assert ev["event"] == "pdf_opened"
    p = ev["properties"]
    assert p["weg"] == "inline"
    assert p["kommune"] == "bramsche"
    assert p["dokument"] == "bramsche/x.pdf"


def test_dokument_ereignis_traegt_sein_archiv_fach():
    """Die Archiv-Tiefe von /statistik: wie alt ist, was geöffnet wird. Der
    Rollup rechnet sie aus der Datumskarte; der Export stempelt dasselbe Fach."""
    karte = {"bramsche/x.pdf": "2025-01-10", "melle/neu.pdf": "2026-09-20"}
    alt, neu, fremd = umsetzen(objekt([
        {"art": "feature", "name": "pdf_opened", "pfad": "/",
         "detail": {"dokument": "https://storage.googleapis.com/b/bramsche/x.pdf"}},
        {"art": "feature", "name": "pdf_opened", "pfad": "/",
         "detail": {"dokument": "https://storage.googleapis.com/b/melle/neu.pdf"}},
        {"art": "feature", "name": "pdf_opened", "pfad": "/",
         "detail": {"dokument": "https://storage.googleapis.com/b/weg/y.pdf"}},
    ]), karte=karte)
    assert (alt["properties"]["archiv_fach"], alt["properties"]["dokument_datum"]) == (
        "mehr_als_1j", "2025-01-10")
    assert neu["properties"]["archiv_fach"] == "u7t"
    # Unbekanntes Datum heißt unbekannt, nicht „neu".
    assert fremd["properties"]["archiv_fach"] == "unbekannt"
    assert "dokument_datum" not in fremd["properties"]


def test_feature_ereignis_sagt_ob_es_arbeit_ist():
    """Der Funnel-Schritt „gearbeitet" (Registry `arbeit`) als Property."""
    arbeit, keine = umsetzen(objekt([
        {"art": "feature", "name": "pdf_opened", "pfad": "/"},
        {"art": "feature", "name": "login", "pfad": "/"},
    ]))
    assert arbeit["properties"]["arbeit"] is True
    assert keine["properties"]["arbeit"] is False


def test_seitenaufruf_traegt_kein_arbeit_feld():
    [ev] = umsetzen(objekt([{"art": "seite", "pfad": "/explorer"}]))
    assert "arbeit" not in ev["properties"] and "archiv_fach" not in ev["properties"]


def test_freitext_verlaesst_das_haus_nie():
    """Doppelter Boden vor dem Drittverarbeiter: der Schreibweg lässt Freitext
    zwar schon nicht ins Journal (docs/analytics.md, Regel 5), aber ein
    künftiger Call-Site-Fehler soll nicht bis zu PostHog durchschlagen."""
    [ev] = umsetzen(objekt([{"art": "feature", "name": "search_performed",
                             "detail": {"q": "windpark", "begriff": "x", "email": "a@b.de",
                                        "treffer": 12}}]))
    p = ev["properties"]
    assert "q" not in p and "begriff" not in p and "email" not in p
    assert p["treffer"] == 12


def test_verweildauer_wird_gekappt_wie_im_rollup():
    """Dieselbe Kappung wie `/statistik`, sonst zeigten beide Auswertungen
    verschiedene Arbeitszeiten für denselben Tag."""
    kurz, lang = umsetzen(objekt([
        {"art": "dauer", "pfad": "/", "dauerMs": 30120},
        {"art": "dauer", "pfad": "/", "dauerMs": 5 * 60 * 60 * 1000}]))
    assert kurz["event"] == "verweildauer"
    assert kurz["properties"]["dauer_ms"] == 30120
    assert kurz["properties"]["gekappt"] is False
    assert lang["properties"]["dauer_ms"] == 60 * 60 * 1000
    assert lang["properties"]["gekappt"] is True


def test_objekt_ohne_pseudonym_legt_keine_person_an():
    """Der Versand-Lauf und anonyme Suchen tragen kein Pseudonym. Ohne
    `$process_person_profile: false` entstünde in PostHog eine Phantom-Person,
    die WAU und Retention verfälscht."""
    [ev] = umsetzen(objekt([{"art": "versand", "detail": {"mails": 3, "empfaenger": 2,
                                                          "dokumente": 7}}],
                           nutzer=None, quelle="abo-lauf"))
    assert ev["event"] == "versand"
    assert ev["distinct_id"] == "anonym:abo-lauf"
    assert ev["properties"]["$process_person_profile"] is False
    assert ev["properties"]["mails"] == 3


def test_jedes_ereignis_traegt_herkunft_und_keine_geoortung():
    """Ohne `$geoip_disable` bekäme jede Redakteurin den Standort des
    Google-Rechenzentrums, aus dem der Job sendet."""
    [ev] = umsetzen(objekt([{"art": "seite", "pfad": "/"}], quelle="search", batch="xyz"))
    p = ev["properties"]
    assert p["$geoip_disable"] is True
    assert p["quelle"] == "search"
    assert p["batch"] == "xyz"
    assert "$process_person_profile" not in p


def test_eigen_traffic_geht_nicht_an_posthog():
    """Die Ausschlussliste wird nicht vererbt (docs/analytics.md, Regel 6):
    jeder Ausgabeweg filtert selbst."""
    evs = umsetzen(objekt([{"art": "seite", "pfad": "/"}]), ausschluss={PSEUDO})
    assert evs == []


def test_kaputte_ereignisse_fallen_einzeln():
    evs = umsetzen(objekt(["quatsch", {"pfad": "/"}, {"art": "seite", "pfad": "/"}]))
    assert [e["event"] for e in evs] == ["$pageview"]


def test_abo_anlage_aus_dem_protokoll_mit_titel_satz_und_regel():
    """Der Funnel-Schritt „abonniert" steht im Protokoll des Abo-Dienstes. Seit
    2026-09-25 geht das Abo komplett mit (Florian: /statistik/protokoll wird
    abgeschaltet), nur Adresse und fremde Felder bleiben draußen."""
    eintraege = [
        {"id": "p1", "zeit": "2026-09-22T07:30:35Z", "art": "abo_angelegt",
         "pseudonym": PSEUDO, "abo_id": "t1", "titel": "Windpark Melle",
         "satz": "Was wird aus dem Windpark?", "regel": {"any_of": [["wind"]]},
         "rhythmus": "taeglich", "email": "a@redaktion.example"},
        {"id": "p3", "zeit": "2026-09-22T07:32:00Z", "art": "abo_geloescht",
         "pseudonym": None},
    ]
    [ev] = aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")
    assert ev["event"] == "abo_angelegt"
    assert ev["distinct_id"] == PSEUDO
    assert ev["timestamp"] == "2026-09-22T07:30:35.000Z"
    p = ev["properties"]
    assert (p["titel"], p["abo_id"], p["satz"], p["regel_begriffe"]) == (
        "Windpark Melle", "t1", "Was wird aus dem Windpark?", "wind")
    assert "a@redaktion.example" not in json.dumps(ev)
    assert ev["uuid"] == aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")[0]["uuid"]


def test_personen_abo_aus_dem_protokoll_mit_name_und_person():
    [ev] = aph.ereignisse_aus_protokoll([
        {"id": "p1", "zeit": "2026-09-22T07:30:35Z", "art": "person_abo_angelegt",
         "pseudonym": PSEUDO, "abo_id": "p9", "titel": "Gesa Tiedemann",
         "person_id": "oparla:42", "ausloeser": {"dokumente": True}}],
        tag="2026-09-22")
    p = ev["properties"]
    assert (p["titel"], p["person_id"], p["abo_id"]) == (
        "Gesa Tiedemann", "oparla:42", "p9")
    assert "ausloeser" not in p


def test_uebernommenes_abo_aus_dem_protokoll():
    """Ein von Kollegen übernommenes Thema ist auch ein Abo; ohne Export fehlte
    es im Funnel, stünde aber im Bestand."""
    [ev] = aph.ereignisse_aus_protokoll([
        {"id": "p1", "zeit": "2026-09-22T07:30:35Z", "art": "abo_uebernommen",
         "pseudonym": PSEUDO, "abo_id": "k1", "vorlage_id": "t1", "titel": "Windkraft",
         "rhythmus": "taeglich"}], tag="2026-09-22")
    assert ev["event"] == "abo_uebernommen"
    assert (ev["properties"]["abo_id"], ev["properties"]["vorlage_id"],
            ev["properties"]["titel"]) == ("k1", "t1", "Windkraft")


TREFFER_EINTRAG = {
    "id": "melle:1", "betreff": "Windpark Gesmold", "kommune": "Stadt Melle",
    "gremium": "Rat", "doktyp": "vorlage", "datum": "2026-09-01",
    "pdf_view_url": "https://storage.googleapis.com/b/melle/1.pdf",
    "begruendung": "behandelt den Windpark", "fundstelle": "Der Windpark …",
    "konfidenz": 0.9, "beratungen": [{"x": 1}], "detail_url": "https://ris/1",
}
VORSCHAU = {
    "id": "v1", "zeit": "2026-09-22T07:30:35Z", "art": "vorschau",
    "pseudonym": PSEUDO, "satz": "Was wird aus dem Windpark in Melle?",
    "hinweis": "", "nachgeschaerft": True,
    "regel": {"titel": "Windpark Melle", "any_of": [["windpark", "windkraft"], ["melle"]],
              "orte": ["melle"], "slugs": ["melle"], "not": ["solar"],
              "begruendung": "Windkraft in Melle", "rueckfrage": "", "intern": "x"},
    "treffer": [TREFFER_EINTRAG], "knapp_daneben": [dict(TREFFER_EINTRAG, id="melle:2")],
    "kandidaten": 40, "gefiltert": 12, "geprueft": 8, "dauer_ms": 5300,
}


def test_vorschau_geht_komplett_raus():
    """Florian, 2026-09-25: das Protokoll-Tool wird abgeschaltet, also muss die
    Vorschau in PostHog vollständig nachlesbar sein — Satz, Regel, Treffer."""
    [ev] = aph.ereignisse_aus_protokoll([VORSCHAU], tag="2026-09-22")
    p = ev["properties"]
    assert ev["event"] == "vorschau" and ev["distinct_id"] == PSEUDO
    assert p["satz"] == "Was wird aus dem Windpark in Melle?"
    assert p["nachgeschaerft"] is True
    assert (p["kandidaten"], p["gefiltert"], p["geprueft"], p["dauer_ms"]) == (40, 12, 8, 5300)
    # Die Regel als Objekt, nur mit ihren bekannten Teilen.
    assert p["regel"] == {"titel": "Windpark Melle",
                          "any_of": [["windpark", "windkraft"], ["melle"]],
                          "orte": ["melle"], "slugs": ["melle"], "not": ["solar"],
                          "begruendung": "Windkraft in Melle", "rueckfrage": ""}
    # Flach daneben, weil Insights nur auf Skalaren gruppieren.
    assert p["regel_begriffe"] == "windpark | windkraft ; melle"
    assert (p["regel_orte"], p["regel_slugs"], p["regel_not"]) == ("melle", "melle", "solar")
    assert p["treffer_n"] == 1 and p["knapp_n"] == 1
    [t] = p["treffer_liste"]
    assert t["betreff"] == "Windpark Gesmold" and t["konfidenz"] == 0.9
    assert "beratungen" not in t and "detail_url" not in t
    assert p["knapp_liste"][0]["id"] == "melle:2"
    # `treffer` bleibt der Trefferzahl der Suchbegriffe vorbehalten (Typ Zahl).
    assert "treffer" not in p and "knapp_daneben" not in p


def test_vorschau_fehler_und_rueckblick_gehen_raus():
    evs = aph.ereignisse_aus_protokoll([
        {"id": "f1", "zeit": "2026-09-22T07:30:35Z", "art": "vorschau_fehler",
         "pseudonym": PSEUDO, "satz": "Bus", "hinweis": "", "nachgeschaerft": False,
         "meldung": "Modell weg"},
        {"id": "r1", "zeit": "2026-09-22T07:31:35Z", "art": "rueckblick",
         "pseudonym": PSEUDO, "abo_id": "t1", "titel": "Bus", "satz": "Bus?",
         "regel": {"any_of": [["bus"]]}, "treffer": [TREFFER_EINTRAG],
         "kandidaten": 9, "geprueft": 5, "tage": 90, "dauer_ms": 100},
    ], tag="2026-09-22")
    fehler, rueck = evs
    assert fehler["event"] == "vorschau_fehler" and fehler["properties"]["meldung"] == "Modell weg"
    assert rueck["event"] == "rueckblick"
    assert (rueck["properties"]["tage"], rueck["properties"]["treffer_n"]) == (90, 1)
    assert rueck["properties"]["regel_begriffe"] == "bus"


def test_riesige_vorschau_wird_sichtbar_gekappt():
    """PostHog verwirft Ereignisse über 1 MB still. Gekappt wird deshalb vorher
    und sichtbar (`gekappt`), nie still."""
    gross = dict(VORSCHAU, treffer=[dict(TREFFER_EINTRAG, id=f"m:{i}", begruendung="x" * 400,
                                         fundstelle="y" * 400) for i in range(200)],
                 knapp_daneben=[dict(TREFFER_EINTRAG, begruendung="z" * 400)] * 50)
    [ev] = aph.ereignisse_aus_protokoll([gross], tag="2026-09-22")
    p = ev["properties"]
    assert p["gekappt"] is True
    assert p["treffer_n"] == 200          # die echte Zahl bleibt
    assert len(p["treffer_liste"]) < 200
    assert len(json.dumps(p)) <= aph.EREIGNIS_DECKEL


def test_abo_anlage_von_eigen_traffic_faellt_weg():
    eintraege = [{"id": "p1", "zeit": "2026-09-22T07:30:35Z", "art": "abo_angelegt",
                  "pseudonym": PSEUDO}]
    assert aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22",
                                        ausschluss={PSEUDO}) == []


def test_abo_bestand_zaehlt_nutzer_je_abo_art():
    schnapp = {"tag": "2026-09-22", "themenAbos": 5, "personenAbos": 2,
               "aktiveAbos": 6, "nutzerMitAbo": [PSEUDO, "b" * 16],
               "nutzerMitThemenAbo": [PSEUDO, "b" * 16],
               "nutzerMitPersonenAbo": ["b" * 16]}
    p = aph.ereignis_aus_bestand(schnapp)["properties"]
    assert (p["nutzer_mit_themen_abo"], p["nutzer_mit_personen_abo"]) == (2, 1)
    assert PSEUDO not in str(p)


def test_versand_und_klick_tragen_die_abo_art_flach_zu_posthog():
    """Die Art-Felder kommen ohne eigene Export-Regel durch; bricht das eines
    Tages, zeigte das Dashboard still „(none)"."""
    [versand] = umsetzen(objekt([{"art": "versand", "detail": {
        "mails": 3, "mails_thema": 1, "mails_person": 2, "empfaenger_person": 1,
        "dokumente_thema": 4}}], nutzer=None, quelle="abo-lauf"))
    assert versand["properties"]["mails_thema"] == 1
    assert versand["properties"]["mails_person"] == 2
    assert versand["properties"]["empfaenger_person"] == 1
    [klick] = umsetzen(objekt([{"art": "feature", "name": "abo_klick",
                                "detail": {"mail": "m1", "zielart": "pdf",
                                           "abo_art": "person"}}], quelle="mail"))
    assert klick["properties"]["abo_art"] == "person"


BESTAND_MIT_ABOS = {
    "tag": "2026-09-22", "themenAbos": 1, "personenAbos": 1, "aktiveAbos": 1,
    "nutzerMitAbo": [PSEUDO],
    "abos": [
        {"id": "p1", "pseudonym": PSEUDO, "art": "person", "titel": "Gesa Tiedemann",
         "aktiv": False, "rhythmus": "woechentlich", "person_id": "oparla:42",
         "kommunen": ["Musterstadt", "Belm"]},
        {"id": "t1", "pseudonym": PSEUDO, "art": "thema", "titel": "Windkraft",
         "aktiv": True, "rhythmus": "taeglich"},
    ],
}


def test_jedes_abo_im_bestand_wird_ein_ereignis_seines_abonnenten():
    """„Welche Themen und Mandatsträger verfolgen die Leute": der Bestand je Abo,
    täglich, damit auch Abos von vor dem Protokoll-Beginn sichtbar sind."""
    evs = aph.ereignisse_aus_bestand_abos(BESTAND_MIT_ABOS)
    assert [e["event"] for e in evs] == ["abo_im_bestand"] * 2
    person, thema = evs
    # Am System, nicht am Abonnenten: sonst zählte jeder Abonnent jeden Tag als
    # aktiver Redakteur (WAU, DAU, Morgen-Mail filtern nur `anonym:`/System).
    assert person["distinct_id"] == "ratsmonitor-system"
    assert person["properties"]["$process_person_profile"] is False
    assert person["properties"]["abonnent"] == PSEUDO
    assert person["timestamp"] == aph.ereignis_aus_bestand(BESTAND_MIT_ABOS)["timestamp"]
    p = person["properties"]
    assert (p["abo_art"], p["titel"], p["aktiv"], p["person_id"], p["kommunen"]) == (
        "person", "Gesa Tiedemann", False, "oparla:42", "Musterstadt, Belm")
    assert thema["properties"]["abo_art"] == "thema"
    assert thema["properties"]["titel"] == "Windkraft"
    assert "person_id" not in thema["properties"]
    # Ein Re-Run desselben Tages zählt nicht doppelt.
    assert [e["uuid"] for e in evs] == [
        e["uuid"] for e in aph.ereignisse_aus_bestand_abos(BESTAND_MIT_ABOS)]
    assert evs[0]["uuid"] != evs[1]["uuid"]


def test_abo_im_bestand_von_eigen_traffic_faellt_weg():
    """Der Rollup filtert schon, aber dort ist die Liste optional; ein Re-Setup
    ohne sie schickte sonst Florians Abos als Einzelereignisse. Doppelter Boden
    wie beim Protokoll-Weg."""
    assert aph.ereignisse_aus_bestand_abos(BESTAND_MIT_ABOS, ausschluss={PSEUDO}) == []


def test_alter_snapshot_ohne_abo_liste_liefert_keine_abo_ereignisse():
    assert aph.ereignisse_aus_bestand_abos({"tag": "2026-09-22", "nutzerMitAbo": []}) == []


def test_abo_ohne_pseudonym_geht_nicht_raus():
    schnapp = dict(BESTAND_MIT_ABOS, abos=[dict(BESTAND_MIT_ABOS["abos"][1], pseudonym=None)])
    assert aph.ereignisse_aus_bestand_abos(schnapp) == []


def test_abo_bestand_traegt_gremien_abos_nur_wenn_der_snapshot_sie_kennt():
    alt = aph.ereignis_aus_bestand({"tag": "2026-09-22", "themenAbos": 1})
    assert "gremien_abos" not in alt["properties"]
    assert "nutzer_mit_gremien_abo" not in alt["properties"]
    ev = aph.ereignis_aus_bestand({"tag": "2026-10-07", "themenAbos": 1,
                                   "gremienAbos": 3,
                                   "nutzerMitGremienAbo": [PSEUDO, "b" * 16]})
    assert ev["properties"]["gremien_abos"] == 3
    assert ev["properties"]["nutzer_mit_gremien_abo"] == 2


def test_abo_bestand_wird_ein_tagesereignis_ohne_person():
    schnapp = {"tag": "2026-09-22", "themenAbos": 5, "personenAbos": 2,
               "aktiveAbos": 6, "nutzerMitAbo": [PSEUDO, "b" * 16]}
    ev = aph.ereignis_aus_bestand(schnapp)
    assert ev["event"] == "abo_bestand"
    assert ev["properties"]["themen_abos"] == 5
    assert ev["properties"]["personen_abos"] == 2
    assert ev["properties"]["aktive_abos"] == 6
    assert ev["properties"]["nutzer_mit_abo"] == 2
    # Ein Snapshot von vor der Aufteilung kennt die Arten nicht: dann fehlt
    # das Feld, statt „0 Nutzer" zu behaupten.
    assert "nutzer_mit_themen_abo" not in ev["properties"]
    assert "nutzer_mit_personen_abo" not in ev["properties"]
    assert ev["properties"]["$process_person_profile"] is False
    assert PSEUDO not in str(ev)
    assert ev["uuid"] == aph.ereignis_aus_bestand(schnapp)["uuid"]


# ---------------------------------------------------------------------------
# 2. Sender
# ---------------------------------------------------------------------------
KEY = "phc_testschluessel_geheim"


class Antwort:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text


class FakePost:
    """Steht für `requests.post`; liefert der Reihe nach die vorgegebenen
    Antworten (oder wirft, wenn ein Eintrag eine Exception ist)."""

    def __init__(self, *antworten):
        self.antworten = list(antworten)
        self.aufrufe = []

    def __call__(self, url, json=None, timeout=None):
        self.aufrufe.append({"url": url, "json": json})
        a = self.antworten.pop(0) if self.antworten else Antwort(200)
        if isinstance(a, Exception):
            raise a
        return a


def ereignisse(n):
    return [{"event": "$pageview", "distinct_id": PSEUDO, "uuid": str(i),
             "timestamp": "2026-09-22T06:39:36.000Z", "properties": {}} for i in range(n)]


def test_sender_schickt_pakete_an_den_batch_endpunkt():
    post = FakePost()
    anfragen = aph.sende(ereignisse(1001), key=KEY, host="https://eu.i.posthog.com",
                         post=post, schlaf=lambda s: None)
    assert anfragen == 3
    erste = post.aufrufe[0]
    assert erste["url"] == "https://eu.i.posthog.com/batch/"
    assert erste["json"]["api_key"] == KEY
    assert len(erste["json"]["batch"]) == 500
    assert sum(len(a["json"]["batch"]) for a in post.aufrufe) == 1001


def test_sender_teilt_grosse_ereignisse_nach_bytes():
    """Vorschauen tragen Trefferlisten; 500 davon sprengten die 20 MB je Anfrage.
    Ein Paket schließt deshalb auch bei `PAKET_BYTES`."""
    gross = [{"event": "vorschau", "distinct_id": PSEUDO, "uuid": str(i),
              "properties": {"treffer": "x" * 60_000}} for i in range(200)]
    post = FakePost()
    aph.sende(gross, key=KEY, host="https://eu.i.posthog.com", post=post,
              schlaf=lambda s: None)
    assert len(post.aufrufe) > 1
    assert sum(len(a["json"]["batch"]) for a in post.aufrufe) == 200
    for a in post.aufrufe:
        assert len(json.dumps(a["json"]["batch"])) <= aph.PAKET_BYTES


def test_sender_wiederholt_bei_ueberlast_und_serverfehler():
    post = FakePost(Antwort(503), Antwort(429), Antwort(200))
    aph.sende(ereignisse(1), key=KEY, host="https://h", post=post, schlaf=lambda s: None)
    assert len(post.aufrufe) == 3


def test_sender_wiederholt_bei_verbindungsfehler_und_gibt_dann_auf():
    post = FakePost(ConnectionError("weg"), ConnectionError("weg"), ConnectionError("weg"))
    try:
        aph.sende(ereignisse(1), key=KEY, host="https://h", post=post, schlaf=lambda s: None)
    except aph.PosthogFehler:
        pass
    else:
        raise AssertionError("PosthogFehler erwartet")
    assert len(post.aufrufe) == 3


def test_sender_bricht_bei_falschem_schluessel_sofort_ab_ohne_ihn_zu_nennen():
    """401/400 sind Konfigurationsfehler: Wiederholen hilft nicht, und der Key
    darf nie im Log landen (Muster `openai_client`)."""
    post = FakePost(Antwort(401, f"invalid api key {KEY}"))
    try:
        aph.sende(ereignisse(1), key=KEY, host="https://h", post=post, schlaf=lambda s: None)
    except aph.PosthogFehler as exc:
        assert KEY not in str(exc)
        assert "401" in str(exc)
    else:
        raise AssertionError("PosthogFehler erwartet")
    assert len(post.aufrufe) == 1


# ---------------------------------------------------------------------------
# 3. Lauf
# ---------------------------------------------------------------------------
import datetime  # noqa: E402

# Mittwoch 2026-09-23, 05:15 Berlin -> „gestern" ist Dienstag 2026-09-22.
JETZT = datetime.datetime(2026, 9, 23, 3, 15, tzinfo=datetime.timezone.utc)
GESTERN = "2026-09-22"


class FakeSpeicher:
    def __init__(self, journal=None, protokoll=None, bestand=None, stand_=None,
                 karte=None, indexe=([], [])):
        self._karte = karte or {}
        self._indexe = indexe
        self._journal = journal or {}        # tag -> [objekt, ...]
        self._protokoll = protokoll or {}    # tag -> [eintrag, ...]
        self._bestand = bestand or {}        # tag -> snapshot
        self._stand = stand_ or {}
        self.geschrieben = []

    def posthog_stand(self):
        return dict(self._stand)

    def journal_namen(self, tag):
        return [f"analytics/journal/{tag}/090000-{o['batch']}.json"
                for o in self._journal.get(tag, [])]

    def journal_objekte(self, tag):
        return list(self._journal.get(tag, []))

    def protokoll_eintraege(self, tag):
        return list(self._protokoll.get(tag, []))

    def bestand(self, tag):
        return self._bestand.get(tag)

    def bestand_tage(self):
        return sorted(self._bestand)

    def datumskarte(self):
        return dict(self._karte)

    def indexe(self):
        return self._indexe

    def schreibe(self, key, obj):
        self.geschrieben.append((key, obj))


def laufen(speicher, post=None, **kw):
    kw.setdefault("jetzt", JETZT)
    kw.setdefault("key", KEY)
    kw.setdefault("host", "https://h")
    kw.setdefault("basis_url", BASIS)
    kw.setdefault("secret", "s")
    return aph.lauf(speicher, post=post or FakePost(), schlaf=lambda s: None, **kw)


def gesendet(post):
    return [e for a in post.aufrufe if "batch" in a["json"] for e in a["json"]["batch"]]


def test_stand_marker_liegt_im_erlaubten_prefix():
    """Der App-SA schreibt im privaten Bucket nur unter `analytics/`
    (bedingte IAM-Bindung, SPEC §13.4)."""
    assert aph.STAND_KEY.startswith("analytics/")


def test_lauf_sendet_gestern_und_schreibt_den_marker_zuletzt():
    sp = FakeSpeicher(
        journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
        protokoll={GESTERN: [{"id": "p1", "zeit": "2026-09-22T07:30:35Z",
                              "art": "abo_angelegt", "pseudonym": PSEUDO}]},
        bestand={GESTERN: {"tag": GESTERN, "themenAbos": 1, "nutzerMitAbo": [PSEUDO]}},
        stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    bericht = laufen(sp, post)
    assert sorted(e["event"] for e in gesendet(post)) == ["$pageview", "abo_angelegt",
                                                          "abo_bestand"]
    assert sp.geschrieben[-1][0] == aph.STAND_KEY
    assert sp.geschrieben[-1][1]["letzterTag"] == GESTERN
    assert bericht["gesendet"] == 3
    assert bericht["gesund"] is True


def test_gescheitertes_senden_haelt_den_marker_zurueck():
    """Der Marker ist das einzige Gedächtnis: rückte er trotz Fehler vor, wäre
    der Tag in PostHog für immer lückenhaft."""
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21"})
    bericht = laufen(sp, FakePost(Antwort(401)))
    assert all(k != aph.STAND_KEY or o.get("letzterTag") != GESTERN
               for k, o in sp.geschrieben)
    assert bericht["fehler"]
    assert bericht["gesund"] is False


def test_probelauf_sendet_und_schreibt_nichts():
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    bericht = laufen(sp, post, dry_run=True)
    assert post.aufrufe == [] and sp.geschrieben == []
    assert bericht["ereignisse"] == 1


def test_doppelter_batch_auch_vom_vortag_geht_nur_einmal_raus():
    sp = FakeSpeicher(journal={
        "2026-09-21": [objekt([{"art": "seite", "pfad": "/"}], batch="alt")],
        GESTERN: [objekt([{"art": "seite", "pfad": "/"}], batch="alt"),
                  objekt([{"art": "seite", "pfad": "/"}], batch="neu"),
                  objekt([{"art": "seite", "pfad": "/"}], batch="neu")]},
        stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    laufen(sp, post)
    assert [e["properties"]["batch"] for e in gesendet(post)] == ["neu"]


def test_kaputtes_objekt_reisst_den_tag_nicht_mit():
    sp = FakeSpeicher(journal={GESTERN: [
        {"batch": "kaputt", "nutzer": PSEUDO, "events": [{"art": "seite"}]},  # ohne empfangen
        None,
        objekt([{"art": "seite", "pfad": "/"}], batch="gut")]},
        stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    bericht = laufen(sp, post)
    assert [e["properties"]["batch"] for e in gesendet(post)] == ["gut"]
    assert bericht["verworfen"]["kaputt"] == 2


def test_monatsbudget_bremst_bevor_das_freikontingent_platzt():
    """Über dem Free-Kontingent verwirft PostHog still. Die Bremse hängt
    dauerhaft am Job (Projektregel) und macht den Lauf laut: ungesund."""
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}] * 5)]},
                      stand_={"letzterTag": "2026-09-21", "monat": "2026-09",
                              "gesendetImMonat": 998})
    post = FakePost()
    bericht = laufen(sp, post, monatsbudget=1000)
    assert gesendet(post) == []
    assert bericht["gesund"] is False


def test_monatszaehler_beginnt_im_neuen_monat_von_vorn():
    sp = FakeSpeicher(journal={"2026-09-30": [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-29", "monat": "2026-09",
                              "gesendetImMonat": 999})
    jetzt = datetime.datetime(2026, 10, 1, 3, 15, tzinfo=datetime.timezone.utc)
    post = FakePost()
    laufen(sp, post, jetzt=jetzt, monatsbudget=1000)
    assert len(gesendet(post)) == 1
    stand = sp.geschrieben[-1][1]
    assert stand["monat"] == "2026-10" and stand["gesendetImMonat"] == 1


def test_werktag_ohne_ereignisse_ist_ungesund_wochenende_nicht():
    """Status 200 mit null Zeilen ist hier die typische Defektform
    (CLAUDE.md): ein leerer Werktag muss den Deadman auslösen."""
    werktag = laufen(FakeSpeicher(stand_={"letzterTag": "2026-09-21"}))
    assert werktag["gesund"] is False
    sonntag = laufen(FakeSpeicher(stand_={"letzterTag": "2026-09-19"}),
                     jetzt=datetime.datetime(2026, 9, 21, 3, 15, tzinfo=datetime.timezone.utc))
    assert sonntag["gesund"] is True


def test_ohne_key_wird_nichts_gesendet_und_nichts_gemeldet():
    """Ein abgeschalteter Export meldet keine Gesundheit: wer abschaltet,
    pausiert den Check (docs/alarme.md)."""
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    bericht = laufen(sp, post, key="")
    assert post.aufrufe == [] and sp.geschrieben == []
    assert bericht["gesund"] is False


def test_erzwungener_lauf_laesst_den_marker_stehen():
    sp = FakeSpeicher(journal={"2026-08-01": [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    laufen(sp, post, tage=["2026-08-01"])
    assert len(gesendet(post)) == 1
    assert all(o.get("letzterTag") == "2026-09-21" for k, o in sp.geschrieben
               if k == aph.STAND_KEY)


def test_deadman_pingt_nur_bei_gesundem_lauf(monkeypatch):
    pings = []
    monkeypatch.setattr(aph.hc, "ping_success", lambda slug: pings.append(slug))
    aph.deadman({"gesund": False})
    aph.deadman({"gesund": True})
    assert pings == [aph.DEADMAN_SLUG]


# ---------------------------------------------------------------------------
# Befunde aus dem Gegenlesen (2026-09-23)
# ---------------------------------------------------------------------------
def test_falscher_key_faellt_vor_dem_senden_auf():
    """`/batch/` antwortet auch bei unbekanntem Key mit 200 und verwirft die
    Ereignisse erst später still (PostHog-Issue #54670). Der Lauf prüft den Key
    deshalb vorab gegen `/flags`, das einen falschen Key mit 401 ablehnt
    (gemessen 2026-09-23). Sonst meldete der Deadman wochenlang grün."""
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21"})
    post = FakePost(Antwort(401, f"invalid {KEY}"))
    bericht = laufen(sp, post)
    assert post.aufrufe[0]["url"] == "https://h/flags/?v=2"
    assert gesendet(post) == []
    assert bericht["gesund"] is False
    assert KEY not in str(bericht["fehler"])
    assert sp.geschrieben == []


def test_teilweise_gesendeter_tag_zaehlt_ins_monatsbudget():
    """Scheitert Paket 2, sind Paket 1 schon im PostHog-Kontingent. Der
    Monatszähler muss sie mitzählen, sonst unterschätzt die Bremse."""
    objekte = [objekt([{"art": "seite", "pfad": "/"}] * 500, batch="a"),
               objekt([{"art": "seite", "pfad": "/"}] * 10, batch="b")]
    sp = FakeSpeicher(journal={GESTERN: objekte}, stand_={"letzterTag": "2026-09-21"})
    post = FakePost(Antwort(200), Antwort(200), Antwort(401))  # flags, Paket 1, Paket 2
    laufen(sp, post)
    stand = sp.geschrieben[-1][1]
    assert stand["gesendetImMonat"] == 500
    assert stand["letzterTag"] == "2026-09-21"


def test_kaputter_protokolleintrag_reisst_den_tag_nicht_mit():
    eintraege = [{"id": "p1", "zeit": "gestern abend", "art": "abo_angelegt", "pseudonym": PSEUDO},
                 {"id": "p2", "zeit": "2026-09-22T07:30:35Z", "art": "abo_angelegt",
                  "pseudonym": PSEUDO}]
    evs = aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")
    assert [e["uuid"] for e in evs] == [aph.ereignis_uuid("protokoll:p2")]


def test_abo_bestand_liegt_am_ende_des_berliner_tages():
    """Das Projekt rechnet in Europe/Berlin. 23:59:59 UTC wäre dort schon der
    Folgetag, und der Snapshot rutschte in PostHog einen Tag nach hinten."""
    ev = aph.ereignis_aus_bestand({"tag": "2026-09-22", "nutzerMitAbo": []})
    assert ev["timestamp"] == "2026-09-22T21:59:59.000Z"
    winter = aph.ereignis_aus_bestand({"tag": "2026-12-01", "nutzerMitAbo": []})
    assert winter["timestamp"] == "2026-12-01T22:59:59.000Z"


def test_setup_skript_verlangt_die_ausschlussliste():
    """`--set-env-vars` ersetzt bei jedem Re-Run die ganze Env. Wäre die Liste
    optional, ginge Florians eigener Traffic nach einem Re-Run ohne sie still
    an den Drittverarbeiter."""
    import pathlib
    skript = (pathlib.Path(__file__).resolve().parent.parent / "scripts" / "setup_posthog_job.sh").read_text()
    assert 'if [[ -z "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]]' in skript


def test_verspaeteter_abo_bestand_wird_nachgeholt():
    """Der Snapshot entsteht im Rollup (4:45). Lief der zu spät oder scheiterte
    er, fehlt er beim PostHog-Lauf. Er darf dann nicht für immer fehlen: der
    Bestand hat einen eigenen Wasserstand und wird beim nächsten Lauf gesendet."""
    sp = FakeSpeicher(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21", "bestandBis": "2026-09-21"})
    post = FakePost()
    laufen(sp, post)
    assert [e["event"] for e in gesendet(post)] == ["$pageview"]
    stand = sp.geschrieben[-1][1]
    assert stand["letzterTag"] == GESTERN and stand["bestandBis"] == "2026-09-21"

    # Nächster Morgen: der Rollup hat den Snapshot für den 22. nachgereicht.
    sp2 = FakeSpeicher(bestand={GESTERN: {"tag": GESTERN, "nutzerMitAbo": []}},
                       journal={"2026-09-23": [objekt([{"art": "seite", "pfad": "/"}])]},
                       stand_=stand)
    post2 = FakePost()
    laufen(sp2, post2, jetzt=JETZT + datetime.timedelta(days=1))
    assert sorted(e["event"] for e in gesendet(post2)) == ["$pageview", "abo_bestand"]
    assert sp2.geschrieben[-1][1]["bestandBis"] == GESTERN


def test_bestand_schickt_die_einzelnen_abos_mit():
    sp = FakeSpeicher(bestand={GESTERN: dict(BESTAND_MIT_ABOS, tag=GESTERN)},
                      journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21", "bestandBis": "2026-09-21"})
    post = FakePost()
    laufen(sp, post)
    assert sorted(e["event"] for e in gesendet(post)) == [
        "$pageview", "abo_bestand", "abo_im_bestand", "abo_im_bestand"]


def test_gesendeter_abo_bestand_geht_nicht_erneut_raus():
    sp = FakeSpeicher(bestand={"2026-09-21": {"tag": "2026-09-21", "nutzerMitAbo": []},
                               GESTERN: {"tag": GESTERN, "nutzerMitAbo": []}},
                      journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21", "bestandBis": "2026-09-21"})
    post = FakePost()
    laufen(sp, post)
    assert [e["properties"]["journal_tag"] for e in gesendet(post)
            if e["event"] == "abo_bestand"] == [GESTERN]


def test_neuer_bestand_ohne_neuen_tag_wird_trotzdem_vermerkt():
    """Holt ein Lauf nur einen Snapshot nach (alle Tage schon durch), muss
    `bestandBis` trotzdem vorrücken, sonst ginge der Snapshot jeden Morgen neu raus."""
    sp = FakeSpeicher(bestand={GESTERN: {"tag": GESTERN, "nutzerMitAbo": []}},
                      stand_={"letzterTag": GESTERN, "bestandBis": "2026-09-21"})
    laufen(sp, FakePost())
    assert sp.geschrieben[-1][1]["bestandBis"] == GESTERN
    assert sp.geschrieben[-1][1]["letzterTag"] == GESTERN


# ---------------------------------------------------------------------------
# Suchbegriffe und Sitzungen (Florian, 2026-09-23: Suchbegriffe dürfen mit
# Pseudonym an PostHog; Browser-Skript liefert die Sitzung)
# ---------------------------------------------------------------------------
def test_suchbegriff_aus_dem_protokoll_mit_begriff_und_treffern():
    eintraege = [{"id": "s1", "zeit": "2026-09-22T08:00:00Z", "art": "suche",
                  "pseudonym": PSEUDO, "begriff": "Windpark Melle", "treffer": 17,
                  "email": "geheim@example.org"}]
    [ev] = aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")
    assert ev["event"] == "suchbegriff"
    assert ev["distinct_id"] == PSEUDO
    assert ev["properties"]["begriff"] == "Windpark Melle"
    assert ev["properties"]["treffer"] == 17
    assert "email" not in ev["properties"]


def test_suchbegriff_ohne_pseudonym_geht_nicht_raus():
    eintraege = [{"id": "s1", "zeit": "2026-09-22T08:00:00Z", "art": "suche",
                  "pseudonym": None, "begriff": "x", "treffer": 1}]
    assert aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22") == []


def test_ueberlanger_suchbegriff_wird_gekuerzt():
    eintraege = [{"id": "s1", "zeit": "2026-09-22T08:00:00Z", "art": "suche",
                  "pseudonym": PSEUDO, "begriff": "a" * 2000, "treffer": 1}]
    [ev] = aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")
    assert len(ev["properties"]["begriff"]) == 500


def test_abo_arten_tragen_nur_ihre_allowlist():
    eintraege = [{"id": "p1", "zeit": "2026-09-22T07:30:35Z", "art": "abo_angelegt",
                  "pseudonym": PSEUDO, "begriff": "x", "titel": "y"}]
    [ev] = aph.ereignisse_aus_protokoll(eintraege, tag="2026-09-22")
    # Fremde Felder bleiben draußen, auch wenn ein künftiger Schreiber sie ins
    # Abo-Ereignis legt; der Titel ist seit 2026-09-25 erlaubt.
    assert "begriff" not in ev["properties"] and ev["properties"]["titel"] == "y"


def test_journal_ereignis_haengt_an_der_posthog_sitzung():
    """Der Browser stempelt die PostHog-Session-Id an jedes Journal-Ereignis.
    Ohne `$session_id` hinge der exportierte `$pageview` an keiner Sitzung,
    und Replay-Zeitleiste und Sessions-Ansicht blieben leer."""
    sid = "0192a4b5-6c7d-7e8f-9a0b-1c2d3e4f5a6b"
    [mit, ohne, kaputt] = umsetzen(objekt([
        {"art": "seite", "pfad": "/", "sitzung": sid},
        {"art": "seite", "pfad": "/"},
        {"art": "seite", "pfad": "/", "sitzung": "keine-uuid"}]))
    assert mit["properties"]["$session_id"] == sid
    assert "$session_id" not in ohne["properties"]
    assert "$session_id" not in kaputt["properties"]


def test_basis_url_ist_die_neue_domain():
    """Seitenaufrufe landen in PostHog unter der Adresse, die die Redaktion
    ab jetzt benutzt."""
    assert aph.BASIS_URL_STANDARD == "https://ratsmonitor.example.org"


def test_abnahme_konto_geht_nie_an_posthog(monkeypatch):
    """Das Abnahme-Konto (`frontend/scripts/abnahme-cookie.mjs`) ist nie
    Nutzung — auch ohne `ANALYTICS_AUSSCHLUSS_EMAILS`. Gerechnet wie in `main`."""
    monkeypatch.setitem(aph.ar.s3util._ENV, "ANALYTICS_AUSSCHLUSS_EMAILS", "")
    test = aph.ap.pseudonym("abnahme-claude@redaktion.example", "s")
    sp = FakeSpeicher(
        journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}], nutzer=test, batch="b1"),
                           objekt([{"art": "seite", "pfad": "/"}], batch="b2")]},
        protokoll={GESTERN: [{"id": "p1", "zeit": "2026-09-22T07:30:35Z",
                              "art": "abo_angelegt", "pseudonym": test}]},
        stand_={"letzterTag": "2026-09-21"})
    post = FakePost()
    laufen(sp, post, ausschluss_emails=aph.ar.ausschluss_aus_env())
    assert [e["distinct_id"] for e in gesendet(post)] == [PSEUDO]


def _testkonto_tag(tag, pseudos):
    """Ein Tag, an dem jedes Testkonto auf JEDEM Exportweg etwas hinterlässt:
    Journal, Suchbegriff und Abo aus dem Protokoll, Nachhol-Art (Vorschau) und
    ein Abo im Bestand. Dazu je Weg ein echter Redakteur als Gegenprobe."""
    journal, protokoll, abos = [], [], []
    for n, p in enumerate([*pseudos, PSEUDO]):
        journal.append(objekt([{"art": "seite", "pfad": "/"}], nutzer=p, batch=f"b{n}"))
        protokoll += [
            {"id": f"s{n}", "zeit": f"{tag}T09:00:0{n}Z", "art": "suche", "pseudonym": p,
             "begriff": "Windpark", "treffer": 50},
            {"id": f"a{n}", "zeit": f"{tag}T09:01:0{n}Z", "art": "abo_angelegt",
             "pseudonym": p, "titel": "Windpark"},
            dict(VORSCHAU, id=f"v{n}", zeit=f"{tag}T09:02:0{n}Z", pseudonym=p),
        ]
        abos.append({"id": f"t{n}", "pseudonym": p, "art": "thema", "titel": "Windpark"})
    bestand = dict(BESTAND_MIT_ABOS, tag=tag, abos=abos)
    return {tag: journal}, {tag: protokoll}, {tag: bestand}


def test_testkonten_bleiben_auf_jedem_exportweg_draussen(monkeypatch):
    """2026-09-29: in PostHog lagen Ereignisse des Abnahme-Kontos ohne
    `testkonto`-Stempel. Belegt, dass keiner der Exportwege sie durchlässt:
    Regellauf (Journal, Protokoll, Abo-Bestand), Backfill `--von/--bis` und
    Nachholen `--nur-protokoll`. Beide `TESTKONTEN`, ohne Env-Liste, gerechnet
    wie in `main`. Weder als Person noch als `abonnent` eines Bestands-Abos."""
    monkeypatch.setitem(aph.ar.s3util._ENV, "ANALYTICS_AUSSCHLUSS_EMAILS", "")
    test = {aph.ap.pseudonym(e, "s") for e in aph.ap.TESTKONTEN}
    assert len(test) == 2
    journal, protokoll, bestand = _testkonto_tag(GESTERN, sorted(test))
    ausschluss = aph.ar.ausschluss_aus_env()

    def personen(**kw):
        sp = FakeSpeicher(journal=journal, protokoll=protokoll, bestand=bestand,
                          stand_={"letzterTag": "2026-09-21"})
        post = FakePost()
        laufen(sp, post, ausschluss_emails=ausschluss, **kw)
        evs = gesendet(post)
        return evs, {e["distinct_id"] for e in evs} | {
            e["properties"].get("abonnent") for e in evs} - {None}

    for weg in ({}, {"tage": [GESTERN]}, {"tage": [GESTERN], "nur_protokoll": True}):
        evs, wer = personen(**weg)
        assert evs, weg
        assert not wer & test, weg
        assert PSEUDO in wer, weg


def test_warnt_bei_leerer_env_liste_trotz_eingebautem_testkonto(monkeypatch, capsys):
    """Die Warnung schützt den Eigen-Traffic des Betreibers. Das eingebaute
    Abnahme-Konto ersetzt die Env-Liste nicht, also warnt `main` weiter, sobald
    sie leer ist — und gibt das Testkonto trotzdem an den Lauf weiter."""
    uebergeben = []

    def lauf_attrappe(speicher, **kw):
        uebergeben.append(kw["ausschluss_emails"])
        return {"tage": [], "ereignisse": 0, "gesendet": 0, "verworfen": 0,
                "fehler": [], "gesund": False}

    monkeypatch.setattr(aph, "lauf", lauf_attrappe)
    monkeypatch.setattr(aph, "PosthogSpeicher", lambda: None)
    monkeypatch.setitem(aph.ar.s3util._ENV, "ANALYTICS_AUSSCHLUSS_EMAILS", " , ")
    aph.main(["--dry-run"])
    assert "WARNUNG: ANALYTICS_AUSSCHLUSS_EMAILS leer" in capsys.readouterr().out
    assert uebergeben[-1] == ["abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]

    monkeypatch.setitem(aph.ar.s3util._ENV, "ANALYTICS_AUSSCHLUSS_EMAILS", "flo@redaktion.example")
    aph.main(["--dry-run"])
    assert "WARNUNG" not in capsys.readouterr().out


def test_datenbestand_ist_ein_personenfreies_tagesereignis():
    ev = aph.ereignis_datenbestand("2026-09-22", [{"slug": "melle"}, {"slug": "belm"},
                                                  {"slug": "melle"}], [{}, {}, {}])
    assert ev["event"] == "datenbestand" and ev["distinct_id"] == "ratsmonitor-system"
    p = ev["properties"]
    assert (p["portale"], p["vorlagen"], p["sitzungen"]) == (2, 3, 3)
    assert p["$process_person_profile"] is False
    assert ev["uuid"] == aph.ereignis_datenbestand("2026-09-22", [], [])["uuid"]


def test_lauf_schickt_datenbestand_und_archiv_fach():
    sp = FakeSpeicher(
        journal={GESTERN: [objekt([{"art": "feature", "name": "pdf_opened", "pfad": "/",
                                    "detail": {"dokument": "https://storage.googleapis.com/b/melle/a.pdf"}}])]},
        stand_={"letzterTag": "2026-09-21", "bestandBis": GESTERN},
        karte={"melle/a.pdf": "2024-01-01"},
        indexe=([{"slug": "melle"}, {"slug": "belm"}], [{"x": 1}]))
    post = FakePost()
    laufen(sp, post)
    evs = {e["event"]: e for e in gesendet(post)}
    assert evs["pdf_opened"]["properties"]["archiv_fach"] == "mehr_als_1j"
    assert evs["datenbestand"]["properties"]["portale"] == 2


def test_erzwungener_lauf_schickt_keinen_datenbestand():
    """Der Index von heute gehört nicht an einen nachgefahrenen Alt-Tag."""
    sp = FakeSpeicher(journal={"2026-09-10": [objekt([{"art": "seite", "pfad": "/"}])]},
                      indexe=([{"slug": "melle"}], []))
    post = FakePost()
    laufen(sp, post, tage=["2026-09-10"])
    assert "datenbestand" not in {e["event"] for e in gesendet(post)}


def test_nachholen_schickt_nur_die_neuen_protokoll_arten():
    """Das Protokoll seit 2026-08-24 nachholen, ohne Journal und ohne die schon
    exportierten Abo-Arten erneut zu senden (Budget; unklare Dedup)."""
    tag = "2026-09-10"
    sp = FakeSpeicher(
        journal={tag: [objekt([{"art": "seite", "pfad": "/"}])]},
        protokoll={tag: [dict(VORSCHAU, zeit=f"{tag}T08:00:00Z"),
                         {"id": "a1", "zeit": f"{tag}T08:01:00Z", "art": "abo_angelegt",
                          "pseudonym": PSEUDO, "titel": "X"}]})
    post = FakePost()
    laufen(sp, post, tage=[tag], nur_protokoll=True)
    assert [e["event"] for e in gesendet(post)] == ["vorschau"]


def test_nur_protokoll_ohne_tage_bricht_ab():
    """Sonst liefe ein Regellauf ohne Journal und schöbe den Marker trotzdem vor:
    die Seitenaufrufe dieser Tage kämen nie mehr an."""
    import pytest
    with pytest.raises(SystemExit):
        aph.main(["--nur-protokoll"])


class KaputteKarte(FakeSpeicher):
    def datumskarte(self):
        raise RuntimeError("explorer.json gerade nicht lesbar")


def test_ohne_datumskarte_wird_nichts_gesendet_und_der_marker_bleibt():
    """Sonst gingen die Dokument-Ereignisse mit `archiv_fach: unbekannt` raus,
    und ein Re-Send ersetzt in PostHog nicht verlässlich: der Tag wäre für
    immer falsch. Morgen wird wiederholt, wie im Rollup."""
    sp = KaputteKarte(journal={GESTERN: [objekt([{"art": "seite", "pfad": "/"}])]},
                      stand_={"letzterTag": "2026-09-21", "bestandBis": GESTERN})
    post = FakePost()
    bericht = laufen(sp, post)
    assert "$pageview" not in {e["event"] for e in gesendet(post)}
    assert bericht["fehler"]
    assert sp.geschrieben[-1][1]["letzterTag"] == "2026-09-21"


def test_abo_geteilt_und_alte_regel_gehen_raus():
    evs = aph.ereignisse_aus_protokoll([
        {"id": "g1", "zeit": "2026-09-22T07:30:35Z", "art": "abo_geteilt",
         "pseudonym": PSEUDO, "abo_id": "t1", "geteilt": True, "titel": "Bus"},
        {"id": "g2", "zeit": "2026-09-22T07:31:35Z", "art": "abo_geaendert",
         "pseudonym": PSEUDO, "abo_id": "t1", "regel": {"any_of": [["bus", "tarif"]]},
         "regel_alt": {"any_of": [["bus"]]}, "regel_geaendert": True},
    ], tag="2026-09-22")
    geteilt, geaendert = evs
    assert geteilt["event"] == "abo_geteilt" and geteilt["properties"]["geteilt"] is True
    p = geaendert["properties"]
    assert p["regel_begriffe"] == "bus | tarif"
    assert p["regel_alt"] == {"any_of": [["bus"]]} and p["regel_alt_begriffe"] == "bus"


def test_nur_protokoll_laesst_den_bestand_aus():
    tag = "2026-09-10"
    sp = FakeSpeicher(protokoll={tag: [dict(VORSCHAU, zeit=f"{tag}T08:00:00Z")]},
                      bestand={tag: dict(BESTAND_MIT_ABOS, tag=tag)})
    post = FakePost()
    laufen(sp, post, tage=[tag], nur_protokoll=True)
    assert [e["event"] for e in gesendet(post)] == ["vorschau"]


# ---------------------------------------------------------------------------
# Gremien- und Sitzungs-Abos (seit 2026-10-07)
# ---------------------------------------------------------------------------
GREMIUM_GEAENDERT = {
    "id": "g7", "zeit": "2026-10-07T09:12:00Z", "art": "gremien_abo_geaendert",
    "pseudonym": PSEUDO, "abo_id": "gr1", "takt": "taeglich",
    "ausloeser": {"vorlagen": True, "sitzung": True, "anlagen": False,
                  "protokoll": True, "tagesordnung": False},
    "zusatz_empfaenger": 2}


def test_geaendertes_gremien_abo_geht_mit_takt_und_ausloesern_raus():
    """Die Auslöser gehen flach als sortierte Liste der eingeschalteten:
    Insights gruppieren nur auf Skalaren."""
    [ev] = aph.ereignisse_aus_protokoll([GREMIUM_GEAENDERT], tag="2026-10-07")
    assert ev["event"] == "gremien_abo_geaendert"
    assert ev["distinct_id"] == PSEUDO
    p = ev["properties"]
    assert (p["abo_id"], p["takt"], p["zusatz_empfaenger"]) == ("gr1", "taeglich", 2)
    assert p["ausloeser_an"] == "protokoll, sitzung, vorlagen"
    assert "ausloeser" not in p


def test_gremien_abo_ohne_eingeschaltete_ausloeser_meldet_leere_liste():
    eintrag = dict(GREMIUM_GEAENDERT, ausloeser={"vorlagen": False})
    [ev] = aph.ereignisse_aus_protokoll([eintrag], tag="2026-10-07")
    assert ev["properties"]["ausloeser_an"] == ""


def test_angelegtes_gremien_abo_aus_dem_protokoll_geht_nicht_raus():
    """Das gleichnamige Journal-Ereignis des Frontends erreicht PostHog schon;
    beide zu exportieren zählte jede Anlage doppelt."""
    eintrag = dict(GREMIUM_GEAENDERT, id="g8", art="gremien_abo_angelegt",
                   typ="gremium", titel="Bauausschuss")
    assert aph.ereignisse_aus_protokoll([eintrag], tag="2026-10-07") == []


def test_gremien_abo_im_bestand_traegt_typ_gremium_und_kommune():
    schnapp = {"tag": "2026-10-07", "nutzerMitAbo": [PSEUDO], "abos": [
        {"id": "g1", "pseudonym": PSEUDO, "art": "gremium", "titel": "Bauausschuss",
         "aktiv": True, "rhythmus": "taeglich", "typ": "sitzung",
         "gremium_name": "Bauausschuss", "kommune": "melle"},
        {"id": "g2", "pseudonym": PSEUDO, "art": "gremium", "titel": "Rat",
         "aktiv": True, "rhythmus": "sofort", "typ": "gremium"},
        {"id": "t1", "pseudonym": PSEUDO, "art": "thema", "titel": "Windkraft",
         "aktiv": True, "rhythmus": "taeglich", "typ": "thema"}]}
    g1, g2, t1 = (e["properties"] for e in aph.ereignisse_aus_bestand_abos(schnapp))
    assert (g1["abo_art"], g1["typ"], g1["gremium_name"], g1["kommune"], g1["rhythmus"]) == (
        "gremium", "sitzung", "Bauausschuss", "melle", "taeglich")
    # Ein Snapshot ohne Gremium sagt nichts, statt „kein Gremium" zu behaupten.
    assert g2["typ"] == "gremium" and "gremium_name" not in g2 and "kommune" not in g2
    assert "typ" not in t1


# ---------------------------------------------------------------------------
# Storyalarm-Abo (seit 2026-10)
# ---------------------------------------------------------------------------
def test_storyalarm_abo_geaendert_geht_flach_raus_angelegt_nicht():
    """Wie bei den Gremien: die Anlage meldet das Frontend selbst
    (`meldeStoryalarmAbo`), die Änderung kennt nur der Dienst."""
    eintrag = {"id": "s7", "zeit": "2026-10-12T09:12:00Z", "art": "storyalarm_abo_geaendert",
               "pseudonym": PSEUDO, "abo_id": "sa1", "felder": ["nur_stark", "takt"],
               "gebiete": ["osnabrueck", "emsland"], "kategorien": ["geld", "personen"],
               "nur_stark": True, "takt": {"art": "woche", "wochentag": 1, "stunde": 8},
               "aktiv": True}
    [ev] = aph.ereignisse_aus_protokoll([eintrag], tag="2026-10-12")
    p = ev["properties"]
    assert ev["event"] == "storyalarm_abo_geaendert" and ev["distinct_id"] == PSEUDO
    assert (p["abo_id"], p["felder"], p["gebiete"], p["kategorien"]) == (
        "sa1", "nur_stark, takt", "osnabrueck, emsland", "geld, personen")
    assert (p["nur_stark"], p["takt"], p["wochentag"], p["stunde"], p["aktiv"]) == (
        True, "woche", 1, 8, True)
    angelegt = dict(eintrag, id="s8", art="storyalarm_abo_angelegt")
    assert aph.ereignisse_aus_protokoll([angelegt], tag="2026-10-12") == []


def test_abo_bestand_traegt_storyalarm_abos_nur_wenn_der_snapshot_sie_kennt():
    alt = aph.ereignis_aus_bestand({"tag": "2026-10-07", "themenAbos": 1})
    assert "storyalarm_abos" not in alt["properties"]
    ev = aph.ereignis_aus_bestand({"tag": "2026-10-12", "themenAbos": 1,
                                   "storyalarmAbos": 2,
                                   "nutzerMitStoryalarmAbo": [PSEUDO, "b" * 16]})
    assert ev["properties"]["storyalarm_abos"] == 2
    assert ev["properties"]["nutzer_mit_storyalarm_abo"] == 2


def test_storyalarm_abo_im_bestand_traegt_gebiete_kategorien_und_takt():
    schnapp = {"tag": "2026-10-12", "nutzerMitAbo": [PSEUDO], "abos": [
        {"id": "s1", "pseudonym": PSEUDO, "art": "storyalarm", "titel": "Storyalarm",
         "aktiv": True, "rhythmus": "sofort", "gebiete": ["osnabrueck"],
         "kategorien": ["geld", "aufsicht"], "nur_stark": False}]}
    [ev] = aph.ereignisse_aus_bestand_abos(schnapp)
    p = ev["properties"]
    assert (p["abo_art"], p["rhythmus"], p["gebiete"], p["kategorien"], p["nur_stark"]) == (
        "storyalarm", "sofort", "osnabrueck", "geld, aufsicht", False)
