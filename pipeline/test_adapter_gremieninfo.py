"""Tests fuer den more!-rubin-Adapter (gremien.info).

Sechste RIS-Familie: Amt Landschaft Sylt und Gemeinde Sylt. Anders als die fuenf
bestehenden Familien liefert diese Quelle reines JSON ueber ein offenes API
(`/api.php`) — es gibt hier also nichts zu parsen ausser Feldern. Die Fixtures
sind echte API-Antworten vom 2026-08-24 (Amt Landschaft Sylt).

Kein Netz: alle Parser sind reine Funktionen ueber den JSON-Antworten.
"""
import os
import json

import adapter_gremieninfo as GI

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _fix(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1) Vorlagen-Suche: die Trefferliste traegt bereits alles, was der Index braucht
# ---------------------------------------------------------------------------
def test_suche_liefert_vorlagen_mit_nummer_art_und_pdf():
    treffer = GI.parse_vorlagen_suche(_fix("gremieninfo_suche_vorlagen.json"))

    assert len(treffer) == 15
    v = treffer[0]
    assert v["source_id"] == "2026122108100026"
    assert v["vorlagennummer"] == "2026/FB4H/0046"
    assert v["vorlagenart"] == "Beschlussvorlage"
    assert v["betreff"].startswith("Beratung und Beschlussfassung zur Anwendung")
    assert v["freigabedatum"] == "2026-08-21"
    assert v["pdf_url"].startswith("https://amt-sylt.gremien.info/api.php?")


# ---------------------------------------------------------------------------
# 2) Vorlagendetail: Federfuehrung, Anlagen und Beratungsfolge
# ---------------------------------------------------------------------------
def test_detail_liefert_federfuehrung_anlagen_und_beratungsfolge():
    det = GI.parse_vorlage_detail(_fix("gremieninfo_vorlage.json"))

    assert det["dienststelle"].startswith("Fachbereich 4 Umwelt und Bauen")

    # Vorlage zuerst, danach die vier Anlagen in Quellen-Reihenfolge.
    docs = det["dokumente"]
    assert [d["rolle"] for d in docs] == ["vorlage"] + ["anlage"] * 4
    assert docs[0]["quelle_doc_id"] == "2026140405100009|4"
    assert docs[0]["pdf_url"].startswith("https://amt-sylt.gremien.info/api.php?")
    assert docs[1]["label"] == "bpl_wes_069-06_foer_Bet_Anschreiben"
    assert docs[1]["quelle_doc_id"] == "2026140405100009|20260504111137-1.pdf||13"

    # Die Beratungsfolge traegt den AUSGESCHRIEBENEN Gremiumnamen, nicht das
    # Kuerzel "WE-BA" — nur der passt auf die Namen in gremien.json.
    assert det["beratungen"] == [{
        "gremium": "Wenningstedt-Braderup Bauausschuss",
        "sitzungsdatum": "2026-06-01",
        "status": "verhandelt",
        "beschluss": None,
        "oeffentlich": 1,
    }]


def test_detail_ohne_anlagen_und_ohne_beratung_bleibt_leer():
    """Eine Vorlage ganz ohne Anlagen/Stationen darf nicht werfen."""
    det = GI.parse_vorlage_detail({"id": "1", "documentUrl": "u",
                                   "compositeId": "1|4"})
    assert det["dienststelle"] is None
    assert det["beratungen"] == []
    assert [d["rolle"] for d in det["dokumente"]] == ["vorlage"]


# ---------------------------------------------------------------------------
# 3) Koerperschaften: aus ihnen kommen Gremiumname UND Kommune
# ---------------------------------------------------------------------------
def test_koerperschaften_liefern_gremium_und_kommune():
    cfg = GI.CITIES["amtsylt"]
    karte = GI.gremien_karte(_fix("gremieninfo_koerperschaften.json"),
                             {"Gem-We-Bra": _fix("gremieninfo_koerperschaft.json")},
                             cfg)

    assert karte["WE-BA"]["name"] == "Wenningstedt-Braderup Bauausschuss"
    assert karte["WE-BA"]["kommune"] == "Gemeinde Wenningstedt-Braderup (Sylt)"


