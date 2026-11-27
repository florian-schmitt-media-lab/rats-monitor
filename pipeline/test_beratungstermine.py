"""Tests für die Termin-Auflösung der Beratungsfolge (beratungstermine.py).

Reine Funktionen, kein Netz: die Karten kommen als Daten herein, damit die
Regeln („leer nie über gefüllt", „bei Mehrdeutigkeit kein Treffer") an
Beispielen festgenagelt sind.
"""
import beratungstermine as BT


# ---------------------------------------------------------------------------
# Karte aus dem Sitzungskalender (data/sitzungen.json -> tops[].vorlage_id)
# ---------------------------------------------------------------------------
def _sitzung(sid, datum, gremium, tops):
    return {"id": sid, "slug": sid.split(":")[0], "sitzungsdatum": datum,
            "gremium": gremium, "tops": tops}


def test_termine_aus_tagesordnung_bindet_vorlage_und_gremium_an_den_termin():
    """Der Sitzungskalender kennt künftige Termine samt Tagesordnung. Ein TOP mit
    aufgelöster Vorlage sagt: DIESE Vorlage steht an DIESEM Tag in DIESEM Gremium."""
    karte = BT.termine_aus_tagesordnung([
        _sitzung("oparla:9135209", "2026-08-27", "Ausschuss für Bauen und Planen",
                 [{"vorlage_id": "oparla:9148373"}, {"vorlage_id": None}]),
    ])
    assert karte == {("oparla:9148373", "ausschuss für bauen und planen"):
                     "2026-08-27"}


def test_termine_aus_tagesordnung_streift_das_sitzung_des_praefix():
    """Manche Quellen nennen das Gremium als 'Sitzung des …' — die Beratungsfolge
    nennt es blank. Ohne Angleichung träfe der Schlüssel nie."""
    karte = BT.termine_aus_tagesordnung([
        _sitzung("lkos:1540", "2026-06-29", "Sitzung des Kreistages des Landkreises Osnabrück",
                 [{"vorlage_id": "lkos:3974"}]),
    ])
    assert karte == {("lkos:3974", "kreistages des landkreises osnabrück"): "2026-06-29"}


def test_termine_aus_tagesordnung_verwirft_mehrdeutige_paare():
    """Dieselbe Vorlage zweimal im selben Gremium (1./2. Lesung) — dann sagt der
    Name nicht, welcher Termin gemeint ist. Lieber kein Datum als ein falsches."""
    karte = BT.termine_aus_tagesordnung([
        _sitzung("oparla:1", "2026-08-27", "Rat", [{"vorlage_id": "oparla:9"}]),
        _sitzung("oparla:2", "2026-09-24", "Rat", [{"vorlage_id": "oparla:9"}]),
    ])
    assert karte == {}


# ---------------------------------------------------------------------------
# fuelle_termine: die Karten auf einen Sidecar-Record anwenden
# ---------------------------------------------------------------------------
def _rec(beratungen, rid="oparla:9148373"):
    return {"id": rid, "slug": "oparla", "source_id": rid.split(":")[1],
            "beratungen": beratungen}


def test_fuelle_termine_loest_ueber_consultation_und_meeting_auf():
    rec = _rec([
        {"gremium": "Rat", "sitzungsdatum": None, "_consultation": "c/1", "_meeting": None},
        {"gremium": "VA", "sitzungsdatum": None, "_consultation": "c/2", "_meeting": "m/9"},
    ])
    n = BT.fuelle_termine(rec, {"c/1": "2026-02-26", "m/9": "2026-03-05"}, {})
    assert n == 2
    assert [b["sitzungsdatum"] for b in rec["beratungen"]] == ["2026-02-26", "2026-03-05"]


def test_fuelle_termine_ruehrt_ein_vorhandenes_datum_nicht_an():
    """Leer darf nie über gefüllt: die Adapter-Wahrheit steht über jeder Karte."""
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": "2026-01-01", "_consultation": "c/1"}])
    assert BT.fuelle_termine(rec, {"c/1": "2026-02-26"}, {}) == 0
    assert rec["beratungen"][0]["sitzungsdatum"] == "2026-01-01"


def test_fuelle_termine_nutzt_den_kalender_wenn_die_url_karte_nichts_hat():
    """Der cc-eGov-Rückwärts-Join sieht nur vergangene Sitzungen. Für den künftigen
    Termin bleibt der Sitzungskalender — und der ist der journalistisch wichtige."""
    rec = _rec([{"gremium": "Ausschuss für Bauen und Planen",
                 "sitzungsdatum": None, "_consultation": "c/1", "_meeting": None}])
    n = BT.fuelle_termine(rec, {}, {
        ("oparla:9148373", "ausschuss für bauen und planen"): "2026-08-27"})
    assert n == 1
    assert rec["beratungen"][0]["sitzungsdatum"] == "2026-08-27"


def test_fuelle_termine_ueberspringt_den_kalender_bei_zwei_stationen_im_selben_gremium():
    """Zwei Lesungen im selben Gremium: der Kalender-Weg kann nicht sagen, welche
    Station gemeint ist. Die URL-Karte darf trotzdem beide bedienen."""
    rec = _rec([
        {"gremium": "Rat", "sitzungsdatum": None, "_consultation": "c/1"},
        {"gremium": "Rat", "sitzungsdatum": None, "_consultation": "c/2"},
    ])
    top = {("oparla:9148373", "rat"): "2026-08-27"}
    assert BT.fuelle_termine(rec, {}, top) == 0
    assert BT.fuelle_termine(rec, {"c/2": "2026-09-24"}, top) == 1
    assert [b["sitzungsdatum"] for b in rec["beratungen"]] == [None, "2026-09-24"]


def test_fuelle_termine_ohne_beratungen_ist_ein_no_op():
    rec = _rec([])
    assert BT.fuelle_termine(rec, {"c/1": "2026-02-26"}, {}) == 0


# ---------------------------------------------------------------------------
# uebernehmen: Schutzregel fuer das Neu-Einlesen einer Beratungsfolge
# ---------------------------------------------------------------------------
def test_uebernehmen_ersetzt_eine_falsche_folge_durch_die_frisch_gelesene():
    alt = [{"gremium": "Kreisausschuss", "sitzungsdatum": None},
           {"gremium": "Kreisausschusses", "sitzungsdatum": "2026-06-22"}]
    neu = [{"gremium": "Kreisausschuss", "sitzungsdatum": "2026-06-22"}]
    assert BT.uebernehmen(alt, neu) is True


def test_uebernehmen_lehnt_eine_leere_folge_ab():
    """Ein Lese-Fehler an der Quelle sieht aus wie 'keine Beratungsfolge'. Eine
    gefüllte Folge darf davon nie geleert werden — sonst löscht ein einziger
    kaputter Lauf die Beratungsfolge des ganzen Bestands."""
    assert BT.uebernehmen([{"gremium": "Rat", "sitzungsdatum": "2026-06-22"}], []) is False
    assert BT.uebernehmen([], []) is False


