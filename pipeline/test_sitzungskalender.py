"""Tests für den Kalender-Job (Paket B3, scrape_sitzungskalender.py).

Geprüft wird die reine Entscheidungs- und Aufbereitungslogik: Fenster,
Fehler-Isolation je Kommune, Deadman-Bedingung und der Sitzungs-Record, der in
den Index geht. Die Netz-Shells der Adapter bleiben ungetestet (Repo-Konvention).
"""
from datetime import date

import pytest

import scrape_sitzungskalender as KAL
import s3sitzungen
import top_verknuepfung as TV
from tests import portal_cfgs as PC


# ---------------------------------------------------------------------------
# Fenster
# ---------------------------------------------------------------------------
def test_fenster_beginnt_heute():
    """Rückwärts schaut dieser Job NIE: Vergangenes ist Sache des stündlichen
    Dokumenten-Laufs. Ein Rückblick hier überschriebe dessen Arbeit mit einer
    Tagesordnung, die die Quelle nach der Sitzung oft gar nicht mehr zeigt."""
    von, bis = KAL._fenster(date(2026, 8, 11), vorlauf=90)

    assert von == date(2026, 8, 11)
    assert bis == date(2026, 11, 9)


def test_kuenftige_sitzungen_filtert_vergangenes():
    sitzungen = [
        {"source_id": "1", "sitzungsdatum": "2026-08-10"},   # gestern
        {"source_id": "2", "sitzungsdatum": "2026-08-11"},   # heute
        {"source_id": "3", "sitzungsdatum": "2026-11-09"},   # letzter Tag
        {"source_id": "4", "sitzungsdatum": "2026-11-10"},   # zu fern
        {"source_id": "5", "sitzungsdatum": None},           # undatiert
    ]

    out = KAL._kuenftige(sitzungen, date(2026, 8, 11), date(2026, 11, 9))

    assert [s["source_id"] for s in out] == ["2", "3"]


# ---------------------------------------------------------------------------
# Sitzungs-Record
# ---------------------------------------------------------------------------
CFG = {"slug": "melle", "stadt": "Melle"}


def test_record_traegt_tops_und_stand():
    tops = [{"nummer": "Ö 1", "betreff": "Eröffnung", "oeffentlich": True,
             "reihenfolge": 0, "vorlage_source_id": None, "vorlagennummer": None,
             "vorlage_id": None, "beschlussart": None, "bemerkung": None}]

    rec = KAL._sitzung_record(CFG, {"source_id": "7154", "gremium": "Rat",
                                    "sitzungsdatum": "2026-09-01",
                                    "detail_url": "https://x.invalid/si0057"},
                              tops, "2026-08-11")

    assert rec["slug"] == "melle" and rec["stadt"] == "Melle"
    assert rec["source_id"] == "7154"
    assert rec["tops_stand"] == "2026-08-11"
    assert rec["tops"] == tops
    # Der Kalender kennt keine Dokumente. Die leere Liste ist Absicht — der
    # Merge in s3sitzungen ersetzt damit KEINE vorhandenen Dokumente.
    assert rec["dokumente"] == []


def test_record_ohne_tagesordnung_traegt_die_leere_liste():
    """Leere Liste heißt „nachgesehen, nichts gefunden" — das ist eine Aussage
    und muss in den Index. Ein FEHLENDES Feld hieße „nie nachgesehen"."""
    rec = KAL._sitzung_record(CFG, {"source_id": "7154", "sitzungsdatum": "2026-09-01"},
                              [], "2026-08-11")

    assert rec["tops"] == []
    assert rec["tops_stand"] == "2026-08-11"
    assert s3sitzungen.to_index_record(rec)["tops"] == []


def test_record_uebernimmt_die_mitgliedskommune():
    rec = KAL._sitzung_record({"slug": "lindental", "stadt": "Samtgemeinde Lindental"},
                              {"source_id": "x", "sitzungsdatum": "2026-09-01",
                               "kommune": "Eichendorf"}, [], "2026-08-11")

    assert rec["kommune"] == "Eichendorf"


# ---------------------------------------------------------------------------
# Verknüpfung: Betreff-Match nur dort, wo die Quelle nichts anderes hergibt
# ---------------------------------------------------------------------------
def test_betreff_match_nur_fuer_cc_egov(monkeypatch):
    """cc-eGov liefert am TOP weder consultation noch Vorlagennummer (Recon §3b)
    — dort ist der Betreff der einzige Weg. Überall sonst wäre er ein Risiko:
    eine gleichlautende Vorlage aus einem anderen Jahr würde verlinkt."""
    PC.betreff_bruecke_wie(monkeypatch, "oparla")
    assert KAL._mit_betreff({"slug": "oparla"}) is True
    assert KAL._mit_betreff({"slug": "oparlb"}) is False
    assert KAL._mit_betreff({"slug": "melle"}) is False