def test_verbaende_zaehlen_zum_amt_nicht_zu_einer_gemeinde():
    """Schulverband/Zweckverband sind keine Kommune — sie gehoeren zum Portal.

    Sonst stuende im Explorer-Filter neben den Gemeinden ein „Schulverband
    Norddoerfer" als eigene Kommune."""
    cfg = CFG = GI.CITIES["amtsylt"]
    koerper = {"id": "SVND", "name": "Schulverband Norddörfer",
               "committees": [{"id": "SVND-VV", "name": "Verbandsversammlung"}]}
    karte = GI.gremien_karte([{"id": "SVND", "name": "Schulverband Norddörfer"}],
                             {"SVND": koerper}, CFG)
    assert karte["SVND-VV"]["kommune"] == cfg["stadt"]


# ---------------------------------------------------------------------------
# 4) Kalender: EIN Request traegt Termin, Uhrzeit, Ort und Protokoll-Stand
# ---------------------------------------------------------------------------
def test_kalender_liefert_sitzungen_mit_uhrzeit_und_ort():
    karte = {"WE-BA": {"name": "Wenningstedt-Braderup Bauausschuss",
                       "kommune": "Gemeinde Wenningstedt-Braderup (Sylt)"}}
    sitzungen = GI.parse_kalender(_fix("gremieninfo_kalender.json"), karte)

    s = next(s for s in sitzungen if s["source_id"] == "2026-WE-BA-218")
    assert s["gremium"] == "Wenningstedt-Braderup Bauausschuss"
    assert s["kommune"] == "Gemeinde Wenningstedt-Braderup (Sylt)"
    assert s["sitzungsdatum"] == "2026-06-01"
    assert s["uhrzeit"] == "19:00:00"
    assert "Strandstraße 25" in s["ort"] and "25996" in s["ort"]
    assert s["hat_protokoll"] is True


def test_fraktionssitzungen_fallen_raus():
    """Fraktionssitzungen sind parteiinterne Termine, keine Gremiensitzungen.

    Belegt am Live-Bestand (2026-08-24): Gemeinde Sylt fuehrt 112 davon in 13
    Monaten, und **keine einzige** traegt eine Niederschrift. Im Sitzungsindex
    waeren sie 112 leere Eintraege."""
    daten = {"meetings": [
        {"nummer": "ni_A", "datum": "2026-06-01", "gremium_1": "X",
         "fraktionssitzung": "0", "beginn": "18:00:00"},
        {"nummer": "2025-SSW-210", "datum": "2026-06-02", "gremium_1": "SSW",
         "fraktionssitzung": "1", "beginn": "18:00:00"},
    ]}
    assert [s["source_id"] for s in GI.parse_kalender(daten, {})] == ["A"]


def test_ohne_gremienkarte_bleibt_das_kuerzel_stehen():
    """Faellt der Karten-Abruf aus, ist das Kuerzel besser als gar kein Gremium —
    aber der Sitzungstitel taugt nicht: er steht im Genitiv („Sitzung des
    Bauausschusses der Gemeinde …") und trifft kein Gremium in gremien.json."""
    daten = {"meetings": [{"nummer": "ni_A", "datum": "2026-06-01",
                           "gremium_1": "WE-BA", "fraktionssitzung": "0",
                           "titel": "35. Sitzung des Bauausschusses der Gemeinde …"}]}
    s = GI.parse_kalender(daten, {})[0]
    assert s["gremium"] == "WE-BA"


# ---------------------------------------------------------------------------
# 5) Sitzungsdokumente: Doktyp kommt aus der TYP-ID, nicht aus dem Label
# ---------------------------------------------------------------------------
def test_sitzungsdokumente_werden_ueber_die_typ_id_klassifiziert():
    docs = GI.parse_sitzungsdokumente(_fix("gremieninfo_sitzung.json"))
    nach_typ = {d["doktyp"]: d for d in docs}

    assert set(nach_typ) == {"einladung", "protokoll", "protokollauszug"}
    assert nach_typ["protokoll"]["quelle_doc_id"] == "2026-WE-BA-218|8"
    assert nach_typ["protokoll"]["freigabedatum"] == "2026-06-05"
    assert nach_typ["einladung"]["freigabedatum"] == "2026-05-19"
    assert nach_typ["protokoll"]["pdf_url"].startswith("https://")