def test_uebernehmen_lehnt_unveraendertes_ab():
    """Kein Schreiben ohne Änderung: spart Sidecar-Writes und Index-Generationen."""
    b = [{"gremium": "Rat", "sitzungsdatum": "2026-06-22"}]
    assert BT.uebernehmen(b, [dict(b[0])]) is False


def test_uebernehmen_fuellt_eine_leere_folge_sehr_wohl():
    assert BT.uebernehmen([], [{"gremium": "Rat", "sitzungsdatum": "2026-06-22"}]) is True


# ---------------------------------------------------------------------------
# Karte aus den ROH-Meetings (TOP-Name -> Vorlage), für cc-eGov/Musterstadt
# ---------------------------------------------------------------------------
# Warum es diese zweite Meeting-Karte gibt: der Rückwärts-Join über
# `agendaItem.consultation` (adapter_oparl.termin_map) trägt bei cc-eGov erst,
# wenn die Sitzung nachbereitet ist: an frischen Tagesordnungspunkten fehlt die
# Referenz, an älteren Sitzungen steht sie durchgehend. Genau die frischen
# Beratungen sind die journalistisch interessanten. Der TOP-Name IST dort der
# Betreff der Vorlage — dieselbe Brücke, die der Kalender-Job schon nutzt.
import top_verknuepfung as TV


def _index(*vorlagen):
    return TV.baue_index([{"id": f"oparla:{sid}", "slug": "oparla",
                           "source_id": sid, "vorlagennummer": nr, "betreff": bt}
                          for sid, nr, bt in vorlagen])


def _meeting(start, orgs, tops, **extra):
    return {"start": start, "organization": list(orgs),
            "agendaItem": [dict(t) for t in tops], **extra}


ORG_RAT = "https://oparl-a.example.org/oparl/organizations/gr/1000001"
ORGMAP = {ORG_RAT: "Rat der Stadt Musterstadt"}


def test_termine_aus_meetings_bruecke_ist_der_top_name():
    """cc-eGov nennt am frischen Tagesordnungspunkt keine consultation. Der
    TOP-Name ist wörtlich der Betreff der Vorlage — darüber kommt der Termin."""
    karte = BT.termine_aus_meetings(
        [_meeting("2026-06-30T17:00:00+02:00", [ORG_RAT],
                  [{"name": "Einrichtung eines Jugendtreffs"},
                   {"name": "Feststellung der Beschlussfähigkeit"}])],
        _index(("9149565", "DS/2026/8169-01", "Einrichtung eines Jugendtreffs")),
        "oparla", ORGMAP)
    assert karte == {("oparla:9149565", "rat der stadt musterstadt"): "2026-06-30"}


def test_termine_aus_meetings_nimmt_den_gremiumsnamen_aus_der_orgmap():
    """Der Sitzungsname trägt Genitiv und Sitzungszähler ('Sitzung des Rates der
    Stadt Musterstadt (7)') — die Beratungsfolge nennt das Gremium. Nur der Name
    aus der Organisation passt auf beide Seiten."""
    karte = BT.termine_aus_meetings(
        [_meeting("2026-06-30", [ORG_RAT], [{"name": "Jugendtreff"}],
                  name="Sitzung des Rates der Stadt Musterstadt (7)")],
        _index(("9149565", "DS/2026/8169-01", "Jugendtreff")), "oparla", ORGMAP)
    assert list(karte) == [("oparla:9149565", "rat der stadt musterstadt")]


def test_termine_aus_meetings_verwirft_einen_mehrdeutigen_betreff():
    """Zwei Vorlagen mit demselben Betreff — dann sagt der TOP-Name nicht, welche
    gemeint ist. Dieselbe Regel wie in top_verknuepfung: lieber kein Treffer."""
    karte = BT.termine_aus_meetings(
        [_meeting("2026-06-30", [ORG_RAT], [{"name": "Jahresbericht"}])],
        _index(("1", "DS/1", "Jahresbericht"), ("2", "DS/2", "Jahresbericht")),
        "oparla", ORGMAP)
    assert karte == {}


def test_termine_aus_meetings_verwirft_zwei_termine_im_selben_gremium():
    """1./2. Lesung im selben Gremium: der Gremiumsname ordnet den Termin nicht zu."""
    idx = _index(("1", "DS/1", "Haushaltssatzung"))
    karte = BT.termine_aus_meetings(
        [_meeting("2026-05-19", [ORG_RAT], [{"name": "Haushaltssatzung"}]),
         _meeting("2026-06-30", [ORG_RAT], [{"name": "Haushaltssatzung"}])],
        idx, "oparla", ORGMAP)
    assert karte == {}


def test_termine_aus_meetings_uebergeht_geloeschtes_und_undatiertes():
    idx = _index(("1", "DS/1", "Jugendtreff"))
    assert BT.termine_aus_meetings(
        [_meeting("2026-06-30", [ORG_RAT], [{"name": "Jugendtreff", "deleted": True}]),
         _meeting("", [ORG_RAT], [{"name": "Jugendtreff"}]),
         _meeting("2026-06-30", [ORG_RAT], [{"name": "Jugendtreff"}], deleted=True)],
        idx, "oparla", ORGMAP) == {}


def test_termine_aus_meetings_bleibt_bei_fremden_dialekten_leer():
    """Der Betreff-Rückfall ist bewusst nur für cc-eGov frei (TV.BETREFF_SLUGS).
    RIM hängt die Sitzung direkt an die consultation — dort wäre
    ein gleichlautender Betreff aus einem anderen Jahr ein Risiko ohne Gewinn."""
    idx = TV.baue_index([{"id": "oparlb:7", "slug": "oparlb", "source_id": "7",
                          "vorlagennummer": "DS/1", "betreff": "Jugendtreff"}])
    assert BT.termine_aus_meetings(
        [_meeting("2026-06-30", [ORG_RAT], [{"name": "Jugendtreff"}])],
        idx, "oparlb", ORGMAP) == {}


# ---------------------------------------------------------------------------
# Ergebnis über den TOP-Namen — für Tagesordnungspunkte ohne consultation
# ---------------------------------------------------------------------------
# Fall: ein TOP trägt `result: "vertagt"`, aber KEINE consultation-Referenz. Der Join über
# die consultation (adapter_oparl.ergebnis_map) sieht ihn nie, und die Station
# stand weiter mit der bloßen Beratungsart „Entscheidung" da.
ORG_BAU = "https://oparl-a.example.org/oparl/organizations/gr/9101023"
ORGMAP_BAU = {ORG_BAU: "Ausschuss für Bauen und Planen"}
BRUECKE = "Neubau einer Radwegbrücke über den Mühlbach"


