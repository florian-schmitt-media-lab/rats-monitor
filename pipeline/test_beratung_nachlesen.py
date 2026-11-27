"""Tests: Beratungsfolge offener Vorlagen an der Quelle nachlesen.

Seams: `verschmelze` (alte und frisch gelesene Folge), `ist_offen`/`kandidaten`
(was nachgelesen wird), `lauf_gesund` (Leer-Signal), `kennzahlen` (Erfolgsmaß)
und `run` gegen den Fake-Bucket mit injizierten Lesern.
"""
from datetime import date, timedelta

import beratung_nachlesen as BN

HEUTE = date.today()


def tag(delta: int) -> str:
    return (HEUTE + timedelta(days=delta)).isoformat()


def st(gremium, datum=None, status=None, beschluss=None, **extra):
    return {"gremium": gremium, "sitzungsdatum": datum, "status": status,
            "beschluss": beschluss, "oeffentlich": None, **extra}


# --- verschmelze -------------------------------------------------------------

def test_quelle_traegt_ergebnis_nach_und_behaelt_den_termin():
    """Beispiel: der Ausschuss hat beraten, im Index fehlt das Ergebnis."""
    alt = [st("Ausschuss für Soziales", tag(-15), "Vorberatung"),
           st("Gemeindevertretung Musterdorf", None, "Entscheidung")]
    neu = [st("Ausschuss für Soziales", tag(-15), "Vorberatung", "ungeändert beschlossen"),
           st("Gemeindevertretung Musterdorf", None, "Entscheidung")]

    liste, geaendert = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert geaendert
    assert liste[0]["beschluss"] == "ungeändert beschlossen"
    assert liste[1]["sitzungsdatum"] is None


def test_gleiches_gremium_zweimal_ordnet_ueber_den_termin_zu():
    """Vertagt, dann entschieden: das alte Ergebnis gehört zur Sitzung, an
    der es fiel, nicht zur ersten Station desselben Gremiums."""
    alt = [st("ASU", tag(-20), beschluss="beschlossen")]
    neu = [st("ASU", tag(-60)), st("ASU", tag(-20))]

    liste, _ = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert [(s["sitzungsdatum"], s["beschluss"]) for s in liste] == [
        (tag(-60), None), (tag(-20), "beschlossen")]


def test_belegte_alte_station_bleibt_eine_gestrichene_planstation_nicht():
    """Additiv schützt Belege, nicht Pläne: eine vergangene Station mit
    Ergebnis bleibt, auch wenn die Quelle sie nicht mehr nennt. Eine künftige
    oder undatierte, die die Quelle gestrichen hat, wäre sonst eine falsche
    Ankündigung („steht am … im …")."""
    alt = [st("Bauausschuss", tag(-30), beschluss="empfohlen"),
           st("Finanzausschuss", tag(10)),
           st("Verwaltungsausschuss"),
           st("Rat", tag(20))]
    neu = [st("Rat", tag(20))]

    liste, geaendert = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert geaendert
    assert [s["gremium"] for s in liste] == ["Bauausschuss", "Rat"]


def test_behaltene_station_steht_hinter_ihrem_alten_vorgaenger():
    alt = [st("A", tag(-40), beschluss="empfohlen"),
           st("B", tag(-30), beschluss="empfohlen"),
           st("C", tag(-20))]
    neu = [st("A", tag(-40)), st("C", tag(-20)), st("D", tag(5))]

    liste, _ = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert [s["gremium"] for s in liste] == ["A", "B", "C", "D"]
    assert liste[0]["beschluss"] == "empfohlen"


C = "https://oparl.example/consultations/"


def test_oparl_haelt_den_abgeleiteten_termin_und_paart_nur_dieselbe_consultation():
    """OParl nennt den Termin nie am Beratungsschritt; ihn trägt nachts
    `beratungstermine` ein. Das Nachlesen darf ihn nicht wieder leeren, und
    zwei verschiedene consultations desselben Gremiums sind zwei Stationen."""
    alt = [st("Rat", tag(-5), beschluss="beschlossen", _consultation=C + "1", _meeting=None)]
    neu = [st("Rat", None, _consultation=C + "2", _meeting=None),
           st("Rat", None, _consultation=C + "1", _meeting=None)]

    liste, _ = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert [(s["_consultation"], s["sitzungsdatum"], s["beschluss"]) for s in liste] == [
        (C + "2", None, None), (C + "1", tag(-5), "beschlossen")]


