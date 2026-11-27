"""Eine spät angeschlossene Kommune bekommt Zusammenfassungen erst ab Einbau minus drei Monate.

Vorgabe beim Anschluss von Sande, Wangerland und Wilhelmshaven:
Kurzzusammenfassungen für die letzten drei Monate, danach laufend. Der Bestand
dieser Kommunen reicht aber wie überall zwölf Monate zurück, und `pending()`
reiht FEHLENDE Zusammenfassungen vor veralteten — der stündliche Lauf würde die
übrigen neun Monate still nachholen (dieselbe Falle wie beim Archiv eines Stadtportals,
s. `test_summaries_alters_bremse.py`). Die Bremse hängt deshalb dauerhaft am
Code, nicht an einem Einmal-Lauf.

Sie ist ein STICHTAG je Slug, kein rollierendes Fenster: ein rollierendes
Fenster schnitte auch die laufend neu eingehenden Vorlagen ab, sobald sie älter
als drei Monate werden und ihr Beratungsstand sich ändert. Der Stichtag trifft
nur, was vor dem Einbau schon da war.
"""
import build_summaries as bs


def _rec(id_, slug, datum, art="Beschlussvorlage"):
    return {"id": id_, "slug": slug, "vorlagenart": art,
            "freigabedatum": datum, "betreff": "x", "dokumente": []}


def test_sande_wangerland_und_wilhelmshaven_tragen_einen_stichtag():
    for slug in ("wangerland", "sande", "wilhelmshaven"):
        assert bs.ZUSAMMENFASSUNG_AB[slug] == "2026-06-23"

def test_jeder_stichtag_gehoert_zu_einer_eingetragenen_kommune():
    import adapter_allris, adapter_allrisnet, adapter_gremieninfo
    import adapter_oparl, adapter_regisafe, adapter_session
    eingetragen = set()
    for mod in (adapter_allris, adapter_allrisnet, adapter_gremieninfo,
                adapter_oparl, adapter_regisafe, adapter_session):
        eingetragen |= set(getattr(mod, "CITIES", {}))
    assert set(bs.ZUSAMMENFASSUNG_AB) <= eingetragen


def test_vorlagen_vor_dem_stichtag_fallen_heraus():
    alt = _rec("sande:1", "sande", "2026-06-22")
    grenze = _rec("sande:2", "sande", "2026-06-23")
    neu = _rec("sande:3", "sande", "2026-09-01")
    assert bs.ab_stichtag([alt, grenze, neu]) == [grenze, neu]


def test_kommunen_ohne_stichtag_bleiben_unberuehrt():
    portal_a = _rec("oparla:1", "oparla", "2025-10-01")
    assert bs.ab_stichtag([portal_a]) == [portal_a]


def test_ohne_freigabedatum_wird_zusammengefasst():
    ohne = _rec("sande:1", "sande", None)
    kaputt = _rec("sande:2", "sande", "irgendwann")
    assert bs.ab_stichtag([ohne, kaputt]) == [ohne, kaputt]


def test_run_betrachtet_nur_vorlagen_ab_dem_stichtag(monkeypatch):
    """Ende-zu-Ende: auch ohne gesetzte Alters-Bremse bleibt der Altbestand draußen."""
    import s3util
    from test_build_summaries import _FakeS3

    monkeypatch.setattr(bs, "MAX_ALTER_TAGE", 0)
    s3 = _FakeS3()
    vorher = [_rec(f"wilhelmshaven:{i}", "wilhelmshaven", "2026-01-15")
              for i in range(5)]
    nachher = [_rec("wilhelmshaven:neu", "wilhelmshaven", "2026-08-01")]
    gerufen = []

    def _gen(*a, **kw):
        gerufen.append(a)
        return {"summary": "x", "model": "m", "usage": {}}

    monkeypatch.setattr(s3util, "get_client", lambda: s3)
    stats = bs.run(s3=s3, records=vorher + nachher, sitzungen=[],
                   generate=_gen, log=lambda *a, **k: None)
    assert stats["pending"] == 1
    assert gerufen == []


# --- Einbau-Stichtag je Vorlagenart -----------------------------------------
# Die Sitzungs- und Berichtsvorlagen bekamen ihren Prompt am 2026-09-23. Die
# letzten drei Monate hat Claude Code einmalig zusammengefasst (keine
# API-Kosten), danach läuft der stündliche OpenAI-Pass wie für alle Arten.
# Ohne Stichtag holte er gut 950 Altvorlagen im 500-Tage-Fenster still nach.

NEUE_ARTEN = ("Sitzungsvorlage", "Vorlage", "Allgemeine Vorlage",
              "Tischvorlage", "Tischvorlage Fürstenau", "Orientierungsvorlage",
              "Berichtsvorlage", "Bericht", "Bericht des Bürgermeisters")


def test_die_neuen_vorlagenarten_tragen_einen_stichtag():
    for art in NEUE_ARTEN:
        assert bs.ZUSAMMENFASSUNG_AB_ART[art] == "2026-06-23"


def test_stichtag_der_art_trifft_nur_den_altbestand():
    alt = _rec("musterort:1", "musterort", "2026-06-22", art="Sitzungsvorlage")
    neu = _rec("musterort:2", "musterort", "2026-09-30", art="Sitzungsvorlage")
    antrag = _rec("musterort:3", "musterort", "2025-10-01", art="Antrag")
    ohne = _rec("musterort:4", "musterort", None, art="Sitzungsvorlage")
    assert bs.ab_stichtag([alt, neu, antrag, ohne]) == [neu, antrag, ohne]


def test_die_arten_ohne_prompt_laufen_nicht_ueber_den_stuendlichen_pass():
    # Im Open-Source-Stand haben diese Arten keinen Prompt (summary_prompt,
    # Kommentar über PROMPTS). Der Stichtag bleibt wirkungslos stehen.
    for art in NEUE_ARTEN:
        rec = _rec("x:1", "musterort", "2026-09-30", art=art)
        assert bs.pending([rec], {}) == [], art


SPAETER_EINGEBAUT = ("papenburg",)


def test_papenburg_traegt_einen_stichtag():
    """Gleiche Regel wie bei Sande: drei Monate vor dem Einbau."""
    for slug in SPAETER_EINGEBAUT:
        assert bs.ZUSAMMENFASSUNG_AB[slug] == "2026-06-23", slug


def test_undatierte_vorlage_einer_neuen_kommune_bleibt_drin():
    """Pappelwiese und die ALLRIS-classic-Kommunen datieren über die früheste
    Beratung; fehlt sie, gilt die Regel von `juenger_als`: drin lassen."""
    r = _rec("allrisnetg:1", "allrisnetg", None)
    assert bs.ab_stichtag([r]) == [r]