def test_ergebnisse_aus_meetings_bindet_das_ergebnis_an_gremium_und_tag():
    karte = BT.ergebnisse_aus_meetings(
        [_meeting("2023-11-28T18:00:00+01:00", [ORG_BAU],
                  [{"name": BRUECKE, "result": "vertagt"},
                   {"name": BRUECKE + " (Änderungsantrag der SPD-Fraktion)",
                    "result": "abgelehnt"}])],
        _index(("9118850", "DS/2023/8169", BRUECKE)), "oparla", ORGMAP_BAU)
    assert karte == {("oparla:9118850", "ausschuss für bauen und planen",
                      "2023-11-28"): "vertagt"}


def test_ergebnisse_aus_meetings_verwirft_zwei_verschiedene_ergebnisse_derselben_sitzung():
    """Zwei TOPs derselben Sitzung lösen auf dieselbe Vorlage auf und sagen
    Verschiedenes — welcher gilt, sagt der Name nicht. Lieber kein Label."""
    karte = BT.ergebnisse_aus_meetings(
        [_meeting("2023-11-28", [ORG_BAU],
                  [{"name": BRUECKE, "result": "vertagt"},
                   {"name": BRUECKE, "result": "ungeändert beschlossen"}])],
        _index(("9118850", "DS/2023/8169", BRUECKE)), "oparla", ORGMAP_BAU)
    assert karte == {}


def test_ergebnisse_aus_meetings_uebergeht_tops_ohne_ergebnis():
    karte = BT.ergebnisse_aus_meetings(
        [_meeting("2026-06-30", [ORG_BAU], [{"name": BRUECKE}, {"name": BRUECKE, "result": " "}])],
        _index(("9118850", "DS/2023/8169", BRUECKE)), "oparla", ORGMAP_BAU)
    assert karte == {}


def test_ergebnisse_aus_meetings_bleibt_bei_fremden_dialekten_leer():
    idx = TV.baue_index([{"id": "oparlb:7", "slug": "oparlb", "source_id": "7",
                          "vorlagennummer": "DS/1", "betreff": BRUECKE}])
    assert BT.ergebnisse_aus_meetings(
        [_meeting("2023-11-28", [ORG_BAU], [{"name": BRUECKE, "result": "vertagt"}])],
        idx, "oparlb", ORGMAP_BAU) == {}


# ---------------------------------------------------------------------------
# karten_bauen: EIN Meetings-Abruf, zwei Karten
# ---------------------------------------------------------------------------
def _rohe(mapping):
    def _f(session, since, cfg=None):
        return mapping.get(cfg["slug"], [])
    return _f


def test_karten_bauen_nimmt_nur_url_schluessel_des_eigenen_hosts(monkeypatch):
    """Die Karten aller OParl-Kommunen laufen in EIN Dict. Nennt eine Quelle die
    URL einer anderen Kommune, setzte sie dort einen Termin — und weil die zweite
    Kommune später iteriert, überschriebe sie sogar den ehrlichen Wert. Ein
    Schlüssel zählt deshalb nur unterhalb der eigenen API-Wurzel."""
    fremd = "https://oparl-b.example.org/webservice/oparl/v1.1/body/1/meeting/1"
    eigen = "https://oparl-a.example.org/oparl/meetings/9132648"
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _rohe({"oparla": [
        {"id": eigen, "start": "2026-02-26", "agendaItem": []},
        {"id": fremd, "start": "1999-01-01", "agendaItem": []},
    ]}))
    url_karte, top_karte, _, _, _, _ = BT.karten_bauen(object(), "2025-08-01", slugs=["oparla"])
    assert url_karte == {eigen: "2026-02-26"}
    assert top_karte == {}


def test_karten_bauen_uebergeht_eine_klemmende_kommune(monkeypatch):
    """Eine Kommune, deren API gerade klemmt, darf die andere nicht mitreißen."""
    def _teil(session, since, cfg=None):
        if cfg["slug"] == "oparla":
            raise RuntimeError("503")
        return [{"id": cfg["base"] + "meeting/1", "start": "2026-06-25", "agendaItem": []}]
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _teil)

    url_karte, _, _, _, _, _ = BT.karten_bauen(object(), "2025-08-01")
    assert list(url_karte.values()) == ["2026-06-25"]


def test_karten_bauen_baut_die_top_karte_nur_mit_index(monkeypatch):
    """Ohne Vorlagen-Index gibt es nichts zu verknüpfen — dann bleibt auch der
    orgmap-Abruf aus (ein Request weniger je Kommune)."""
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _rohe({"oparla": [
        {"id": "https://oparl-a.example.org/oparl/meetings/1",
         "start": "2026-06-30", "organization": [ORG_RAT],
         "agendaItem": [{"name": "Jugendtreff"}]},
    ]}))
    gerufen = []
    monkeypatch.setattr(BT.adapter_oparl, "org_name_map",
                        lambda s, cfg=None: gerufen.append(cfg["slug"]) or ORGMAP)

    _, ohne, _, _, _, _ = BT.karten_bauen(object(), "2025-08-01", slugs=["oparla"])
    assert ohne == {} and gerufen == []

    _, mit, _, _, _, _ = BT.karten_bauen(object(), "2025-08-01", slugs=["oparla"],
                                   index=_index(("9149565", "DS/1", "Jugendtreff")))
    assert mit == {("oparla:9149565", "rat der stadt musterstadt"): "2026-06-30"}
    assert gerufen == ["oparla"]


def test_karten_bauen_liefert_die_ergebnis_karte_aus_demselben_abruf(monkeypatch):
    """Der Termin und das Ergebnis stehen in derselben Antwort. Ein zweiter
    Abruf für das Ergebnis wäre verschenkt — deshalb zählt der Test die
    Aufrufe."""
    abrufe = []

    def _f(session, since, cfg=None):
        abrufe.append(cfg["slug"])
        return [{"id": "https://oparl-a.example.org/oparl/meetings/1",
                 "start": "2024-01-18",
                 "agendaItem": [{"consultation": "https://oparl-a.example.org/oparl/consultations/9",
                                 "result": "ungeändert beschlossen"}]}]
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _f)

    _, _, ergebnisse, _, _, _ = BT.karten_bauen(object(), "2025-08-01", slugs=["oparla"])
    assert ergebnisse == {
        "https://oparl-a.example.org/oparl/consultations/9":
            "ungeändert beschlossen"}
    assert abrufe == ["oparla"]