def test_auszuege_haengen_am_top_und_tragen_die_vorlagennummer():
    """Der Auszug ist das Protokoll EINES Punktes. Bei more! rubin haengt er am
    Tagesordnungspunkt, und der nennt die Vorlage — praeziser als jede
    Textheuristik (vgl. `protokollauszug.vorlage_fuer_auszug`)."""
    docs = GI.parse_sitzungsdokumente(_fix("gremieninfo_sitzung.json"))
    ausz = [d for d in docs if d["doktyp"] == "protokollauszug"]

    assert ausz, "die Sitzung traegt Auszuege am TOP"
    assert all(d["quelle_doc_id"] for d in ausz)
    # Echte Vorlagen tragen eine lange Id; „80"/„10000" sind Standard-TOPs ohne
    # Vorlage und duerfen keine Zuordnung vortaeuschen.
    assert all(d["vorlage_source_id"] is None or len(d["vorlage_source_id"]) >= 10
               for d in ausz)
    mit_vorlage = [d for d in ausz if d["vorlage_source_id"]]
    assert mit_vorlage and mit_vorlage[0]["vorlage_source_id"] == "2026140405100009"


def test_typen_von_vorlage_und_anlage_sind_keine_sitzungsdokumente():
    """Am TOP haengen auch Vorlage (4) und Anlagen (13/14) — die gehoeren zur
    Vorlage, nicht zur Sitzung, und wuerden sonst doppelt erfasst."""
    sitzung = {
        "nummer": "ni_X",
        "agenda_items": [{"vorlagennummer": "2026140405100009", "documents": [
            {"compositeId": "a|4", "documentUrl": "u",
             "documentType": {"id": 4, "name": "Vorlage"}},
            {"compositeId": "a|13", "documentUrl": "u",
             "documentType": {"id": 13, "name": "Vorlagen-Anlage"}},
            {"compositeId": "a|14", "documentUrl": "u",
             "documentType": {"id": 14, "name": "TOP-Anlage"}},
        ]}],
    }
    assert GI.parse_sitzungsdokumente(sitzung) == []


# ---------------------------------------------------------------------------
# 6) Tagesordnung
# ---------------------------------------------------------------------------
def test_tagesordnung_im_b1_schema():
    tops = GI.parse_tagesordnung(_fix("gremieninfo_sitzung.json"))

    assert len(tops) == 13
    assert tops[0]["nummer"] == "1"
    assert tops[0]["betreff"].startswith("Begrüßung")
    assert tops[0]["reihenfolge"] == 0
    # Standard-TOPs tragen Platzhalter-Nummern (80, 10000, 22) — keine Vorlage.
    assert tops[0]["vorlage_source_id"] is None

    mit = [t for t in tops if t["vorlage_source_id"]]
    assert mit and mit[0]["vorlage_source_id"] == "2026140405100009"


# ---------------------------------------------------------------------------
# 7) Gremium + Mitglieder (Stammdaten)
# ---------------------------------------------------------------------------
def test_gremium_liefert_mitglieder_mit_fraktion_und_funktion():
    g = GI.parse_gremium(_fix("gremieninfo_gremium.json"))

    assert g["name"] == "Wenningstedt-Braderup Bauausschuss"
    assert g["kommune"] == "Gemeinde Wenningstedt-Braderup (Sylt)"

    nach_id = {m["source_id"]: m for m in g["mitglieder"]}
    assert nach_id["433"]["name"] == "Kristian Klasen"
    assert nach_id["433"]["fraktion"] == "Bündnis für Wenningstedt-Braderup"

    # Der Vorsitz steht NICHT an der Person, sondern als `chairman_id` am
    # Gremium — sonst bliebe er unsichtbar, wo die Funktionsspalte leer ist.
    vorsitz = nach_id["431"]
    assert "Ausschussvorsitzender" in (vorsitz["rolle"] or "")


def test_mitglieder_ohne_funktion_bekommen_die_rolle_mitglied():
    """Die Funktionsspalte ist bei more! rubin oft leer. „Mitglied" ist dann die
    Wahrheit, `None` waere in der Gremien-Tabelle eine Luecke."""
    g = GI.parse_gremium({"id": "X", "name": "X", "chairman_id": None, "factions": [
        {"name": "CDU", "members": [
            {"Personalnummer": "9", "fullName": "Anna Beispiel", "funktion": ""}]}]})
    assert g["mitglieder"][0]["rolle"] == "Mitglied"


