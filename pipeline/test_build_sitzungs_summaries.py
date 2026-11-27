"""Die Sitzungsvorschau aus der Einladung (build_sitzungs_summaries.py).

Eigener Pass neben dem Vorlagen-Pass: Einladungen tragen keine `vorlagenart`,
stehen in sitzungen.json statt explorer.json und beschreiben eine kuenftige
Sitzung. Fake-Bucket mit echter Precondition (fake_gcs), kein Netz.
"""
import json

import pytest

import build_sitzungs_summaries as bss
import summary_prompt
from fake_gcs import FakeBucket

BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


def _dok(doktyp="einladung", name="einladung_1.pdf", label="Bekanntmachung",
         slug="heidekamp", stem="451277"):
    return {"doktyp": doktyp, "label": label, "status": None,
            "freigabedatum": None,
            "url": f"{BASE}/{slug}/sitzungen/{stem}/{name}"}


def _sitzung(id_="heidekamp:451277", slug="heidekamp", datum="2026-10-08",
             dokumente=None, oeffentlich=None, stem="451277"):
    return {"id": id_, "slug": slug, "stadt": "Amt Heidekamp",
            "kommune": "Gemeinde Weidenhof", "source_id": stem,
            "gremium": "Wirtschaftsausschuss Weidenhof",
            "sitzungsdatum": datum, "oeffentlich": oeffentlich,
            "dokumente": dokumente if dokumente is not None else [_dok(stem=stem)]}


HEUTE = "2026-09-16"

# Dieser Stand liefert keinen Einladungs-Prompt mit (summary_prompt
# .EINLADUNG_PROMPT ist None, der Pass bleibt dann aus). Die Pass-Mechanik
# läuft deshalb mit einem Test-Rollentext, der Platzhalter und Ausgang trägt.
TEST_ROLLE = ("Testrolle: Lokaljournalist in {GEBIET}. Ohne Thema antworte "
              "KEINE VORSCHAU.")


@pytest.fixture(autouse=True)
def _test_rolle(monkeypatch):
    monkeypatch.setattr(summary_prompt, "EINLADUNG_PROMPT", TEST_ROLLE)


# --- Fenster ---------------------------------------------------------------

def test_im_fenster_nimmt_kuenftige_und_junge_sitzungen():
    drin = [_sitzung(datum="2026-12-01"), _sitzung(datum=HEUTE),
            _sitzung(datum="2026-06-18")]          # genau die Grenze
    raus = [_sitzung(datum="2026-06-17"), _sitzung(datum="2024-01-01")]
    assert bss.im_fenster(drin + raus, 90, heute=HEUTE) == drin


def test_im_fenster_ohne_datum_faellt_raus():
    # Anders als bei den Vorlagen: eine Sitzung ohne Termin kann weder im
    # Radar stehen noch in der Bremse — eine Vorschau auf "irgendwann" hat
    # keinen Wert.
    assert bss.im_fenster([_sitzung(datum=None), _sitzung(datum="20261")],
                          90, heute=HEUTE) == []


def test_fenster_null_schaltet_den_pass_ab():
    # Bewusst anders als SUMMARY_MAX_ALTER_TAGE (dort heisst 0 "alles"): ein
    # vergessenes Env waere hier ein stiller Erstlauf ueber 1.319 Einladungen.
    assert bss.im_fenster([_sitzung()], 0, heute=HEUTE) == []
    assert bss.im_fenster([_sitzung()], None, heute=HEUTE) == []


# --- Kandidaten ------------------------------------------------------------

def test_kandidaten_nur_sitzungen_mit_einladung():
    mit = _sitzung()
    ohne = _sitzung(id_="x:1", dokumente=[_dok(doktyp="protokoll")])
    leer = _sitzung(id_="x:2", dokumente=[])
    k = bss.kandidaten([mit, ohne, leer])
    assert [x["sitzung"]["id"] for x in k] == ["heidekamp:451277"]


def test_kandidaten_lassen_nichtoeffentliche_sitzungen_aus():
    # oeffentlich == 0 -> raus; None ist KEINE Aussage -> drin (im Zweifel zeigen).
    assert bss.kandidaten([_sitzung(oeffentlich=0)]) == []
    assert len(bss.kandidaten([_sitzung(oeffentlich=None)])) == 1
    assert len(bss.kandidaten([_sitzung(oeffentlich=1)])) == 1