def test_karten_bauen_haelt_einen_fremden_host_auch_aus_der_ergebnis_karte(monkeypatch):
    fremd = "https://oparl-b.example.org/webservice/oparl/v1.1/body/1/consultation/1"
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _rohe({"oparla": [
        {"id": "https://oparl-a.example.org/oparl/meetings/1",
         "start": "2024-01-18",
         "agendaItem": [{"consultation": fremd, "result": "vertagt"}]},
    ]}))
    _, _, ergebnisse, _, _, _ = BT.karten_bauen(object(), "2025-08-01", slugs=["oparla"])
    assert ergebnisse == {}


def test_karten_bauen_haelt_den_abruf_fehler_im_befund_fest(monkeypatch):
    """Bisher verschwand ein 503 in einer print-Zeile, und der Deadman pingte
    trotzdem grün. Der Befund ist die Grundlage für `lauf_gesund`."""
    def _teil(session, since, cfg=None):
        if cfg["slug"] == "oparla":
            raise RuntimeError("503")
        return []
    monkeypatch.setattr(BT.adapter_oparl, "rohe_meetings_since", _teil)

    *_, befund = BT.karten_bauen(object(), "2025-08-01")
    assert "503" in befund["oparla"]["fehler"]
    assert befund["oparlb"]["fehler"] is None


# ---------------------------------------------------------------------------
# lauf_gesund: das eigene Leer-Signal des Passes
# ---------------------------------------------------------------------------
def _befund(**over):
    basis = {"meetings": 40, "mit_tops": 30, "termin_refs": 25, "ergebnis_refs": 20,
             "fehler": None, "ergebnis_am_top": True}
    return {"oparla": {**basis, **over}}


def test_lauf_gesund_bei_einem_normalen_lauf():
    assert BT.lauf_gesund({"befund": _befund()})


def test_lauf_gesund_auch_wenn_es_nichts_nachzutragen_gab():
    """Gemessen wird die KARTE, nicht der Ertrag: sind alle Felder längst
    gefüllt, trägt ein gesunder Lauf null nach."""
    assert BT.lauf_gesund({"befund": _befund(), "beratungen": 0, "ergebnisse": 0})


def test_lauf_ungesund_wenn_die_sitzungen_kommen_aber_kein_ergebnis_mehr():
    """Der Status-200-mit-null-Zeilen-Fall: Liste kommt, Tagesordnungen kommen,
    aber kein einziges `result` — umbenanntes Feld, umgebautes RIS."""
    assert not BT.lauf_gesund({"befund": _befund(ergebnis_refs=0)})


def test_lauf_ungesund_wenn_keine_einzige_termin_referenz_mehr_kommt():
    assert not BT.lauf_gesund({"befund": _befund(termin_refs=0)})


def test_lauf_ungesund_bei_einem_abruf_fehler():
    assert not BT.lauf_gesund({"befund": _befund(fehler="RuntimeError('503')")})


def test_lauf_gesund_schweigt_bei_zu_wenig_sitzungen():
    """Sommerpause, enges --since, frische Kommune: unter der Schwelle sagt
    eine leere Karte nichts aus."""
    assert BT.lauf_gesund({"befund": _befund(mit_tops=3, termin_refs=0, ergebnis_refs=0)})


def test_lauf_gesund_ignoriert_eine_kommune_ohne_ergebnis_am_top():
    """Eine OParl-Kommune, die das Ergebnis gar nicht führt, würde sonst jede
    Nacht alarmieren."""
    assert BT.lauf_gesund({"befund": _befund(ergebnis_refs=0, ergebnis_am_top=False)})


def test_lauf_gesund_ohne_befund_ist_ungesund():
    """Kein Befund heißt: der Pass ist gar nicht bis zu den Karten gekommen."""
    assert not BT.lauf_gesund({})


# ---------------------------------------------------------------------------
# Beleg-Karte: belegte Termine aus dem Fundstellen-Index (Weg 4)
# ---------------------------------------------------------------------------
def test_termine_aus_fundstellen_sammelt_alle_belegten_termine():
    # Anders als die Planungs-Karten wirft sie Mehrdeutigkeit NICHT weg.
    karte = BT.termine_aus_fundstellen({"fundstellen": {
        "oparla:9118850": [
            {"gremium": "Ausschuss für Bauen und Planen",
             "sitzungsdatum": "2023-11-28", "ergebnis": True},
            {"gremium": "Ausschuss für Bauen und Planen",
             "sitzungsdatum": "2024-01-18", "ergebnis": True},
        ],
    }})
    assert karte == {("oparla:9118850", "ausschuss für bauen und planen"):
                     {"2023-11-28", "2024-01-18"}}


def test_termine_aus_fundstellen_zaehlt_nur_belegte_behandlungen():
    """Eine Fundstelle OHNE Ergebnis-Marker heisst „die Nummer stand im Kopf",
    nicht „das Gremium hat behandelt". Ein Anfrage-Auszug, der einen Antrag nur
    zitiert, truege dessen offener Station sonst einen fremden Termin ein — und
    ein einmal gesetztes Datum wird nie wieder angefasst."""
    karte = BT.termine_aus_fundstellen({"fundstellen": {"a:1": [
        {"gremium": "Rat", "sitzungsdatum": "2026-05-05", "ergebnis": True},
        {"gremium": "Rat", "sitzungsdatum": "2026-07-01", "ergebnis": False},
    ]}})
    assert karte == {("a:1", "rat"): {"2026-05-05"}}


def test_termine_aus_fundstellen_uebergeht_fundstellen_ohne_datum_oder_gremium():
    karte = BT.termine_aus_fundstellen({"fundstellen": {"a:1": [
        {"gremium": "Rat", "sitzungsdatum": None, "ergebnis": True},
        {"gremium": None, "sitzungsdatum": "2026-05-05", "ergebnis": True},
        "kein dict",
    ]}})
    assert karte == {}


def test_termine_aus_fundstellen_vertraegt_einen_leeren_index():
    assert BT.termine_aus_fundstellen({}) == {}
    assert BT.termine_aus_fundstellen(None) == {}


def test_beleg_karte_fuellt_die_vertagte_station_im_selben_gremium():
    """Der gemeldete Fall DS/2023/8169: der ASU behandelte die Vorlage zweimal,
    nur die Entscheidung trägt ein Datum. Weg 2 und 3 steigen hier aus."""
    rec = _rec([
        {"gremium": "Ausschuss für Bauen und Planen",
         "sitzungsdatum": None, "status": "Entscheidung"},
        {"gremium": "Ausschuss für Bauen und Planen",
         "sitzungsdatum": "2024-01-18", "status": "Entscheidung"},
    ], rid="oparla:9118850")
    beleg = {("oparla:9118850", "ausschuss für bauen und planen"):
             {"2023-11-28", "2024-01-18"}}
    assert BT.fuelle_termine(rec, {}, {}, beleg) == 1
    assert [b["sitzungsdatum"] for b in rec["beratungen"]] == \
        ["2023-11-28", "2024-01-18"]