def test_verknuepfung_setzt_die_vorlage_id():
    idx = TV.baue_index([{"id": "melle:15493", "slug": "melle", "source_id": "15493",
                          "vorlagennummer": "01/2026/0209", "betreff": "Windenergie"}])
    tops = [{"nummer": "Ö 6", "betreff": "Windenergie", "oeffentlich": True,
             "reihenfolge": 0, "vorlage_source_id": "15493",
             "vorlagennummer": "01/2026/0209", "vorlage_id": None,
             "beschlussart": None, "bemerkung": None}]

    out = TV.verknuepfe_tops(tops, "melle", idx, mit_betreff=KAL._mit_betreff(CFG))

    assert out[0]["vorlage_id"] == "melle:15493"


# ---------------------------------------------------------------------------
# Fehler-Isolation je Kommune + Deadman
# ---------------------------------------------------------------------------
def test_eine_kaputte_kommune_stoppt_die_anderen_nicht():
    def gut(cfg):
        return [{"source_id": cfg["slug"]}]

    def kaputt(cfg):
        raise RuntimeError("WAF")

    ok, recs, fehler, _ = KAL._verarbeite_alle(
        [({"slug": "a", "stadt": "A"}, gut),
         ({"slug": "b", "stadt": "B"}, kaputt),
         ({"slug": "c", "stadt": "C"}, gut)])

    assert ok is False
    assert [r["source_id"] for r in recs] == ["a", "c"]
    assert [f[0] for f in fehler] == ["B"]


def test_gesunder_lauf_meldet_alles_ok():
    ok, recs, fehler, _ = KAL._verarbeite_alle(
        [({"slug": "a", "stadt": "A"}, lambda cfg: [])])

    assert ok is True and fehler == []


def test_deadman_pingt_nur_bei_fehlerfreiem_lauf(monkeypatch):
    """Der Ping ist der EINZIGE Alarmweg dieses Jobs (kein /fail-Ping, 6h-Grace).
    Ein Teilfehler muss ihn ausbleiben lassen, sonst deckt der Deadman nichts."""
    gepingt = []
    monkeypatch.setattr(KAL.hc, "ping_success", lambda slug, body=None: gepingt.append(slug))

    KAL._deadman(True)
    assert gepingt == ["sitzungen"]

    KAL._deadman(False)
    assert gepingt == ["sitzungen"]


def _gesperrt(cfg):
    raise KAL.AN.PortalGesperrt("[Stadt Birkenhain] Portal sperrt: Zu viele Zugriffe")


def test_gesperrtes_portal_kippt_den_deadman_nicht(monkeypatch):
    """Sperrt ein Portal jede Anfrage, bliebe der Sitzungs-Deadman aus, obwohl
    alle anderen Kommunen sauber liefen. Die Sperre

    wird vermerkt (Pause für alle Jobs) und im Ping genannt, nicht als Ausfall
    gezählt; ihr eigenes Signal ist der Slug-Deadman des Stundenlaufs."""
    vermerkt = []
    monkeypatch.setattr(KAL.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))

    ok, recs, fehler, gesperrt = KAL._verarbeite_alle(
        [({"slug": "a", "stadt": "A"}, lambda cfg: [{"source_id": "a"}]),
         ({"slug": "allrisnetj", "stadt": "Stadt Birkenhain"}, _gesperrt)],
        s3=object())

    assert ok is True and fehler == []
    assert gesperrt == ["allrisnetj"]
    assert vermerkt == ["allrisnetj"]


def test_pausierte_kommune_wird_nicht_angefragt():
    angefragt = []
    stand = KAL.portal_sperre.vermerke({}, "allrisnetj", "x")

    ok, _, _, gesperrt = KAL._verarbeite_alle(
        [({"slug": "allrisnetj", "stadt": "T"}, lambda cfg: angefragt.append(1) or [])],
        sperr_stand=stand)

    assert angefragt == []
    assert ok is True and gesperrt == ["allrisnetj"]