def test_kandidat_text_key_entspricht_der_fulltext_ableitung():
    # Byte-genau derselbe Key, den build_fulltext_db fuer das Sidecar schreibt —
    # eine Abweichung heisst "kein Text" statt Vorschau, ohne Fehler.
    k = bss.kandidaten([_sitzung()])[0]
    assert k["docs"][0]["text_key"] == \
        "heidekamp/text/sitzung__451277__einladung_1.txt"


def test_kandidat_nimmt_dokument_ohne_url_nicht_mit():
    d = _dok()
    d["url"] = None
    assert bss.kandidaten([_sitzung(dokumente=[d])]) == []


# --- Fingerprint -----------------------------------------------------------

def test_fingerprint_reagiert_auf_termin_und_dokumentmenge():
    a = bss.kandidaten([_sitzung()])[0]
    b = bss.kandidaten([_sitzung(datum="2026-10-15")])[0]
    c = bss.kandidaten([_sitzung(dokumente=[_dok(), _dok(name="einladung_2.pdf")])])[0]
    assert a["fingerprint"] != b["fingerprint"]
    assert a["fingerprint"] != c["fingerprint"]


def test_fingerprint_ignoriert_die_tagesordnung():
    # Der Kalender-Job schreibt tops/tops_stand mehrmals taeglich. Haenge der
    # Fingerprint daran, erzeugte der Pass bis zu 795 Vorschauen pro Tag neu.
    s = _sitzung()
    s["tops"] = [{"nummer": "1.", "betreff": "Baugebiet"}]
    s["tops_stand"] = "2026-09-16"
    ohne = bss.kandidaten([_sitzung()])[0]
    mit = bss.kandidaten([s])[0]
    assert ohne["fingerprint"] == mit["fingerprint"]


# --- pending ---------------------------------------------------------------

def test_pending_fehlend_und_veraltet_naechste_sitzung_zuerst():
    nah = bss.kandidaten([_sitzung(id_="a:1", datum="2026-09-20", stem="1")])[0]
    fern = bss.kandidaten([_sitzung(id_="b:1", datum="2026-12-01", stem="2")])[0]
    fertig = bss.kandidaten([_sitzung(id_="c:1", datum="2026-09-18", stem="3")])[0]
    store = {"c:1": {"text": "da", "fingerprint": fertig["fingerprint"]}}
    assert [k["sitzung"]["id"] for k in bss.pending([fern, nah, fertig], store)] \
        == ["a:1", "b:1"]


def test_pending_nimmt_veralteten_stand_wieder_auf():
    k = bss.kandidaten([_sitzung()])[0]
    store = {"heidekamp:451277": {"text": "alt", "fingerprint": "anders"}}
    assert len(bss.pending([k], store)) == 1


def test_pending_fragt_einen_zu_kurz_marker_nicht_erneut():
    # Ein 143-Zeichen-Anschreiben wird durch einen zweiten Modellaufruf nicht
    # laenger (Muster beschluss-status: "unklar" wird gespeichert, nicht wiederholt).
    k = bss.kandidaten([_sitzung()])[0]
    store = {"heidekamp:451277": {"uebersprungen": "zu_kurz",
                                    "fingerprint": k["fingerprint"]}}
    assert bss.pending([k], store) == []


# --- run -------------------------------------------------------------------

def _bucket(texte):
    return FakeBucket({k: v.encode() for k, v in texte.items()})


SIDECAR = "heidekamp/text/sitzung__451277__einladung_1.txt"
LANG = "Tagesordnung mit echtem Inhalt. " * 30


def test_run_schreibt_eintrag_mit_quellen_und_fingerprint(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    now="2026-09-16T10:00:00+00:00",
                    generate=lambda inp: "Die Vorschau.", log=lambda *a: None)
    assert stats["generated"] == 1 and stats["errors"] == 0
    eintrag = s3.json(bss.ARTEFAKT_KEY)["heidekamp:451277"]
    assert eintrag["text"] == "Die Vorschau."
    assert eintrag["sitzungsdatum"] == "2026-10-08"
    assert eintrag["prompt_version"] == bss.PROMPT_VERSION
    assert [q["url"] for q in eintrag["quellen"]] == [_dok()["url"]]