def test_alt_sidecar_ohne_join_schluessel_bekommt_ihn_von_der_quelle():
    alt = [st("Rat", tag(-5), beschluss="beschlossen")]
    neu = [st("Rat", None, _consultation=C + "1", _meeting=None)]

    liste, geaendert = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())

    assert geaendert
    assert liste == [st("Rat", tag(-5), beschluss="beschlossen",
                        _consultation=C + "1", _meeting=None)]


def test_verschobener_termin_der_quelle_gewinnt_und_zweiter_lauf_aendert_nichts():
    """Der Nachtlauf hatte einen Termin abgeleitet; jetzt nennt die Quelle
    selbst einen anderen. Die Quelle gewinnt. Und ein zweites Nachlesen
    desselben Standes ist ein Fixpunkt, sonst schriebe jede Nacht neu."""
    alt = [st("Rat", tag(20), "Entscheidung")]
    neu = [st("Rat", tag(27), "Entscheidung")]

    liste, geaendert = BN.verschmelze(alt, neu, heute=HEUTE.isoformat())
    assert geaendert and liste[0]["sitzungsdatum"] == tag(27)
    # Fixpunkt, auch wenn der Nachtlauf inzwischen ein Ergebnis ergänzt hat
    liste[0]["beschluss"] = "beschlossen"
    assert BN.verschmelze(liste, neu, heute=HEUTE.isoformat()) == (liste, False)


def test_leere_quelle_und_leerstrings_aendern_nichts():
    """Ein Lese-Fehler sieht aus wie „keine Beratungsfolge"; manche Quellen
    liefern ein fehlendes Datum als Leerstring."""
    alt = [st("Rat", tag(-3), beschluss="beschlossen")]

    assert BN.verschmelze(alt, [], heute=HEUTE.isoformat()) == (alt, False)
    neu = [{"gremium": "Rat", "sitzungsdatum": "", "status": None, "beschluss": ""}]
    assert BN.verschmelze(alt, neu, heute=HEUTE.isoformat()) == (alt, False)


# --- ist_offen / kandidaten ---------------------------------------------------

def rec(slug, sid, beratungen, freigabe=None):
    return {"slug": slug, "source_id": sid, "id": f"{slug}:{sid}",
            "freigabedatum": freigabe or tag(-30), "beratungen": beratungen,
            "_meta_key": f"{slug}/meta/{sid}.json"}


def test_offen_ist_was_die_quelle_noch_aendern_kann():
    h = HEUTE.isoformat()
    erledigt = [st("A", tag(-20), beschluss="empfohlen"),
                st("Rat", tag(-10), beschluss="beschlossen")]
    assert not BN.ist_offen(rec("x", "1", erledigt), h)
    assert BN.ist_offen(rec("x", "1", erledigt[:1] + [st("Rat", tag(10))]), h)
    assert BN.ist_offen(rec("x", "1", erledigt[:1] + [st("Rat")]), h)
    assert BN.ist_offen(rec("x", "1", erledigt[:1] + [st("Rat", tag(-10))]), h)
    assert BN.ist_offen(rec("x", "1", erledigt[:1] + [st("Rat", tag(-10), beschluss="vertagt")]), h)
    assert BN.ist_offen(rec("x", "1", erledigt[:1] + [st("Rat", tag(-10), beschluss="Zurückgestellt")]), h)
    assert BN.ist_offen(rec("x", "1", []), h)


def test_kandidaten_fenster_familie_deckel_und_dringlichkeit():
    h = HEUTE.isoformat()
    offen = [st("Rat", tag(40))]
    alt_geprueft = rec("melle", "1", offen)
    nie_geprueft = rec("melle", "2", offen)
    bald = rec("melle", "3", [st("Rat", tag(3))])
    frisch_geprueft = rec("melle", "4", offen)
    zu_alt = rec("melle", "5", offen, freigabe=tag(-400))
    fremd = rec("probewalde", "6", offen)
    stand = {"geprueft": {"melle:1": tag(-5), "melle:3": tag(-1), "melle:4": tag(-1)}}

    def familie(slug):
        return None if slug == "probewalde" else "session"

    gewaehlt = BN.kandidaten(
        [alt_geprueft, nie_geprueft, bald, frisch_geprueft, zu_alt, fremd], stand,
        heute=h, fenster_tage=365, deckel_je_slug=3, familie_von=familie)

    assert [r["id"] for r in gewaehlt] == ["melle:2", "melle:3", "melle:1"]