def test_das_feld_funktion_an_der_person_ist_der_titel_nicht_die_rolle():
    """Falle der Quelle: `member.funktion` traegt den akademischen Grad
    („Dipl. Ing."), die Rolle im Gremium steht allein in `pivot.funktion`.
    Verwechselt man beides, steht in der Gremien-Tabelle ein Doktortitel als
    Funktion — und kein einziger Vorsitz."""
    g = GI.parse_gremium({"id": "X", "name": "X", "chairman_id": None, "factions": [
        {"name": "Grüne", "members": [{
            "Personalnummer": "379", "fullName": "Katrin Thies",
            "funktion": "Dipl. Ing.",
            "pivot": {"funktion": "-\tGemeindevertreter/in;1. Stellv. BGM/in"},
        }]}]})
    m = g["mitglieder"][0]
    assert m["titel"] == "Dipl. Ing."
    # „Gemeindevertreter/in" bleibt EIN Wort — nur der Strichpunkt trennt.
    assert m["rolle"] == "Gemeindevertreter/in, 1. Stellv. BGM/in"


def test_schraegstrich_mit_leerzeichen_trennt_zwei_rollen():
    g = GI.parse_gremium({"id": "X", "name": "X", "chairman_id": None, "factions": [
        {"name": "F", "members": [{"Personalnummer": "1", "fullName": "A B",
                                   "pivot": {"funktion": "Gemeindevertreter / Ausschussvorsitzender"}}]}]})
    assert g["mitglieder"][0]["rolle"] == "Gemeindevertreter, Ausschussvorsitzender"


def test_die_sitzungs_id_ueberlebt_das_eintreffen_der_niederschrift():
    """FALLE der Quelle: sobald eine Niederschrift vorliegt, bekommt `nummer`
    den Praefix `ni_` („2026-WE-BA-218" -> „ni_2026-WE-BA-218") und `nummer_si`
    traegt erst dann die Original-Nummer (vorher `null`).

    Genau der Uebergang, um den es dem Projekt geht — Protokolle erscheinen
    Wochen nach der Sitzung. Nimmt man `nummer` roh als `source_id`, liegt
    dieselbe Sitzung danach ein ZWEITES Mal in GCS und im Index: einmal mit
    Einladung, einmal mit Protokoll. Der Anker ist deshalb die Nummer OHNE
    Praefix — den Detail-Abruf nimmt die API in beiden Schreibweisen an
    (live gegengeprueft 2026-08-24)."""
    vorher = {"meetings": [{"nummer": "2026-WE-BA-218", "nummer_si": None,
                            "datum": "2026-06-01", "gremium_1": "WE-BA",
                            "fraktionssitzung": "0", "niederschrift_status": False}]}
    nachher = {"meetings": [{"nummer": "ni_2026-WE-BA-218", "nummer_si": "2026-WE-BA-218",
                             "datum": "2026-06-01", "gremium_1": "WE-BA",
                             "fraktionssitzung": "0", "niederschrift_status": True}]}

    a = GI.parse_kalender(vorher, {})[0]
    b = GI.parse_kalender(nachher, {})[0]
    assert a["source_id"] == b["source_id"] == "2026-WE-BA-218"
    assert a["hat_protokoll"] is False and b["hat_protokoll"] is True


def test_die_gremienkarte_schlaegt_den_rohen_koerperschaftsnamen():
    """`parse_gremium` liest den rohen Namen der Koerperschaft; erst die Karte
    wendet die Verbands-Regel an. Ohne diesen Vorrang stuende
    „Abwasserzweckverband Sylt" als eigene Kommune im Explorer-Filter."""
    cfg = GI.CITIES["gemeindesylt"]
    roh = GI.parse_gremium({"id": "VV-ABW", "name": "Verbandsversammlung",
                            "chairman_id": None, "factions": [],
                            "parent_organization": {"id": "Ab-Zw-V",
                                                    "name": "Abwasserzweckverband Sylt"}})
    assert roh["kommune"] == "Abwasserzweckverband Sylt"
    assert GI.kommune_aus_koerperschaft("Abwasserzweckverband Sylt", cfg) == "Gemeinde Sylt"