def test_run_gibt_dem_modell_den_einladungs_rahmen(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    gesehen = []
    bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
            generate=lambda inp: gesehen.append(inp) or "ok", log=lambda *a: None)
    assert "Ratsvorlage" not in gesehen[0]
    assert "8. Oktober 2026" in gesehen[0]
    assert summary_prompt.GEBIET_PLATZHALTER not in gesehen[0]
    assert f"Lokaljournalist in {summary_prompt.gebiet_fuer('heidekamp')}" in gesehen[0]


def test_run_ueberspringt_fehlendes_sidecar_ohne_zu_speichern(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: "nie", log=lambda *a: None)
    assert stats["skipped_no_text"] == 1 and stats["generated"] == 0
    # Nichts gespeichert -> der naechste Lauf sieht sie wieder (OCR holt nach).
    assert s3.json(bss.ARTEFAKT_KEY, default={}) == {}


def test_run_markiert_zu_kurzen_text_und_fragt_nie_wieder(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: "Sie werden hiermit eingeladen."})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: "nie", log=lambda *a: None)
    assert stats["zu_kurz"] == 1 and stats["generated"] == 0
    eintrag = s3.json(bss.ARTEFAKT_KEY)["heidekamp:451277"]
    assert eintrag["uebersprungen"] == "zu_kurz" and "text" not in eintrag
    zweiter = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                      generate=lambda inp: "nie", log=lambda *a: None)
    assert zweiter["pending"] == 0


def test_deckel_zaehlt_modellaufrufe_nicht_kandidaten(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    # Zwei Sitzungen ohne Sidecar stehen vorn, eine mit Text dahinter.
    sitzungen = [
        _sitzung(id_="a:1", datum="2026-09-18", stem="A"),
        _sitzung(id_="b:1", datum="2026-09-19", stem="B"),
        _sitzung(id_="c:1", datum="2026-09-20", stem="C"),
    ]
    s3 = _bucket({"heidekamp/text/sitzung__C__einladung_1.txt": LANG})
    rufe = []
    stats = bss.run(s3=s3, sitzungen=sitzungen, heute=HEUTE, limit=1,
                    generate=lambda inp: rufe.append(inp) or "ok",
                    log=lambda *a: None)
    # Ohne diese Regel bräuchten die zwei leeren Sidecars den Deckel auf und
    # die Vorschau entstünde nie.
    assert len(rufe) == 1 and stats["generated"] == 1


def test_openai_fehler_wird_gezaehlt_nicht_gespeichert(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})

    def kaputt(inp):
        raise bss.openai_summary.OpenAIError("429")

    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=kaputt, log=lambda *a: None)
    assert stats["errors"] == 1 and stats["generated"] == 0
    assert s3.json(bss.ARTEFAKT_KEY, default={}) == {}


def test_run_ohne_fenster_env_ruehrt_nichts_an(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 0)
    s3 = _bucket({SIDECAR: LANG})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: "nie", log=lambda *a: None)
    assert stats["kandidaten"] == 0 and stats["generated"] == 0
    assert s3.puts == []


def test_run_verliert_einen_fremden_schreiber_nicht(monkeypatch):
    # CAS: schreibt jemand zwischen Lesen und Schreiben, wird neu gemerged.
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    s3.setze(bss.ARTEFAKT_KEY, {"fremd:1": {"text": "fremd"}})

    def stoere():
        s3.vor_put = None
        s3.setze(bss.ARTEFAKT_KEY, {"fremd:1": {"text": "fremd"},
                                    "fremd:2": {"text": "noch einer"}})

    s3.vor_put = stoere
    bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
            generate=lambda inp: "ok", log=lambda *a: None)
    store = s3.json(bss.ARTEFAKT_KEY)
    assert set(store) == {"fremd:1", "fremd:2", "heidekamp:451277"}


# --- Deadman ---------------------------------------------------------------