def test_kommune_mit_vermerk_die_wieder_antwortet_hebt_die_sperre_auf(monkeypatch):
    aufgehoben = []
    monkeypatch.setattr(KAL.portal_sperre, "aufheben",
                        lambda s3, slug: aufgehoben.append(slug))
    from datetime import datetime, timedelta, timezone
    alt = datetime.now(timezone.utc) - timedelta(days=3)
    stand = KAL.portal_sperre.vermerke({}, "allrisnetj", "x", alt)

    KAL._verarbeite_alle(
        [({"slug": "allrisnetj", "stadt": "T"}, lambda cfg: []),
         ({"slug": "a", "stadt": "A"}, lambda cfg: [])],
        s3=object(), sperr_stand=stand)

    assert aufgehoben == ["allrisnetj"]


def test_deadman_nennt_die_gesperrten_im_ping(monkeypatch):
    gepingt = []
    monkeypatch.setattr(KAL.hc, "ping_success",
                        lambda slug, body=None: gepingt.append((slug, body)))

    KAL._deadman(True, gesperrt=["allrisnetj"])

    assert gepingt[0][0] == "sitzungen"
    assert "allrisnetj" in gepingt[0][1]


def test_kommune_ohne_kalenderweg_faellt_nicht_durch():
    """Jede der 28 Kommunen muss einen Kalenderweg haben. Fehlt einer, soll der
    Job das laut sagen — nicht die Kommune still überspringen."""
    ohne = [cfg["slug"] for cfg in KAL._alle_kommunen()
            if KAL._kalenderweg(cfg) is None]

    assert ohne == []


def test_jede_registrierte_kommune_ist_im_kalender_dabei():
    """Aus den Registries abgeleitet statt hart gezaehlt — der Test soll eine
    VERGESSENE Kommune finden, nicht bei jeder neuen rot werden."""
    import scrape_stammdaten as SS
    assert {c["slug"] for c in KAL._alle_kommunen()} == set(SS.ALL_SLUGS)


# ---------------------------------------------------------------------------
# ALLRIS: was der ICS-Export nicht weiß, steht im to010-Kopf (Abnahme 2026-08-14)
# ---------------------------------------------------------------------------
def _allris_kalenderweg(monkeypatch, fixture: str):
    """Fährt `_weg_allris` gegen eine eingefrorene to010-Seite und gibt die
    (mutierte) Sitzung samt TOPs zurück. Der ICS-Stand ist der echte: Betreff
    als Name, Öffentlichkeit unbekannt."""
    import os

    import adapter_allris as AL

    cfg = AL.CITIES["lkos"]
    pfad = os.path.join(os.path.dirname(__file__), "tests", "fixtures", fixture)
    with open(pfad, encoding="utf-8") as f:
        html = f.read()

    class _Resp:
        text = html

        def raise_for_status(self):
            return None

    class _Session:
        def get(self, *a, **k):
            return _Resp()

    sitzung = {"source_id": "1727", "sitzungsdatum": "2026-08-27",
               "gremium": "Sitzung des Ausschusses für Bildung, Kultur und Sport",
               "oeffentlich": None,
               "detail_url": cfg["base"] + "to010_r.asp?SILFDNR=1727"}
    monkeypatch.setattr(AL, "list_sitzungen_kuenftig", lambda *a, **k: [sitzung])

    (s, hole_tops), = KAL._weg_allris(_Session(), cfg, date(2026, 8, 14),
                                      date(2026, 10, 13))
    return s, hole_tops()


def test_allris_gremium_kommt_aus_to010_nicht_aus_dem_ics(monkeypatch):
    """Beide Jobs schreiben `gremium` — sie müssen dasselbe schreiben.

    Der vCalendar-Export nennt als SUMMARY den Sitzungs-BETREFF („Sitzung des
    Ausschusses für …"), die to010-Seite den Gremiumsnamen („Ausschuss für …").
    Seit der Dokumenten-Pass auch künftige Sitzungen erfasst, schreiben beide
    Jobs denselben Eintrag: der stündliche Lauf den to010-Namen, der Kalender-Job
    dreimal täglich den ICS-Namen. Ohne Angleich wechselt der Name im Index hin
    und her — und mit ihm das Mitglieder-Popover der Sitzungsseite, denn nur der
    to010-Name trifft ein Gremium in `gremien.json`. Der to010-Abruf für die TOPs
    läuft ohnehin, der Kopf kostet also keinen Request extra.
    """
    s, tops = _allris_kalenderweg(monkeypatch,
                                  "allris_lkos_to010_kuenftig_mit_dokumenten.html")

    assert len(tops) == 9                      # Fixture taugt: die echte TO
    assert s["gremium"] == "Ausschuss für Bildung, Kultur und Sport"