def test_auch_die_dokument_id_ueberlebt_das_eintreffen_der_niederschrift():
    """Dieselbe Falle eine Ebene tiefer: die `compositeId` eines
    Sitzungsdokuments traegt die Sitzungsnummer — und damit ab dem Protokoll
    ebenfalls das `ni_`. Live gegengeprueft 2026-08-24 an derselben Art
    Dokument: ohne Niederschrift `2026-Hoe-BA-153|1`, mit `ni_2026-Ka-GV-112|1`.

    Der Objekt-Key in GCS traegt diese Id (`s3util.sitzungsdok_key`), und die
    GCS-Existenz IST der Dedup. Ungestrippt laege jede Einladung nach dem
    Eintreffen des Protokolls ein zweites Mal im Bucket — und damit doppelt in
    der Volltextsuche, die den Bucket enumeriert."""
    vorher = {"nummer": "2026-Hoe-BA-153", "documents": [
        {"compositeId": "2026-Hoe-BA-153|1", "documentUrl": "u",
         "documentType": {"id": 1, "name": "Bekanntmachung"}}]}
    nachher = {"nummer": "ni_2026-Hoe-BA-153", "documents": [
        {"compositeId": "ni_2026-Hoe-BA-153|1", "documentUrl": "u",
         "documentType": {"id": 1, "name": "Bekanntmachung"}}]}

    a = GI.parse_sitzungsdokumente(vorher)[0]
    b = GI.parse_sitzungsdokumente(nachher)[0]
    assert a["quelle_doc_id"] == b["quelle_doc_id"] == "2026-Hoe-BA-153|1"


def test_papenburg_meldet_je_mitglied_ob_ein_foto_existiert():
    """Papenburg führt Portraits (36 von 38 Ratsmitgliedern, 2026-09-23 live
    gemessen); die Sylt-Portale stehen durchgehend auf `hasImage: "0"`. Das Bild
    selbst kommt über `foto_url`, die Gremium-Antwort trägt nur das Flag."""
    g = GI.parse_gremium(_fix("gremieninfo_gremium_papenburg.json"))
    nach_id = {m["source_id"]: m for m in g["mitglieder"]}
    assert nach_id["200"]["hat_foto"] is True
    assert nach_id["390"]["hat_foto"] is False
    assert sum(m["hat_foto"] for m in g["mitglieder"]) == 36


def test_foto_url_zeigt_auf_den_bild_endpunkt_des_portals():
    assert GI.foto_url(GI.CITIES["papenburg"], "200") == \
        "https://papenburg.gremien.info/api.php?id=258&user_id=200&action=view"


def test_fehlendes_oder_anders_getyptes_hasimage_ist_kein_nein():
    """Nur ein ausdrückliches Nein belegt, dass eine Person kein Bild hat; darauf
    löscht der Personen-Lauf ihre Kopie. Ein fehlendes Feld oder ein Bool nach
    einem Update der Quelle darf nicht als Nein gelesen werden."""
    def hat(wert, **extra):
        p = {"Personalnummer": "1", "fullName": "A B", **extra}
        if wert is not ...:
            p["hasImage"] = wert
        g = GI.parse_gremium({"id": "X", "name": "X", "factions": [{"name": "F", "members": [p]}]})
        return g["mitglieder"][0]["hat_foto"]
    assert hat("1") is True and hat(1) is True and hat(True) is True
    assert hat("0") is False and hat(0) is False and hat(False) is False
    assert hat(...) is None and hat(None) is None


def test_ein_vorsitz_gegen_die_chairman_id_zaehlt_nicht():
    """Uetersen, Bau-, Umwelt- und Stadtentwicklungsausschuss (api.php?id=
    committees&action=get&committee_id=BUuS, 2026-09-28): `chairman_id` ist
    805 (Fabian Sommer), `pivot.funktion` nennt aber auch bei 518 (Matthias
    Nowatzki, Vorsitzender des Hauptausschusses) „Vorsitzender". Das Gremium
    hat einen Vorsitz, und die Quelle sagt am Gremium selbst, wer es ist."""
    g = GI.parse_gremium({"id": "BUuS", "name": "BUuS", "chairman_id": 805, "factions": [
        {"name": "SPD", "members": [
            {"Personalnummer": "805", "fullName": "Sommer, Fabian",
             "pivot": {"funktion": "Vorsitzender"}},
            {"Personalnummer": "518", "fullName": "Nowatzki, Matthias",
             "pivot": {"funktion": "Vorsitzender"}},
            {"Personalnummer": "7", "fullName": "Muster, Erika",
             "pivot": {"funktion": "stellv. Vorsitzende"}}]}]})
    nach_id = {m["source_id"]: m for m in g["mitglieder"]}
    assert nach_id["805"]["rolle"] == "Vorsitzender"
    assert nach_id["518"]["rolle"] == "Mitglied"
    assert nach_id["7"]["rolle"] == "stellv. Vorsitzende"