@pytest.mark.parametrize("stats,gesund", [
    ({"versucht": 0, "generated": 0, "errors": 0}, True),    # nichts zu tun
    ({"versucht": 3, "generated": 3, "errors": 0}, True),
    ({"versucht": 3, "generated": 2, "errors": 1}, False),   # OpenAI kaputt
    ({"versucht": 0, "generated": 0, "errors": 0}, True),
])
def test_lauf_gesund(stats, gesund):
    assert bss.lauf_gesund(stats) is gesund


def test_run_ohne_fenster_liest_nicht_einmal_den_sitzungsindex(monkeypatch):
    """Der abgeschaltete Pass darf KEIN I/O machen.

    `sitzungen.json` ist 8 MB; sie stündlich zu laden, nur um danach
    festzustellen, dass das Fenster 0 ist, wäre ein stiller Dauer-Download —
    und in den `main()`-Tests ein echter Netzzugriff.
    """
    monkeypatch.setattr(bss, "FENSTER_TAGE", 0)

    def platzt():
        raise AssertionError("sitzungen.json wurde geladen")

    monkeypatch.setattr(bss.ftidx, "_load_sitzungen", platzt)
    monkeypatch.setattr(bss.s3util, "get_client", platzt)
    stats = bss.run(log=lambda *a: None)
    assert stats["kandidaten"] == 0 and stats["pending"] == 0


# --- Notausgang: Einladung ohne ein einziges Thema -------------------------

def test_run_speichert_keine_vorschau_wenn_das_modell_abwinkt(monkeypatch):
    """Eine Tagesordnung aus reinen Formalia bekommt KEINE Vorschau.

    Gemessen an einem Bauausschuss eines Amtsportals (18.06.2026): die
    Einladung führt Begrüßung, Tagesordnung, Protokollführung,
    Einwohnerfragestunde, Anfragen — und einen nichtöffentlichen Punkt
    „Grundstücksangelegenheiten". Ohne Notausgang füllt das Modell die Lücke
    mit genau dem Rauschen, das es ausblenden soll, macht den
    nichtöffentlichen Punkt zur Nachricht und erfindet eine Begründung dazu.
    Hier gilt die Hausregel: lieber schweigen als raten.
    """
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: bss.KEINE_VORSCHAU, log=lambda *a: None)
    assert stats["kein_thema"] == 1 and stats["generated"] == 0
    eintrag = s3.json(bss.ARTEFAKT_KEY)["heidekamp:451277"]
    assert eintrag["uebersprungen"] == "kein_thema" and "text" not in eintrag


def test_notausgang_vertraegt_punkt_und_leerzeichen(monkeypatch):
    # Modelle hängen gern einen Punkt an oder setzen die Antwort in Anführung.
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    for antwort in (" KEINE VORSCHAU ", "KEINE VORSCHAU.", "„KEINE VORSCHAU“"):
        s3 = _bucket({SIDECAR: LANG})
        stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                        generate=lambda inp, a=antwort: a, log=lambda *a: None)
        assert stats["kein_thema"] == 1, antwort


def test_notausgang_trifft_keinen_echten_text(monkeypatch):
    # Eine Vorschau, die den Begriff bloss erwaehnt, bleibt eine Vorschau.
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    stats = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: "Der Rat berät über KEINE VORSCHAU und mehr.",
                    log=lambda *a: None)
    assert stats["generated"] == 1 and stats["kein_thema"] == 0


def test_kein_thema_marker_wird_nicht_erneut_gefragt(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    s3 = _bucket({SIDECAR: LANG})
    bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
            generate=lambda inp: bss.KEINE_VORSCHAU, log=lambda *a: None)
    zweiter = bss.run(s3=s3, sitzungen=[_sitzung()], heute=HEUTE,
                      generate=lambda inp: "nie", log=lambda *a: None)
    assert zweiter["pending"] == 0