# --- lauf_gesund / kennzahlen -------------------------------------------------

def b(**werte):
    eintrag = {"abgerufen": 0, "fehler": 0, "mit_stationen": 0,
               "gefuellt_vorher": 0, "leer_bei_gefuellt": 0, "gate": False}
    eintrag.update(werte)
    return eintrag


def test_gesund_ist_ein_lauf_der_wirklich_stationen_gesehen_hat():
    gut = b(abgerufen=40, fehler=1, mit_stationen=38, gefuellt_vorher=39)
    klein = b(abgerufen=3, fehler=3)            # unter der Schwelle: schweigt
    assert BN.lauf_gesund({"kandidaten": 43, "befund": {"melle": gut, "belm": klein}})

    # Markup umgebaut: 200, aber keine einzige Station mehr
    leer = b(abgerufen=30, mit_stationen=0, gefuellt_vorher=28, leer_bei_gefuellt=28)
    assert not BN.lauf_gesund({"kandidaten": 30, "befund": {"melle": leer}})
    # Teilweise kaputt: die Hälfte der vorher gefüllten kommt leer zurück
    halb = b(abgerufen=40, mit_stationen=20, gefuellt_vorher=40, leer_bei_gefuellt=20)
    assert not BN.lauf_gesund({"kandidaten": 40, "befund": {"melle": halb}})
    # Host antwortet nicht
    assert not BN.lauf_gesund({"kandidaten": 20, "befund": {"melle": b(abgerufen=20, fehler=12)}})
    # WAF-Gate-Seite (Status 200)
    assert not BN.lauf_gesund({"kandidaten": 2, "befund": {"lindental": b(abgerufen=2, gate=True)}})
    # Kandidaten da, aber nichts abgerufen
    assert not BN.lauf_gesund({"kandidaten": 5, "befund": {}})
    # Nichts offen: gesund
    assert BN.lauf_gesund({"kandidaten": 0, "befund": {}})


def test_kennzahlen_je_kommune():
    h = HEUTE.isoformat()
    records = [rec("melle", "1", [st("A", tag(-5), beschluss="ok"), st("Rat", tag(9))]),
               rec("melle", "2", [st("A", tag(-5)), st("Rat")]),
               rec("melle", "3", [st("A", tag(-5), beschluss="ok")]),
               rec("melle", "4", [st("A", tag(9))], freigabe=tag(-400)),
               rec("belm", "5", [])]

    k = BN.kennzahlen(records, heute=h, fenster_tage=180)

    assert k["melle"] == {"vorlagen": 3, "offen": 2, "mit_kuenftigem_termin": 1,
                          "ohne_datum": 1}
    assert k["belm"] == {"vorlagen": 1, "offen": 1, "mit_kuenftigem_termin": 0,
                         "ohne_datum": 0}


# --- run gegen den Fake-Bucket -------------------------------------------------

import json  # noqa: E402

import s3index  # noqa: E402
from fake_gcs import FakeBucket  # noqa: E402


def _bucket(records):
    objekte = {r["_meta_key"]: json.dumps({k: v for k, v in r.items() if k != "_meta_key"})
               for r in records}
    objekte[s3index.INDEX_KEY] = json.dumps([s3index.to_index_record(r) for r in records])
    return FakeBucket(objekte)


def _abrufen_aus(antworten, fehler=()):
    """Statt der Quelle: je Vorlage eine feste Antwort."""
    def abrufen(kand, **_):
        frisch = {r["id"]: antworten[r["id"]] for r in kand
                  if r["id"] in antworten and r["id"] not in fehler}
        return {"frisch": frisch, "fehler": {rid: "Timeout" for rid in fehler}, "unbekannt": set(),
                "gate": set(), "gesperrt": set()}
    return abrufen