def test_allris_oeffentlich_kommt_aus_to010_nicht_aus_dem_ics(monkeypatch):
    """Dieselbe Wurzel wie beim Gremiumsnamen, deshalb dieselbe Behandlung.

    Der ICS-Export kennt die Öffentlichkeit nicht (`parse_kalender_ics` setzt
    `None`), die to010-Seite nennt sie („Status: öffentlich"). Nachgemessen am
    2026-08-14: der Dokumenten-Lauf schrieb `1`, der Kalender-Lauf danach wieder
    `None`. Ohne Angleich pendelt das Feld stündlich."""
    s, _ = _allris_kalenderweg(monkeypatch,
                               "allris_lkos_to010_kuenftig_mit_dokumenten.html")

    assert s["oeffentlich"] == 1


def test_allris_markerseite_benennt_die_sitzung_nicht_um(monkeypatch):
    """Die Markerseite („Keine Information verfügbar") darf NICHTS überschreiben.

    Sie ist der Normalfall: 31 der 32 künftigen lkos-Sitzungen hatten am
    2026-08-14 keine freigegebene Tagesordnung. Ohne den Truthy-Test in
    `_weg_allris` hießen sie im Index alle gleich — und die ICS-Angaben, das
    einzige, was es zu ihnen gibt, wären weg."""
    s, tops = _allris_kalenderweg(monkeypatch, "allris_to010_kuenftig.html")

    assert tops == []
    assert s["gremium"] == "Sitzung des Ausschusses für Bildung, Kultur und Sport"
    assert s["oeffentlich"] is None


def test_record_reicht_uhrzeit_und_ort_durch(monkeypatch):
    """Alle fünf Kalenderwege liefern beides schon am Sitzungs-dict — der Job
    reicht es nur weiter. Gehärtet wird es in s3sitzungen.to_index_record."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 8, 11))
    rec = KAL._sitzung_record(CFG, {"source_id": "9404", "sitzungsdatum": "2026-08-20",
                                    "uhrzeit": "16:30 Uhr",
                                    "ort": "Gemeindehaus St. Matthäus\n49324 Melle"},
                              [], "2026-08-11")

    ir = s3sitzungen.to_index_record(rec)
    assert ir["uhrzeit"] == "16:30"
    assert ir["ort"] == "Gemeindehaus St. Matthäus, 49324 Melle"


def test_record_ohne_angabe_behauptet_keine():
    rec = KAL._sitzung_record(CFG, {"source_id": "9404", "sitzungsdatum": "2026-08-20"},
                              [], "2026-08-11")

    ir = s3sitzungen.to_index_record(rec)
    assert "uhrzeit" not in ir and "ort" not in ir


def test_sperre_mitten_in_den_tagesordnungen_kippt_die_ganze_kommune(monkeypatch):
    """Die Sperre kommt mitten im Lauf. Als Einzelfehler je Sitzung geschluckt,
    liefe die Kommune als „ok" durch und höbe einen Vermerk fälschlich auf."""
    import pytest

    def hole():
        raise KAL.AN.PortalGesperrt("[T] Portal sperrt: Zu viele Zugriffe")

    heute = KAL.date.today()
    sitzung = {"source_id": "1", "datum": heute.isoformat()}
    monkeypatch.setattr(KAL, "_kalenderweg",
                        lambda cfg: lambda s, c, v, b: [(sitzung, hole)])
    monkeypatch.setattr(KAL, "_kuenftige", lambda s, v, b: s)

    with pytest.raises(KAL.AN.PortalGesperrt):
        KAL._kommune_lauf({"slug": "allrisnetj", "stadt": "T"}, lambda: None,
                          heute, heute, {}, heute.isoformat())


def test_geschluckte_sperre_landet_in_gesperrt(monkeypatch):
    """Ein Adapter, der die Sperre je Sitzung schluckt, gibt eine still
    gekürzte Liste zurück. Der Befund aus `portal_block` holt sie ein."""
    import portal_block
    vermerkt = []
    monkeypatch.setattr(KAL.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))
    portal_block.merken("alt.example", "von der vorigen Kommune")

    def geschluckt(cfg):
        portal_block.merken("allrisnet-j.example.org", "Zu viele Zugriffe")
        return [{"source_id": "t"}]

    ok, recs, fehler, gesperrt = KAL._verarbeite_alle(
        [({"slug": "a", "stadt": "A"}, lambda cfg: [{"source_id": "a"}]),
         ({"slug": "allrisnetj", "stadt": "Stadt Birkenhain"}, geschluckt)],
        s3=object())

    assert ok is True and fehler == []
    assert gesperrt == ["allrisnetj"] and vermerkt == ["allrisnetj"]
    assert recs == [{"source_id": "a"}]
    portal_block.vergessen()