def test_beleg_karte_schweigt_wenn_die_rechnung_nicht_aufgeht():
    # Zwei offene Stationen, zwei freie Termine: welcher gehoert zu welcher
    # Lesung, sagt der Beleg nicht. Lieber keines als ein falsches Datum.
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": None},
                {"gremium": "Rat", "sitzungsdatum": None}])
    beleg = {("oparla:9148373", "rat"): {"2026-05-05", "2026-06-06"}}
    assert BT.fuelle_termine(rec, {}, {}, beleg) == 0
    assert all(b["sitzungsdatum"] is None for b in rec["beratungen"])


def test_beleg_karte_traegt_kein_datum_ein_das_die_station_schon_hat():
    # Der einzige belegte Termin steht bereits an der anderen Station ->
    # fuer die offene ist nichts frei.
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": None},
                {"gremium": "Rat", "sitzungsdatum": "2026-05-05"}])
    beleg = {("oparla:9148373", "rat"): {"2026-05-05"}}
    assert BT.fuelle_termine(rec, {}, {}, beleg) == 0


def test_beleg_karte_ruehrt_ein_vorhandenes_datum_nicht_an():
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": "2026-01-01"}])
    beleg = {("oparla:9148373", "rat"): {"2026-09-09"}}
    assert BT.fuelle_termine(rec, {}, {}, beleg) == 0
    assert rec["beratungen"][0]["sitzungsdatum"] == "2026-01-01"


def test_beleg_karte_laeuft_erst_nach_den_anderen_wegen():
    """Die URL-Karte ist exakt und bedient die erste Station; danach ist fuer
    die zweite genau ein Termin frei — die Rechnung geht erst dadurch auf."""
    rec = _rec([
        {"gremium": "Rat", "sitzungsdatum": None, "_consultation": "c/1"},
        {"gremium": "Rat", "sitzungsdatum": None, "_consultation": "c/2"},
    ])
    beleg = {("oparla:9148373", "rat"): {"2026-05-05", "2026-06-06"}}
    assert BT.fuelle_termine(rec, {"c/1": "2026-05-05"}, {}, beleg) == 2
    assert [b["sitzungsdatum"] for b in rec["beratungen"]] == \
        ["2026-05-05", "2026-06-06"]


def test_ohne_beleg_karte_bleibt_das_alte_verhalten():
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": None},
                {"gremium": "Rat", "sitzungsdatum": "2024-01-18"}])
    assert BT.fuelle_termine(rec, {}, {}) == 0
    assert BT.fuelle_termine(rec, {}, {}, None) == 0


# ---------------------------------------------------------------------------
# korrigiere_termine: die amtliche Verknüpfung schlägt ein abgeleitetes Datum
# ---------------------------------------------------------------------------
ASU = "Ausschuss für Bauen und Planen"


def _zwei_lesungen():
    """Vorlage mit zwei Stationen im selben Ausschuss (Beispielfall).

    Im RIS hat die ERSTE ASU-Station zwei Sitzungen: 07.05. vertagt, 11.06.
    ungeänderte Empfehlung; die zweite ASU-Station ("Bereit") hat keine. Der
    TOP vom 07.05. nennt keine consultation, der vom 11.06. nennt 9153357.
    Der TOP-Namen-Weg hatte der ersten Station den 07.05. gegeben, bevor die
    Referenz vom 11.06. da war; die Beleg-Karte gab den 11.06. danach der
    zweiten."""
    return _rec([
        {"gremium": ASU, "sitzungsdatum": "2026-05-07", "status": "Vorberatung",
         "beschluss": "ungeänderte Empfehlung", "_consultation": "c/9153357"},
        {"gremium": ASU, "sitzungsdatum": "2026-06-11", "status": "Vorberatung",
         "beschluss": None, "_consultation": "c/9154703"},
        {"gremium": "Verwaltungsausschuss", "sitzungsdatum": None,
         "status": "Vorberatung", "beschluss": None, "_consultation": "c/9154704"},
    ], rid="oparla:9143266")


# Die Sitzung vom 11.06. behandelte die Vorlage in genau EINEM Tagesordnungspunkt.
ZWEI_LESUNGEN_TOPS = {("oparla:9143266", ASU.casefold(), "2026-06-11"): 1}


def test_korrigiere_termine_die_amtliche_verknuepfung_schlaegt_ein_abgeleitetes_datum():
    rec = _zwei_lesungen()
    n = BT.korrigiere_termine(rec, {"c/9153357": "2026-06-11"},
                              {"c/9153357": "ungeänderte Empfehlung"},
                              top_anzahl=ZWEI_LESUNGEN_TOPS)
    erste, zweite, va = rec["beratungen"]
    assert (erste["sitzungsdatum"], erste["beschluss"]) == \
        ("2026-06-11", "ungeänderte Empfehlung")
    # Den 11.06. trug die zweite Station nur geraten: er gehört der ersten.
    assert (zweite["sitzungsdatum"], zweite["beschluss"]) == (None, None)
    assert va["sitzungsdatum"] is None
    assert n == 2


def test_nach_der_korrektur_verteilt_die_beleg_karte_den_freien_termin():
    """Das Zusammenspiel im Nachtlauf: korrigieren, dann die Lücken füllen. Der
    07.05. ist belegt (Protokollauszug) und jetzt frei, das TOP-Ergebnis des
    Tages ist "vertagt". Angezeigt wird damit, was das RIS zeigt: 07.05.
    vertagt, 11.06. ungeänderte Empfehlung."""
    import beratungsergebnisse
    rec = _zwei_lesungen()
    rid = "oparla:9143266"
    gk = ASU.casefold()
    BT.korrigiere_termine(rec, {"c/9153357": "2026-06-11"},
                          {"c/9153357": "ungeänderte Empfehlung"},
                          top_anzahl=ZWEI_LESUNGEN_TOPS)
    BT.fuelle_termine(rec, {"c/9153357": "2026-06-11"}, {},
                      {(rid, gk): {"2026-05-07", "2026-06-11"}})
    beratungsergebnisse.fuelle_ergebnisse(
        rec, {"c/9153357": "ungeänderte Empfehlung"},
        {(rid, gk, "2026-05-07"): "vertagt",
         (rid, gk, "2026-06-11"): "ungeänderte Empfehlung"})
    assert sorted((b["sitzungsdatum"], b["beschluss"]) for b in rec["beratungen"][:2]) == [
        ("2026-05-07", "vertagt"), ("2026-06-11", "ungeänderte Empfehlung")]