def test_ohne_chairman_id_bleibt_der_vorsitz_aus_der_funktion():
    g = GI.parse_gremium({"id": "X", "name": "X", "chairman_id": None, "factions": [
        {"name": "F", "members": [{"Personalnummer": "1", "fullName": "A B",
                                   "pivot": {"funktion": "Vorsitzender"}}]}]})
    assert g["mitglieder"][0]["rolle"] == "Vorsitzender"


def test_uetersen_name_kommt_aus_vorname_und_name():
    """Uetersen (api.php?id=committees&action=get, 2026-09-29) schreibt
    `fullName` als „Name, Vorname, Titel": „Woschei, Dirk, Bürgermeister ".
    Der Komma-Tausch machte daraus „Dirk, Woschei". Die Quelle liefert
    `Vorname` und `Name` getrennt; ein akademischer Grad bleibt vorn stehen."""
    g = GI.parse_gremium({"id": "18", "name": "Ratsversammlung", "chairman_id": 668, "factions": [
        {"name": "", "members": [
            {"Personalnummer": 619, "fullName": "Woschei, Dirk, Bürgermeister ",
             "Vorname": "Dirk", "Name": "Woschei", "Titel": "Bürgermeister",
             "pivot": {"funktion": "Mitglied"}},
            {"Personalnummer": 1, "fullName": "Mönch, Johanna, Dr. ",
             "Vorname": "Johanna", "Name": "Mönch", "Titel": "Dr.",
             "pivot": {"funktion": ""}},
            {"Personalnummer": 668, "fullName": "Engels, Rudolf, Bürgervorsteher ",
             "Vorname": "Rudolf", "Name": "Engels", "Titel": "Bürgervorsteher",
             "pivot": {"funktion": ""}},
            {"Personalnummer": 2, "fullName": "Claus  Hansen ", "Vorname": "Claus ",
             "Name": "Hansen ", "Titel": ""}]}]})
    nach_id = {m["source_id"]: m for m in g["mitglieder"]}
    assert nach_id["619"]["name"] == "Dirk Woschei"
    assert nach_id["1"]["name"] == "Dr. Johanna Mönch"
    assert nach_id["668"]["name"] == "Rudolf Engels"
    assert nach_id["2"]["name"] == "Claus Hansen"


def test_ein_amt_im_feld_titel_wird_zur_rolle():
    """Der Bürgermeister von Uetersen sitzt in der Ratsversammlung als
    „Mitglied" ohne Stimmrecht; sein Amt steht nur im Feld `Titel`. Ohne es
    zeigte das Profil „Vorsitzender" (eines Ausschusses) als höchstes Amt."""
    g = GI.parse_gremium({"id": "18", "name": "Ratsversammlung", "chairman_id": 668, "factions": [
        {"name": "", "members": [
            {"Personalnummer": 619, "fullName": "Woschei, Dirk, Bürgermeister ",
             "Vorname": "Dirk", "Name": "Woschei", "Titel": "Bürgermeister",
             "pivot": {"funktion": "Mitglied"}},
            {"Personalnummer": 668, "fullName": "Engels, Rudolf, Bürgervorsteher ",
             "Vorname": "Rudolf", "Name": "Engels", "Titel": "Bürgervorsteher"},
            {"Personalnummer": 5, "fullName": "Dr.  Manfred Napp", "Vorname": "Manfred",
             "Name": "Napp", "Titel": "Dr."}]}]})
    nach_id = {m["source_id"]: m for m in g["mitglieder"]}
    assert nach_id["619"]["rolle"] == "Mitglied, Bürgermeister"
    assert nach_id["668"]["rolle"] == "Vorsitz, Bürgervorsteher"
    assert nach_id["5"]["rolle"] == "Mitglied"


def test_ohne_vorname_bleibt_der_volle_name():
    g = GI.parse_gremium({"id": "X", "name": "X", "chairman_id": None, "factions": [
        {"name": "F", "members": [{"Personalnummer": "1", "fullName": "Anna Beispiel"}]}]})
    assert g["mitglieder"][0]["name"] == "Anna Beispiel"


def test_suche_folgt_der_vorlagenart_karte():
    cfg = dict(GI.CITIES["papenburg"], vorlagenart_karte={"Beschlussvorlage": "Mitteilungsvorlage"})
    treffer = GI.parse_vorlagen_suche(_fix("gremieninfo_suche_vorlagen.json"), cfg)
    assert {v["vorlagenart"] for v in treffer} == {"Mitteilungsvorlage"}