def test_run_schreibt_sidecar_index_und_stand_und_laesst_unveraendertes_liegen():
    geaendert = rec("melle", "1", [st("Ausschuss", tag(-5)), st("Rat")])
    gleich = rec("melle", "2", [st("Rat", tag(9))])
    bucket = _bucket([geaendert, gleich])
    antworten = {"melle:1": [st("Ausschuss", tag(-5), beschluss="empfohlen"),
                             st("Rat", tag(9))],
                 "melle:2": [st("Rat", tag(9))]}

    stats = BN.run(bucket, abrufen=_abrufen_aus(antworten), familie_von=lambda s: "session",
                   heute=HEUTE.isoformat(), deckel=10, fenster_tage=365)

    sidecar = bucket.json("melle/meta/1.json")
    assert sidecar["beratungen"][0]["beschluss"] == "empfohlen"
    assert sidecar["beratungen"][1]["sitzungsdatum"] == tag(9)
    index = {r["id"]: r for r in bucket.json(s3index.INDEX_KEY)}
    assert index["melle:1"]["beratungen"][1]["sitzungsdatum"] == tag(9)
    assert "melle/meta/2.json" not in [k for k, _ in bucket.puts]
    stand = bucket.json(BN.STAND_KEY)
    assert set(stand["geprueft"]) == {"melle:1", "melle:2"}
    assert stats["geaendert"] == 1 and stats["kandidaten"] == 2
    assert stats["kennzahlen_nachher"]["melle"]["mit_kuenftigem_termin"] == 2
    assert stats["kennzahlen_vorher"]["melle"]["mit_kuenftigem_termin"] == 1
    assert BN.lauf_gesund(stats)


def test_run_verschmilzt_auf_dem_frischen_sidecar():
    """Zwischen Lesen und Schreiben ergänzt ein anderer Schreiber eine Anlage;
    sie darf nicht verloren gehen."""
    r = rec("melle", "1", [st("Rat")])
    bucket = _bucket([r])
    gestoert = {"n": 0}

    def fremd():
        # Der erste Upload des Laufs ist das Sidecar.
        if not gestoert["n"]:
            gestoert["n"] = 1
            key = "melle/meta/1.json"
            bucket.setze(key, {**bucket.json(key), "dokumente": [{"rolle": "anlage"}]})
    bucket.vor_put = fremd

    BN.run(bucket, abrufen=_abrufen_aus({"melle:1": [st("Rat", tag(9))]}),
           familie_von=lambda s: "session", heute=HEUTE.isoformat(), deckel=10,
           fenster_tage=365)

    sidecar = bucket.json("melle/meta/1.json")
    assert sidecar["dokumente"] == [{"rolle": "anlage"}]
    assert sidecar["beratungen"][0]["sitzungsdatum"] == tag(9)


def test_dry_run_schreibt_nichts():
    r = rec("melle", "1", [st("Rat")])
    bucket = _bucket([r])

    stats = BN.run(bucket, abrufen=_abrufen_aus({"melle:1": [st("Rat", tag(9))]}),
                   familie_von=lambda s: "session", heute=HEUTE.isoformat(), deckel=10,
                   fenster_tage=365, dry_run=True)

    assert bucket.puts == [] and stats["geaendert"] == 1


# --- abrufen_pool: Lanes je Host -------------------------------------------------

import portal_block  # noqa: E402


class _Session:
    _gate_blocked = None


def test_abrufen_pool_zaehlt_fehler_stoppt_gesperrte_portale_und_meldet_gates():
    kand = [rec("melle", "1", []), rec("melle", "2", []),
            rec("allrisnetj", "3", []), rec("allrisnetj", "4", []),
            rec("lindental", "5", [])]
    gesehen = []

    def lies(session, cfg, r):
        gesehen.append(r["id"])
        if r["id"] == "melle:2":
            raise RuntimeError("Timeout")
        if r["slug"] == "allrisnetj":
            raise portal_block.PortalGesperrt("Zu viele Zugriffe")
        if r["slug"] == "lindental":
            session._gate_blocked = "rescaled"
            return []
        return [st("Rat", tag(9))]

    vermerkt = []
    ergebnis = BN.abrufen_pool(
        kand, leser=lambda slug: (lies, {"base": f"https://{slug}.example/"}),
        session_fabrik=_Session, workers=3, pause=0,
        vermerken=lambda slug, grund: vermerkt.append(slug))

    assert ergebnis["frisch"] == {"melle:1": [st("Rat", tag(9))], "lindental:5": []}
    assert set(ergebnis["fehler"]) == {"melle:2"}
    assert ergebnis["gesperrt"] == {"allrisnetj"} and vermerkt == ["allrisnetj"]
    assert "allrisnetj:4" not in gesehen          # nach der Sperre nicht weiter angefragt
    assert ergebnis["gate"] == {"lindental"}


def test_abrufen_pool_haelt_die_frist():
    kand = [rec("melle", str(i), []) for i in range(5)]
    uhr = iter(range(100))

    ergebnis = BN.abrufen_pool(
        kand, leser=lambda slug: (lambda s, c, r: [st("Rat")], {"base": "https://m/"}),
        session_fabrik=_Session, workers=1, pause=0, frist=2.5,
        uhr=lambda: next(uhr), vermerken=lambda *a: None)

    assert len(ergebnis["frisch"]) == 2