def test_ohne_einladungs_prompt_bleibt_der_pass_aus(monkeypatch):
    """Ohne hinterlegten Prompt fragt der Pass nie, auch mit Fenster."""
    monkeypatch.setattr(summary_prompt, "EINLADUNG_PROMPT", None)
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)

    def platzt(*a, **k):
        raise AssertionError("ohne Prompt darf nichts geladen werden")

    monkeypatch.setattr(bss.ftidx, "_load_sitzungen", platzt)
    monkeypatch.setattr(bss.s3util, "get_client", platzt)
    stats = bss.run(generate=platzt, heute=HEUTE, log=lambda *a: None)
    assert stats["aus"] is True
    assert bss.lauf_gesund(stats) is False


def test_abgeschalteter_pass_pingt_den_deadman_NICHT(monkeypatch):
    """Ein Pass, der gar nicht laeuft, darf keine Gesundheit melden.

    Das ist genau die Defektform aus der CLAUDE.md: ein stiller Ausfall wirft
    nichts. Faellt `SITZUNGS_SUMMARY_FENSTER_TAGE` weg (vergessenes Env, neu
    deployter Job), stuende der Pass still und der Deadman meldete weiter
    gruen. Umgekehrt ist ein bewusstes Abschalten kein Grund fuer einen
    Dauer-Alarm — dann gehoert der Check pausiert, nicht der Ping gefaelscht.
    """
    monkeypatch.setattr(bss, "FENSTER_TAGE", 0)
    stats = bss.run(s3=_bucket({}), sitzungen=[_sitzung()], heute=HEUTE,
                    generate=lambda inp: "nie", log=lambda *a: None)
    assert stats["aus"] is True
    assert bss.lauf_gesund(stats) is False


def test_laufender_pass_ohne_arbeit_ist_gesund(monkeypatch):
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    stats = bss.run(s3=_bucket({}), sitzungen=[], heute=HEUTE,
                    generate=lambda inp: "nie", log=lambda *a: None)
    assert stats["aus"] is False and bss.lauf_gesund(stats) is True


# ---------------------------------------------------------------------------
# Prompt-Artefakt: damit die Oberflaeche mit DEMSELBEN Prompt nacherzeugen kann
# ---------------------------------------------------------------------------
class TestPromptArtefakt:
    def test_traegt_prompt_modell_und_version(self):
        a = bss.build_prompt_artifact()
        assert a["prompt_version"] == bss.PROMPT_VERSION
        assert a["model"] == bss.openai_summary._model()
        assert a["max_completion_tokens"] == bss.openai_summary.MAX_COMPLETION_TOKENS
        assert a["reasoning_effort"] == bss.openai_summary._reasoning_effort()

    def test_prompt_kommt_als_vorlage_mit_platzhalter(self):
        """Der Rollentext traegt {GEBIET}; die Karte geht mit, damit die
        Oberflaeche dieselbe Region einsetzt wie dieser Pass, statt sie als
        TS-Kopie zu pflegen (Muster build_summaries.build_prompt_artifact)."""
        a = bss.build_prompt_artifact()
        assert summary_prompt.GEBIET_PLATZHALTER in a["prompt_template"]
        assert a["gebiete"] == dict(summary_prompt.GEBIETE)
        assert a["gebiet_platzhalter"] == summary_prompt.GEBIET_PLATZHALTER
        assert a["gebiet_unbekannt"] == summary_prompt.GEBIET_UNBEKANNT

    def test_prompt_ist_abwaertskompatibel_schon_gefuellt(self):
        a = bss.build_prompt_artifact()
        assert summary_prompt.GEBIET_PLATZHALTER not in a["prompt"]
        assert summary_prompt.GEBIET_DEFAULT in a["prompt"]

    def test_traegt_die_rahmen_des_modell_inputs(self):
        """Prefix, Suffix und der Deckel fuer die Zahl der Einladungen — ohne
        sie baute die Oberflaeche einen anderen Input als der Nachtlauf."""
        a = bss.build_prompt_artifact()
        assert a["input_prefix"] == summary_prompt.EINLADUNG_PREFIX
        assert a["input_suffix"] == summary_prompt.EINLADUNG_SUFFIX
        assert a["max_einladungen"] == summary_prompt.MAX_EINLADUNGEN

    def test_der_eigene_schluessel_kollidiert_nicht_mit_dem_vorlagen_artefakt(self):
        import build_summaries
        assert bss.PROMPT_ARTIFACT_KEY != build_summaries.PROMPT_ARTIFACT_KEY