def test_korrigiere_termine_raeumt_nur_wenn_die_sitzung_die_vorlage_einmal_behandelte():
    """Zwei Tagesordnungspunkte derselben Vorlage in derselben Sitzung (z.B.
    Vorberatung und Entscheidung am selben Tag), nur einer nennt die
    consultation: dann kann die zweite Station den Tag zu Recht tragen. Ohne
    Zählung, oder bei mehr als einem TOP, bleibt sie stehen."""
    for top_anzahl in (None, {}, {("oparla:9143266", ASU.casefold(), "2026-06-11"): 2}):
        rec = _zwei_lesungen()
        BT.korrigiere_termine(rec, {"c/9153357": "2026-06-11"},
                              {"c/9153357": "ungeänderte Empfehlung"}, top_anzahl=top_anzahl)
        assert rec["beratungen"][1]["sitzungsdatum"] == "2026-06-11"
        # Die amtliche Korrektur der ersten Station greift trotzdem.
        assert rec["beratungen"][0]["sitzungsdatum"] == "2026-06-11"


def test_top_anzahl_zaehlt_die_tagesordnungspunkte_je_vorlage_gremium_und_tag():
    anzahl = BT.top_anzahl(
        [_meeting("2026-06-30T17:00:00+02:00", [ORG_RAT],
                  [{"name": "Einrichtung eines Jugendtreffs"},
                   {"name": "Einrichtung eines Jugendtreffs"},
                   {"name": "Feststellung der Beschlussfähigkeit"}]),
         _meeting("2026-07-14T17:00:00+02:00", [ORG_RAT],
                  [{"name": "Einrichtung eines Jugendtreffs"}])],
        _index(("9149565", "DS/2026/8169-01", "Einrichtung eines Jugendtreffs")),
        "oparla", ORGMAP)
    assert anzahl == {
        ("oparla:9149565", "rat der stadt musterstadt", "2026-06-30"): 2,
        ("oparla:9149565", "rat der stadt musterstadt", "2026-07-14"): 1}


def test_korrigiere_termine_verwirft_ein_ergebnis_das_am_falschen_tag_hing():
    """Ohne amtliches Ergebnis stammt das Label aus dem TOP-Namen-Weg, also vom
    alten, falschen Tag. Es fällt mit dem Datum; `fuelle_ergebnisse` trägt das
    Ergebnis des richtigen Tages danach nach."""
    rec = _rec([{"gremium": ASU, "sitzungsdatum": "2026-05-07", "beschluss": "vertagt",
                 "_consultation": "c/1"}])
    assert BT.korrigiere_termine(rec, {"c/1": "2026-06-11"}, {}) == 1
    assert (rec["beratungen"][0]["sitzungsdatum"], rec["beratungen"][0]["beschluss"]) == \
        ("2026-06-11", None)


def test_korrigiere_termine_laesst_ein_bestaetigtes_datum_stehen():
    rec = _zwei_lesungen()
    rec["beratungen"][0]["sitzungsdatum"] = "2026-06-11"
    rec["beratungen"][1]["sitzungsdatum"] = "2026-05-07"
    assert BT.korrigiere_termine(rec, {"c/9153357": "2026-06-11"},
                                 {"c/9153357": "ungeänderte Empfehlung"}) == 0


def test_korrigiere_termine_ohne_amtliche_verknuepfung_aendert_nichts():
    """Leer schlägt nie gefüllt: wo die Karte nichts sagt, bleibt das Datum."""
    rec = _zwei_lesungen()
    assert BT.korrigiere_termine(rec, {}, {}) == 0
    assert [b["sitzungsdatum"] for b in rec["beratungen"]] == \
        ["2026-05-07", "2026-06-11", None]


def test_korrigiere_termine_laesst_html_quellen_in_ruhe():
    """Ohne Join-Schlüssel kommt das Datum aus der RIS-Tabelle selbst."""
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": "2026-06-11", "beschluss": None},
                {"gremium": "Rat", "sitzungsdatum": "2026-06-11", "beschluss": None,
                 "_consultation": "c/1"}])
    assert BT.korrigiere_termine(rec, {"c/1": "2026-06-11"}, {}) == 0
    assert rec["beratungen"][0]["sitzungsdatum"] == "2026-06-11"


def test_korrigiere_termine_nimmt_keinem_amtlichen_datum_etwas_weg():
    """Zwei Stationen, beide amtlich am selben Tag: beide bleiben."""
    rec = _rec([{"gremium": "Rat", "sitzungsdatum": "2026-06-11", "_consultation": "c/1"},
                {"gremium": "Rat", "sitzungsdatum": "2026-06-11", "_consultation": "c/2"}])
    assert BT.korrigiere_termine(rec, {"c/1": "2026-06-11", "c/2": "2026-06-11"}, {}) == 0


# ---------------------------------------------------------------------------
# run(): Sidecars heilen -- mit Precondition, nicht unbedingt
# ---------------------------------------------------------------------------
import json