def test_deckel_kann_je_slug_verschieden_sein():
    """Der Deckel ist eine Funktion des Slugs (OParl liest eine Liste für alle)."""
    records = [rec("aurich", str(i), [st("Rat")]) for i in range(5)] + \
              [rec("melle", str(i), [st("Rat")]) for i in range(5)]

    gewaehlt = BN.kandidaten(records, {}, heute=HEUTE.isoformat(), fenster_tage=365,
                             deckel_je_slug=lambda slug: 2 if slug == "aurich" else 4,
                             familie_von=lambda s: "x")

    assert [r["slug"] for r in gewaehlt].count("aurich") == 2
    assert [r["slug"] for r in gewaehlt].count("melle") == 4


def test_bei_gleichem_rang_kommt_die_juengere_vorlage_zuerst():
    """Beim ersten Lauf ist alles „nie geprüft"; die frischen Vorlagen sind die,
    an denen sich am meisten tut."""
    records = [rec("melle", "1", [st("Rat")], freigabe=tag(-200)),
               rec("melle", "2", [st("Rat")], freigabe=tag(-3)),
               rec("melle", "3", [st("Rat")], freigabe=tag(-50))]

    gewaehlt = BN.kandidaten(records, {}, heute=HEUTE.isoformat(), fenster_tage=365,
                             deckel_je_slug=2, familie_von=lambda s: "x")

    assert [r["id"] for r in gewaehlt] == ["melle:2", "melle:3"]


def test_alt_sidecar_ohne_slug_zaehlt_unter_seinem_ordner():
    """Ältere Sidecars tragen kein `slug`-Feld; der Ordner im Key sagt es."""
    alt = rec("melle", "9", [st("Rat", tag(9))])
    del alt["slug"], alt["id"]

    assert BN.kennzahlen([alt], heute=HEUTE.isoformat(), fenster_tage=180)["melle"]["offen"] == 1
    gewaehlt = BN.kandidaten([alt], {}, heute=HEUTE.isoformat(), fenster_tage=365,
                             deckel_je_slug=5, familie_von=lambda s: s == "melle" and "x")
    assert [BN._rid(r) for r in gewaehlt] == ["melle:9"]


# --- aus dem Review (2026-10-14) ----------------------------------------------

def test_auch_ein_gescheiterter_abruf_rueckt_in_der_rotation_nach_hinten():
    """Sonst stünde eine dauerhaft kaputte Vorlage jede Nacht als „nie
    geprüft" vorn und verdrängte unter dem Deckel alle anderen."""
    r = rec("melle", "1", [st("Rat")])
    bucket = _bucket([r])

    BN.run(bucket, abrufen=_abrufen_aus({}, fehler={"melle:1"}),
           familie_von=lambda s: "session", heute=HEUTE.isoformat(), deckel=10,
           fenster_tage=365)

    assert "melle:1" in bucket.json(BN.STAND_KEY)["geprueft"]


def test_eine_gate_seite_beendet_die_lane():
    """Jede weitere Anfrage an einen blockenden Host träfe dieselbe Gate-Seite."""
    kand = [rec("musterstadt", str(i), []) for i in range(4)]
    gesehen = []

    def lies(session, cfg, r):
        gesehen.append(r["id"])
        session._gate_blocked = "rescaled"
        return []

    ergebnis = BN.abrufen_pool(kand, leser=lambda slug: (lies, {"base": "https://a/"}),
                               session_fabrik=_Session, workers=1, pause=0,
                               vermerken=lambda *a: None)

    assert gesehen == ["musterstadt:0"] and ergebnis["gate"] == {"musterstadt"}


def test_robots_verbot_beendet_die_kommune_in_der_lane():
    """Verbietet die robots.txt den Abruf, fragt die Lane diese Kommune nicht
    weiter an; der Fall zählt als Fehler, nicht als Sperre."""
    import robots_txt
    kand = [rec("verboten", str(i), []) for i in range(3)] + [rec("frei", "1", [])]
    gesehen = []

    def lies(session, cfg, r):
        gesehen.append(r["id"])
        if r["slug"] == "verboten":
            raise robots_txt.RobotsVerboten("robots.txt verbietet /vo0053")
        return [st("Rat")]

    ergebnis = BN.abrufen_pool(kand, leser=lambda slug: (lies, {"base": "https://a/"}),
                               session_fabrik=_Session, workers=1, pause=0,
                               vermerken=lambda *a: 1 / 0)

    assert gesehen == ["verboten:0", "frei:1"]
    assert list(ergebnis["fehler"]) == ["verboten:0"]
    assert ergebnis["gesperrt"] == set() and ergebnis["frisch"] == {"frei:1": [st("Rat")]}