import s3util
from fake_gcs import FakeBucket
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py, und
    die OParl-Registry trägt die beiden Test-Portale (beide Dialekte)."""
    PC.oparl_ohne_cfg_wie(monkeypatch)
    import adapter_oparl
    PC.einsetzen(monkeypatch, adapter_oparl)
    PC.betreff_bruecke_wie(monkeypatch, "oparla")


C = "https://oparl-a.example.org/oparl/consultations/"


def _sidecar(beschluss=None, datum=None):
    return {"id": "oparla:1", "slug": "oparla", "source_id": "1",
            "stadt": "Musterstadt", "beratungen": [
                {"gremium": "Ausschuss", "sitzungsdatum": datum,
                 "status": "Entscheidung", "beschluss": beschluss,
                 "oeffentlich": None, "_consultation": f"{C}9", "_meeting": None}]}


def _run_mit(monkeypatch, bucket, *, ergebnisse=None, termine=None, records=None,
             top_ergebnisse=None, sitzungen=None, slug="oparla", **run_kw):
    """run() ohne Netz: Karten und Sidecars kommen als Daten herein."""
    monkeypatch.setattr(BT, "s3util", s3util)
    monkeypatch.setattr(s3util, "get_client", lambda *a, **k: bucket)
    monkeypatch.setattr(BT.s3index, "load_records_from_gcs",
                        lambda b, slugs, **k: [dict(r) for r in (records or [])])
    monkeypatch.setattr(BT.s3index, "patch_beratungen", lambda b, fixes: len(fixes))
    monkeypatch.setattr(BT.s3sitzungen, "load_index", lambda b: list(sitzungen or []))
    monkeypatch.setattr(BT.protokollauszug, "lade_index", lambda b: {})
    monkeypatch.setattr(BT, "karten_bauen",
                        lambda *a, **k: (termine or {}, {}, ergebnisse or {},
                                         top_ergebnisse or {}, {},
                                         {"oparla": {"meetings": 40, "mit_tops": 30,
                                                         "termin_refs": 25,
                                                         "ergebnis_refs": 20,
                                                         "ergebnis_am_top": True,
                                                         "fehler": None}}))
    import scrape_stammdaten
    import scrape_vorlagen
    monkeypatch.setattr(scrape_stammdaten, "ALL_SLUGS", [slug], raising=False)
    monkeypatch.setattr(scrape_vorlagen, "make_session", lambda *a, **k: object())
    return BT.run(slugs=[slug], **run_kw)


def test_run_traegt_das_ergebnis_ins_sidecar_nach(monkeypatch):
    rec = _sidecar(datum="2024-01-18")
    bucket = FakeBucket({s3util.meta_key("oparla", "1.json"):
                         json.dumps(rec, ensure_ascii=False)})
    stats = _run_mit(monkeypatch, bucket, records=[rec],
                     ergebnisse={f"{C}9": "ungeändert beschlossen"})

    gespeichert = bucket.json(s3util.meta_key("oparla", "1.json"))
    assert gespeichert["beratungen"][0]["beschluss"] == "ungeändert beschlossen"
    assert stats["ergebnisse"] == 1


def test_run_traegt_das_ergebnis_ueber_den_top_namen_nach(monkeypatch):
    """TOP ohne consultation (DS/2023/8169, 28.11.2023): das Ergebnis kommt über
    Vorlage, Gremium und den Termin der Station."""
    rec = _sidecar(datum="2023-11-28")
    bucket = FakeBucket({s3util.meta_key("oparla", "1.json"):
                         json.dumps(rec, ensure_ascii=False)})
    stats = _run_mit(monkeypatch, bucket, records=[rec],
                     top_ergebnisse={("oparla:1", "ausschuss", "2023-11-28"): "vertagt"})

    gespeichert = bucket.json(s3util.meta_key("oparla", "1.json"))
    assert gespeichert["beratungen"][0]["beschluss"] == "vertagt"
    assert stats["ergebnisse"] == 1


def test_run_verliert_einen_fremden_zwischenschreiber_nicht(monkeypatch):
    """Der Nachtlauf schrieb das Sidecar bisher unbedingt. Wer zwischen Lesen
    und Schreiben etwas anderes daran änderte -- ein zweiter Lauf, eine
    Reparatur --, verlor es spurlos. Mit cas_update laeuft der Mutator auf dem
    FRISCHEN Stand."""
    key = s3util.meta_key("oparla", "1.json")
    alt = _sidecar(datum="2024-01-18")
    bucket = FakeBucket({key: json.dumps(alt, ensure_ascii=False)})
    # Der fremde Schreiber: er ergaenzt ein Feld, nachdem run() gelesen hat.
    frisch = {**alt, "kurzzusammenfassung_quelle": "fremd"}
    bucket.setze(key, frisch)

    _run_mit(monkeypatch, bucket, records=[alt],
             ergebnisse={f"{C}9": "vertagt"})

    gespeichert = bucket.json(key)
    assert gespeichert["kurzzusammenfassung_quelle"] == "fremd"   # nicht ueberfahren
    assert gespeichert["beratungen"][0]["beschluss"] == "vertagt"


def test_run_schreibt_ein_unveraendertes_sidecar_nicht(monkeypatch):
    """Kein Treffer heisst kein Schreiben -- das Sidecar behaelt seine
    Generation und der Frontend-Cache seinen Stand."""
    key = s3util.meta_key("oparla", "1.json")
    rec = _sidecar(beschluss="vertagt", datum="2024-01-18")
    bucket = FakeBucket({key: json.dumps(rec, ensure_ascii=False)})
    vorher = bucket.get_blob(key).generation

    stats = _run_mit(monkeypatch, bucket, records=[rec],
                     ergebnisse={f"{C}9": "ungeändert beschlossen"})

    assert bucket.get_blob(key).generation == vorher
    assert stats["ergebnisse"] == 0


def test_run_reicht_den_befund_in_die_stats(monkeypatch):
    rec = _sidecar(datum="2024-01-18")
    bucket = FakeBucket({s3util.meta_key("oparla", "1.json"):
                         json.dumps(rec, ensure_ascii=False)})
    stats = _run_mit(monkeypatch, bucket, records=[rec])
    assert BT.lauf_gesund(stats)


def test_run_vertraegt_ein_sidecar_das_unter_ihm_verschwindet(monkeypatch):
    """`cas_update` reicht None durch, wenn das Objekt zwischen Listing und
    Write geloescht wurde. Ohne Abfangen riss der AttributeError den ganzen
    Pass mitsamt allen uebrigen Records ab (Befund aus dem Security-Review)."""
    rec = _sidecar(datum="2024-01-18")
    bucket = FakeBucket({})      # Sidecar existiert nicht (mehr)
    stats = _run_mit(monkeypatch, bucket, records=[rec],
                     ergebnisse={f"{C}9": "vertagt"})
    assert stats["ergebnisse"] == 0
    assert bucket.json(s3util.meta_key("oparla", "1.json")) is None


# ---------------------------------------------------------------------------
# SessionNet: Ergebnis aus der nachbereiteten Tagesordnung (si0057)
# ---------------------------------------------------------------------------
# SessionNet schreibt das Ergebnis nach der Sitzung unter den TOP („Beschluss:
# einstimmig empfohlen"). Der Kalender-Job liest die Tagesordnung nur VOR der
# Sitzung, der Beratungsfolge-Pass der Vorlage nie — die Stationen aller
# Session-Kommunen standen deshalb ohne jedes Ergebnis da.
def _melle_index(*sids):
    return TV.baue_index([{"id": f"melle:{sid}", "slug": "melle", "source_id": sid,
                           "vorlagennummer": f"0{sid}/2026", "betreff": f"B{sid}"}
                          for sid in sids])


def _sitzung_melle(datum="2026-05-26", gremium="Ortsrat Buer"):
    return {"id": "melle:8212", "slug": "melle", "sitzungsdatum": datum,
            "gremium": gremium, "detail_url": "https://session.melle.info/bi/si0057.asp?__ksinr=8212"}


def test_ergebnisse_aus_sitzungstops_bindet_ueber_die_vorlagen_kennung():
    karte = BT.ergebnisse_aus_sitzungstops(
        _sitzung_melle(),
        [{"vorlage_source_id": "15314", "beschlussart": "einstimmig empfohlen"},
         {"vorlage_source_id": None, "beschlussart": "zur Kenntnis genommen"},
         {"vorlage_source_id": "15315", "beschlussart": None}],
        _melle_index("15314", "15315"))
    assert karte == {("melle:15314", "ortsrat buer", "2026-05-26"): "einstimmig empfohlen"}


def test_ergebnisse_aus_sitzungstops_verwirft_widerspruechliche_tops():
    karte = BT.ergebnisse_aus_sitzungstops(
        _sitzung_melle(),
        [{"vorlage_source_id": "15314", "beschlussart": "vertagt"},
         {"vorlage_source_id": "15314", "beschlussart": "einstimmig beschlossen"}],
        _melle_index("15314"))
    assert karte == {}


def test_kandidaten_sind_vergangene_sitzungen_mit_offener_station():
    """Abgerufen wird nur, was etwas nachtragen kann: eine vergangene Session-
    Sitzung, zu der eine unserer Vorlagen eine Station OHNE Ergebnis hat.
    Alles andere wäre ein Request ohne möglichen Ertrag."""
    records = [
        {"id": "melle:1", "slug": "melle", "beratungen": [
            {"gremium": "Ortsrat Buer", "sitzungsdatum": "2026-05-26", "beschluss": None},
            {"gremium": "Rat", "sitzungsdatum": "2026-06-30", "beschluss": "vertagt"},
            {"gremium": "Rat", "sitzungsdatum": "2026-10-01", "beschluss": None}]}]
    sitzungen = [
        _sitzung_melle(),                                   # offen -> ja
        {**_sitzung_melle("2026-06-30", "Rat"), "id": "melle:2"},   # schon gefüllt
        {**_sitzung_melle("2026-10-01", "Rat"), "id": "melle:3"},   # Zukunft
        {**_sitzung_melle("2026-05-26", "Ortsrat Gesmold"), "id": "melle:4"},  # anderes Gremium
        {**_sitzung_melle("2025-01-10", "Ortsrat Buer"), "id": "melle:5"},     # vor `since`
        {**_sitzung_melle(), "id": "oparla:9", "slug": "oparla"},      # kein SessionNet
    ]
    got = BT.kandidaten_sitzungen(sitzungen, records, {"melle"},
                                  heute="2026-09-23", since="2026-01-01")
    assert [s["id"] for s in got] == ["melle:8212"]


def test_session_ergebnisse_ruft_jede_kandidatin_einmal_ab_und_zaehlt():
    sitzungen = [_sitzung_melle(), {**_sitzung_melle(), "id": "melle:8213",
                                    "detail_url": "https://x/si0057.asp?__ksinr=8213"}]
    abrufe = []

    def _fetch(session, cfg, s):
        abrufe.append(s["id"])
        if s["id"] == "melle:8213":
            raise TimeoutError("Host klemmt")
        return [{"vorlage_source_id": "15314", "beschlussart": "einstimmig empfohlen"}]

    karte, befund = BT.session_ergebnisse(object(), sitzungen, _melle_index("15314"),
                                          fetch=_fetch, pause=0)
    assert abrufe == ["melle:8212", "melle:8213"]
    assert karte == {("melle:15314", "ortsrat buer", "2026-05-26"): "einstimmig empfohlen"}
    assert befund["melle"] == {"abgerufen": 2, "mit_tops": 1, "ergebnisse": 1, "fehler": 1}


def test_lauf_ungesund_wenn_ein_session_host_nur_noch_leere_seiten_liefert():
    """Status 200 ohne eine einzige TOP-Zeile: Gate-Seite oder umgebautes
    Template. Eine Sitzung OHNE Ergebnis ist dagegen normal (nicht jede
    Kommune trägt es ein) und darf nie alarmieren."""
    gesund = {"befund": _befund(),
              "befund_session": {"melle": {"abgerufen": 30, "mit_tops": 30,
                                           "ergebnisse": 0, "fehler": 0}}}
    assert BT.lauf_gesund(gesund)
    kaputt = {"befund": _befund(),
              "befund_session": {"melle": {"abgerufen": 30, "mit_tops": 0,
                                           "ergebnisse": 0, "fehler": 0}}}
    assert not BT.lauf_gesund(kaputt)
    wenig = {"befund": _befund(),
             "befund_session": {"melle": {"abgerufen": 3, "mit_tops": 0,
                                          "ergebnisse": 0, "fehler": 3}}}
    assert BT.lauf_gesund(wenig)


def test_run_traegt_das_sessionnet_ergebnis_aus_der_tagesordnung_nach(monkeypatch):
    from datetime import date, timedelta
    tag = (date.today() - timedelta(days=30)).isoformat()
    rec = {"id": "melle:15314", "slug": "melle", "source_id": "15314", "stadt": "Melle",
           "beratungen": [{"gremium": "Ortsrat Buer", "sitzungsdatum": tag,
                           "status": "Vorberatung", "beschluss": None, "oeffentlich": True}]}
    key = s3util.meta_key("melle", "15314.json")
    bucket = FakeBucket({key: json.dumps(rec, ensure_ascii=False)})
    monkeypatch.setattr(BT.adapter_session, "list_tops", lambda session, cfg, s: [
        {"vorlage_source_id": "15314", "beschlussart": "einstimmig empfohlen"}])
    monkeypatch.setattr(BT.time, "sleep", lambda s: None)
    stats = _run_mit(monkeypatch, bucket, records=[rec], slug="melle",
                     sitzungen=[{**_sitzung_melle(datum=tag)}])

    assert bucket.json(key)["beratungen"][0]["beschluss"] == "einstimmig empfohlen"
    assert stats["befund_session"]["melle"]["ergebnisse"] == 1


def test_run_korrigiert_ein_abgeleitetes_datum_im_sidecar(monkeypatch):
    """Die Korrektur hängt im Nachtlauf: ohne sie bliebe ein früh geratenes
    Datum für immer stehen."""
    rec = _sidecar(datum="2024-01-01")
    bucket = FakeBucket({s3util.meta_key("oparla", "1.json"):
                         json.dumps(rec, ensure_ascii=False)})
    stats = _run_mit(monkeypatch, bucket, records=[rec], termine={f"{C}9": "2024-01-18"})

    gespeichert = bucket.json(s3util.meta_key("oparla", "1.json"))
    assert gespeichert["beratungen"][0]["sitzungsdatum"] == "2024-01-18"
    assert stats["korrigiert"] == 1


def test_korrigiere_termine_laesst_einen_kuenftigen_termin_stehen():
    """Der Kalender kennt den kommenden Termin (11.06.), nachbereitet ist nur
    der frühere, vertagte (07.05.). Zurückgesetzt verschwände der anstehende
    Termin aus Beratungsfolge und Abo-Mail, bis auch er nachbereitet ist."""
    rec = _rec([{"gremium": ASU, "sitzungsdatum": "2026-06-11", "beschluss": None,
                 "_consultation": "c/1"}])
    assert BT.korrigiere_termine(rec, {"c/1": "2026-05-07"}, {"c/1": "vertagt"},
                                 heute="2026-05-20") == 0
    assert rec["beratungen"][0]["sitzungsdatum"] == "2026-06-11"
    # Ist der Termin vorbei und die Quelle nennt weiter den 07.05., gilt sie.
    assert BT.korrigiere_termine(rec, {"c/1": "2026-05-07"}, {"c/1": "vertagt"},
                                 heute="2026-06-20") == 1