def test_quelle_kennt_die_vorlage_nicht_mehr_ist_kein_fehler():
    """OParl: ein Paper ausserhalb der Liste (gelöscht, zu alt) liefert der
    Leser als None. Das ist weder Fehler noch leere Folge."""
    kand = [rec("oparla", "1", [st("Rat")]), rec("oparla", "2", [st("Rat")])]

    ergebnis = BN.abrufen_pool(
        kand, leser=lambda slug: ((lambda s, c, r: None if r["id"].endswith("1") else [st("Rat")]),
                                  {"base": "https://o/"}),
        session_fabrik=_Session, workers=1, pause=0, vermerken=lambda *a: None)

    assert ergebnis["frisch"] == {"oparla:2": [st("Rat")]}
    assert ergebnis["fehler"] == {} and ergebnis["unbekannt"] == {"oparla:1"}


def test_nur_gesperrte_portale_sind_kein_ausfall():
    assert BN.lauf_gesund({"kandidaten": 5, "kandidaten_gesperrt": 5, "befund": {}})
    assert not BN.lauf_gesund({"kandidaten": 5, "kandidaten_gesperrt": 2, "befund": {}})


# --- Leser: eine zurückgezogene Vorlage ist keine leere Beratungsfolge ----------

import os  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


class _Antwort:
    def __init__(self, text):
        self.text, self.status_code, self.encoding = text, 200, None

    def raise_for_status(self):
        pass


class _HtmlSession:
    def __init__(self, text):
        self._text = text

    def get(self, *_a, **_k):
        return _Antwort(self._text)


def test_sessionnet_fehlerseite_heisst_vorlage_nicht_mehr_oeffentlich():
    """Melle VO 15500: „Zum Öffnen des Vorgangs fehlt die Berechtigung" mit
    Status 200. Als leere Folge gelesen, kippte es das Leer-Signal."""
    import adapter_session as A
    html = open(os.path.join(FIX, "session_vo0053_ohne_berechtigung.html"), encoding="utf-8").read()

    assert BN._lies_session(_HtmlSession(html), A.CITIES["melle"],
                            {"source_id": "15500"}) is None


def test_ein_gescheiterter_index_patch_heilt_im_naechsten_lauf():
    """Das Sidecar trägt den neuen Stand schon, der Index nicht (der Patch der
    letzten Nacht ist gescheitert). Ohne Abgleich bliebe der Explorer
    dauerhaft alt: das Sidecar ist ja schon „unverändert"."""
    r = rec("melle", "1", [st("Rat", tag(9))])
    bucket = _bucket([r])
    veraltet = [s3index.to_index_record({**r, "beratungen": [st("Rat")]})]
    bucket.setze(s3index.INDEX_KEY, veraltet)

    BN.run(bucket, abrufen=_abrufen_aus({"melle:1": [st("Rat", tag(9))]}),
           familie_von=lambda s: "session", heute=HEUTE.isoformat(), deckel=10,
           fenster_tage=365)

    index = {e["id"]: e for e in bucket.json(s3index.INDEX_KEY)}
    assert index["melle:1"]["beratungen"][0]["sitzungsdatum"] == tag(9)


def test_ein_leeres_sidecar_leert_keinen_gefuellten_index():
    """Gemessen an Melle: 51 Index-Einträge tragen eine Folge, ihr Sidecar
    keine. Der Abgleich zieht nur Gefülltes nach, leer ersetzt nie gefüllt."""
    r = rec("melle", "1", [])
    bucket = _bucket([r])
    bucket.setze(s3index.INDEX_KEY, [s3index.to_index_record({**r, "beratungen": [st("Rat", tag(9))]})])

    BN.run(bucket, abrufen=_abrufen_aus({"melle:1": []}),
           familie_von=lambda s: "session", heute=HEUTE.isoformat(), deckel=10,
           fenster_tage=365)

    assert bucket.json(s3index.INDEX_KEY)[0]["beratungen"][0]["sitzungsdatum"] == tag(9)
