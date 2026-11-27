"""Tests für den Beschluss-Status-Pass.

Kein Netz, kein GCS, kein LLM: die Auswahl-/Merge-Helfer laufen gegen kleine
explorer-Records, `run()` gegen einen Fake-Bucket und einen gestubbten
Klassifikator (Muster test_build_summaries.py).
"""

import json

from google.api_core import exceptions as gexc

import beschluss_prompt
import build_beschluss_status as bs
import llm

AUSZUG_RAT = ("Zu 5.2 Sanierung der Turnhalle VO/2026/118 Beschluss: Die "
              "Turnhalle wird saniert. Abstimmungsergebnis: Einstimmig angenommen")
AUSZUG_AUSSCHUSS = ("TOP 6 Sanierung der Turnhalle Vorlage: VO/2026/118 Der "
                    "Ausschuss empfiehlt einstimmig, die Turnhalle zu sanieren.")


def _fund(auszug, sid, datum, ergebnis=True, gremium="Rat"):
    return {"sitzung_id": sid, "gremium": gremium, "sitzungsdatum": datum,
            "pdf_url": f"https://example/{sid}.pdf", "auszug": auszug,
            "ergebnis": ergebnis}


def _rec(id_="melle:1", art="Beschlussvorlage", beratungen=None):
    return {"id": id_, "slug": "melle", "vorlagenart": art,
            "vorlagennummer": "VO/2026/118", "betreff": "Sanierung Turnhalle",
            "beratungen": beratungen or []}


def _index(vid="melle:1", fundstellen=None):
    return {"gescannt": {}, "fundstellen": {vid: list(fundstellen or [])}}


class TestStandFuer:
    def test_juengste_fundstelle_mit_ergebnis_gewinnt(self):
        stand = bs.stand_fuer(_rec(), _index(fundstellen=[
            _fund(AUSZUG_AUSSCHUSS, "s1", "2026-04-23", gremium="Bauausschuss"),
            _fund(AUSZUG_RAT, "s2", "2026-06-17"),
        ]))
        assert stand["stufe"] == "protokoll"
        assert stand["quelle"]["sitzung_id"] == "s2"

    def test_blosse_erwaehnung_zaehlt_nicht_als_station(self):
        """Eine Vorlage, die in einem fremden TOP nur genannt wird, ist nicht
        behandelt — sonst stünde „beschlossen" über einer Vorlage ohne
        Abstimmung."""
        assert bs.stand_fuer(_rec(), _index(fundstellen=[
            _fund("TOP 3 Verschiedenes VO/2026/118 wird erwähnt", "s1",
                  "2026-06-17", ergebnis=False)])) == {}

    def test_ohne_jeden_beleg_kein_stand(self):
        assert bs.stand_fuer(_rec(), _index(fundstellen=[])) == {}

    def test_art_ohne_entscheidung_bekommt_keinen_stand(self):
        """Eine Mitteilungsvorlage wird nicht beschlossen."""
        assert bs.stand_fuer(
            _rec(art="Mitteilungsvorlage"),
            _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])) == {}

    def test_ergebnis_label_allein_ergibt_die_schwaechere_stufe(self):
        stand = bs.stand_fuer(
            _rec(beratungen=[
                {"gremium": "Bauausschuss", "sitzungsdatum": "2026-04-23",
                 "beschluss": "ungeänderte Empfehlung"},
                {"gremium": "Rat", "sitzungsdatum": "2026-06-17",
                 "beschluss": "ungeändert beschlossen"}]),
            _index(fundstellen=[]))
        assert stand["stufe"] == "beratungsfolge"
        assert stand["quelle"]["gremium"] == "Rat"

    def test_eine_spaetere_kenntnisnahme_ersetzt_die_entscheidung_nicht(self):
        """Musterstadt reicht beschlossene Vorlagen anschließend durch die
        Fachausschüsse: „Rat, 19.05., ungeändert beschlossen" gefolgt von
        „Schul- und Sportausschuss, 25.06., zur Kenntnis genommen". Die zeitlich
        LETZTE Station wäre die Kenntnisnahme — die Pille zeigte dann
        `kenntnisnahme` statt `angenommen`. Dieselbe Ausnahme, die
        `ist_vorberatung` schon kennt."""
        stand = bs.stand_fuer(
            _rec(beratungen=[
                {"gremium": "Rat", "sitzungsdatum": "2026-05-19",
                 "status": "Entscheidung", "beschluss": "ungeändert beschlossen"},
                {"gremium": "Schul- und Sportausschuss", "sitzungsdatum": "2026-06-25",
                 "status": "Kenntnisnahme", "beschluss": "zur Kenntnis genommen"}]),
            _index(fundstellen=[]))
        assert stand["quelle"]["gremium"] == "Rat"

    def test_ohne_entscheidende_station_zaehlt_weiter_die_letzte(self):
        """Eine Vorlage, die NUR zur Kenntnis genommen wurde, behält ihr
        Ergebnis — sonst verschwiege die Ansicht, was tatsächlich geschah."""
        stand = bs.stand_fuer(
            _rec(beratungen=[
                {"gremium": "Ausschuss A", "sitzungsdatum": "2026-05-19",
                 "status": "Kenntnisnahme", "beschluss": "zur Kenntnis genommen"},
                {"gremium": "Ausschuss B", "sitzungsdatum": "2026-06-25",
                 "status": "Kenntnisnahme", "beschluss": "zur Kenntnis genommen"}]),
            _index(fundstellen=[]))
        assert stand["quelle"]["gremium"] == "Ausschuss B"

    def test_protokoll_schlaegt_das_label(self):
        """Das Label ist ein Snapshot vom Erst-Scrape, der Protokolltext die
        belastbare Quelle."""
        stand = bs.stand_fuer(
            _rec(beratungen=[{"gremium": "Rat", "sitzungsdatum": "2026-06-17",
                              "beschluss": "vertagt"}]),
            _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")]))
        assert stand["stufe"] == "protokoll"


class TestKlassifiziereLabel:
    """Die Stufe ohne Modellaufruf."""

    def test_label_wird_ohne_llm_zugeordnet(self):
        stand = bs.stand_fuer(
            _rec(beratungen=[{"gremium": "Rat", "sitzungsdatum": "2026-06-17",
                              "beschluss": "abgelehnt"}]),
            _index(fundstellen=[]))
        assert bs.klassifiziere(_rec(), stand, llm_aufruf=None) == {
            "ergebnis": "abgelehnt", "mehrheit": "unklar", "beleg": ""}

    def test_label_stufe_behauptet_nie_ein_abstimmungsverhaeltnis(self):
        stand = bs.stand_fuer(
            _rec(beratungen=[{"gremium": "Rat", "sitzungsdatum": "2026-06-17",
                              "beschluss": "ungeändert beschlossen"}]),
            _index(fundstellen=[]))
        assert bs.klassifiziere(_rec(), stand, llm_aufruf=None)["mehrheit"] == "unklar"


class TestKlassifiziereProtokoll:
    """Die Stufe mit Modellaufruf."""

    def _stand(self, auszug=AUSZUG_RAT):
        return bs.stand_fuer(_rec(), _index(fundstellen=[
            _fund(auszug, "s2", "2026-06-17")]))

    def test_modellantwort_wird_uebernommen(self):
        antwort = {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                   "beleg": "Abstimmungsergebnis: Einstimmig angenommen"}
        assert bs.klassifiziere(_rec(), self._stand(),
                                llm_aufruf=lambda *a, **k: antwort) == antwort

    def test_erfundener_beleg_landet_als_unbeurteilt(self):
        antwort = {"ergebnis": "abgelehnt", "mehrheit": "mehrheitlich",
                   "beleg": "Der Rat lehnt ab."}
        assert bs.klassifiziere(
            _rec(), self._stand(),
            llm_aufruf=lambda *a, **k: antwort) == beschluss_prompt.UNBEURTEILT

    def test_der_auszug_der_juengsten_station_geht_ins_modell(self):
        gesehen = {}

        def _aufruf(system, user, **kw):
            gesehen["user"] = user
            return {"ergebnis": "unklar", "mehrheit": "unklar", "beleg": ""}

        bs.klassifiziere(_rec(), self._stand(), llm_aufruf=_aufruf)
        assert AUSZUG_RAT in gesehen["user"]

    def _payload(self, monkeypatch, env):
        """Payload, den der Pass wie im Nachlauf (backend="openai") sendet."""
        import llm
        import s3util
        monkeypatch.setattr(s3util, "_ENV", dict(env))
        seen = {}

        def post_chat(payload, **kw):
            seen.update(payload)
            return {"choices": [{"finish_reason": "stop", "message": {
                "content": '{"ergebnis": "unklar", "mehrheit": "unklar", "beleg": ""}'}}]}

        monkeypatch.setattr(llm.openai_client, "post_chat", post_chat)
        bs.klassifiziere(_rec(), self._stand(), backend="openai")
        return seen

    def test_laeuft_auf_luna_mit_mittlerem_denken(self, monkeypatch):
        """Messung 2026-09-24: 2 statt 29 falsche Ergebnisse gegen nano."""
        p = self._payload(monkeypatch, {})
        assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")

    def test_abo_env_reisst_den_beschluss_status_nicht_mit(self, monkeypatch):
        p = self._payload(monkeypatch, {"OPENAI_MODEL_URTEIL": "gpt-5.4-nano",
                                        "OPENAI_EFFORT_URTEIL": "none"})
        assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")

    def test_eigene_env_schlaegt_default(self, monkeypatch):
        p = self._payload(monkeypatch, {"OPENAI_MODEL_BESCHLUSS": "gpt-5.4-mini",
                                        "OPENAI_EFFORT_BESCHLUSS": "low"})
        assert (p["model"], p["reasoning_effort"]) == ("gpt-5.4-mini", "low")


def _artefakt(status=None):
    return {"version": 1, "arten": sorted(beschluss_prompt.STATUS_ARTEN),
            "status": dict(status or {})}


class TestPending:
    def test_vorlage_ohne_eintrag_steht_an(self):
        rec = _rec()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        assert [r["id"] for r, _ in bs.pending([rec], _artefakt(), idx)] == ["melle:1"]

    def test_gleicher_stand_heisst_nichts_tun(self):
        rec = _rec()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        fp = bs.stand_fuer(rec, idx)["fingerprint"]
        assert bs.pending([rec], _artefakt({"melle:1": {"fingerprint": fp}}), idx) == []

    def test_spaeter_eintreffendes_protokoll_loest_neu_aus(self):
        rec = _rec()
        alt = _index(fundstellen=[_fund(AUSZUG_AUSSCHUSS, "s1", "2026-04-23")])
        neu = _index(fundstellen=[_fund(AUSZUG_AUSSCHUSS, "s1", "2026-04-23"),
                                  _fund(AUSZUG_RAT, "s2", "2026-06-17")])
        fp_alt = bs.stand_fuer(rec, alt)["fingerprint"]
        assert len(bs.pending([rec], _artefakt({"melle:1": {"fingerprint": fp_alt}}), neu)) == 1

    def test_fehlende_stehen_vor_veralteten(self):
        """Sonst brauchte der Nachzieh-Bestand den Lauf-Deckel Stunde um Stunde
        auf und frische Beschlüsse verhungerten."""
        idx = {"gescannt": {}, "fundstellen": {
            "melle:1": [_fund(AUSZUG_AUSSCHUSS, "s1", "2026-04-23")],
            "melle:2": [_fund(AUSZUG_RAT, "s2", "2026-06-17")]}}
        alt = _rec("melle:1")
        neu = _rec("melle:2")
        veralteter_fp = "ueberholt"
        todo = bs.pending([alt, neu],
                          _artefakt({"melle:1": {"fingerprint": veralteter_fp}}), idx)
        assert [r["id"] for r, _ in todo] == ["melle:2", "melle:1"]


class _FakeBlob:
    def __init__(self, s3, key):
        self.name = key
        self._data = s3.objects[key]
        self.generation = s3.generations.get(key, 0)

    def download_as_bytes(self):
        return self._data


class _FakeS3:
    """Minimaler Bucket-Ersatz inkl. GCS-Generationen (Muster
    test_build_summaries._FakeS3)."""

    def __init__(self, objects=None):
        self.objects = {k: (v if isinstance(v, bytes) else v.encode())
                        for k, v in (objects or {}).items()}
        self.generations = {k: 1 for k in self.objects}

    def _store(self, key, data, if_generation_match=None):
        current = self.generations.get(key, 0)
        if if_generation_match is not None and if_generation_match != current:
            raise gexc.PreconditionFailed(f"412: {key}")
        self.objects[key] = data if isinstance(data, bytes) else data.encode()
        self.generations[key] = current + 1

    def get_blob(self, key):
        return _FakeBlob(self, key) if key in self.objects else None

    def blob(self, key):
        outer = self

        class _W:
            def __init__(self):
                self.cache_control = None

            def upload_from_string(self, data, content_type=None,
                                   if_generation_match=None):
                outer._store(key, data, if_generation_match)

        return _W()


def _gelesen(s3):
    return json.loads(s3.objects[bs.STATUS_KEY].decode())


class TestRun:
    def _lauf(self, s3, records, index, antwort=None, **kw):
        return bs.run(s3=s3, records=records, index=index,
                      llm_aufruf=lambda *a, **k: antwort,
                      now="2026-08-24T10:00:00+00:00", **kw)

    def test_schreibt_den_klassifizierten_stand(self):
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        stats = self._lauf(s3, [_rec()], idx, antwort={
            "ergebnis": "angenommen", "mehrheit": "einstimmig",
            "beleg": "Abstimmungsergebnis: Einstimmig angenommen"})
        eintrag = _gelesen(s3)["status"]["melle:1"]
        assert stats["klassifiziert"] == 1
        assert (eintrag["ergebnis"], eintrag["mehrheit"]) == ("angenommen", "einstimmig")
        assert eintrag["stufe"] == "protokoll"
        assert eintrag["gremium"] == "Rat" and eintrag["sitzungsdatum"] == "2026-06-17"
        assert eintrag["pdf_url"] == "https://example/s2.pdf"

    def test_unbeurteilte_vorlage_wird_trotzdem_gespeichert(self):
        """Sonst liefe der stündliche Lauf auf eigene Kosten ewig gegen einen
        Auszug an, aus dem sich nichts lesen lässt."""
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        self._lauf(s3, [_rec()], idx, antwort={
            "ergebnis": "unklar", "mehrheit": "unklar", "beleg": ""})
        assert _gelesen(s3)["status"]["melle:1"]["ergebnis"] == "unklar"
        # und beim nächsten Lauf steht nichts mehr an
        assert bs.pending([_rec()], _gelesen(s3), idx) == []

    def test_modellfehler_wird_gezaehlt_und_nichts_gespeichert(self):
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])

        def _boom(*a, **k):
            raise llm.LLMError("Rate-Limit")

        stats = bs.run(s3=s3, records=[_rec()], index=idx, llm_aufruf=_boom,
                       now="2026-08-24T10:00:00+00:00")
        assert stats["errors"] == 1 and stats["klassifiziert"] == 0
        # Ein Lauf ohne einen einzigen Erfolg fasst das Artefakt nicht an: es
        # behält seine Generation, das Frontend seinen Cache.
        assert bs.STATUS_KEY not in s3.objects

    def test_label_stufe_kommt_ohne_modell_aus(self):
        s3 = _FakeS3()

        def _nie(*a, **k):
            raise AssertionError("auf der Label-Stufe darf kein Modell laufen")

        stats = bs.run(
            s3=s3, index=_index(fundstellen=[]), llm_aufruf=_nie,
            records=[_rec(beratungen=[{"gremium": "Rat",
                                       "sitzungsdatum": "2026-06-17",
                                       "beschluss": "vertagt"}])],
            now="2026-08-24T10:00:00+00:00")
        assert stats["beratungsfolge"] == 1
        assert _gelesen(s3)["status"]["melle:1"]["ergebnis"] == "vertagt"

    def test_dry_run_schreibt_nichts(self):
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        self._lauf(s3, [_rec()], idx, dry_run=True, antwort={
            "ergebnis": "angenommen", "mehrheit": "einstimmig",
            "beleg": "Abstimmungsergebnis: Einstimmig angenommen"})
        assert bs.STATUS_KEY not in s3.objects

    def test_limit_deckelt_den_lauf(self):
        s3 = _FakeS3()
        idx = {"gescannt": {}, "fundstellen": {
            "melle:1": [_fund(AUSZUG_RAT, "s1", "2026-06-17")],
            "melle:2": [_fund(AUSZUG_RAT, "s2", "2026-06-17")]}}
        stats = self._lauf(s3, [_rec("melle:1"), _rec("melle:2")], idx, limit=1,
                           antwort={"ergebnis": "angenommen", "mehrheit": "unklar",
                                    "beleg": "Die Turnhalle wird saniert."})
        assert stats["klassifiziert"] == 1
        assert len(_gelesen(s3)["status"]) == 1

    def test_fremder_schreiber_zwischen_lesen_und_schreiben_geht_nicht_verloren(self):
        """Read-merge-write mit Precondition: der Stundenlauf und ein lokaler
        Backfill treffen sich (gemessener Vorfall 2026-08-21 bei summaries.json)."""
        s3 = _FakeS3({bs.STATUS_KEY: json.dumps(_artefakt()).encode()})
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-06-17")])
        echt = s3._store
        gestoert = {"n": 0}

        def _stoere(key, data, if_generation_match=None):
            if gestoert["n"] == 0 and if_generation_match is not None:
                gestoert["n"] = 1
                echt(key, json.dumps(
                    _artefakt({"fremd:1": {"ergebnis": "abgelehnt"}})).encode())
            return echt(key, data, if_generation_match)

        s3._store = _stoere
        self._lauf(s3, [_rec()], idx, antwort={
            "ergebnis": "angenommen", "mehrheit": "einstimmig",
            "beleg": "Abstimmungsergebnis: Einstimmig angenommen"})
        status = _gelesen(s3)["status"]
        assert "fremd:1" in status and "melle:1" in status


class TestVorberatung:
    """Eine Station, hinter der noch eine weitere liegt, hat nicht entschieden."""

    def _stand(self, beratungen):
        return bs.stand_fuer(_rec(beratungen=beratungen), _index(fundstellen=[
            _fund(AUSZUG_RAT, "s2", "2026-06-18", gremium="Fachausschuss")]))

    def _eintrag(self, beratungen, ergebnis="angenommen"):
        rec = _rec(beratungen=beratungen)
        stand = self._stand(beratungen)
        return bs.baue_eintrag(
            stand, {"ergebnis": ergebnis, "mehrheit": "einstimmig", "beleg": "x"},
            model="m", now="2026-08-24T10:00:00+00:00", rec=rec)

    def test_angenommen_wird_zu_empfohlen_wenn_noch_ein_gremium_folgt(self):
        # Der Fachausschuss "beschliesst" laut Protokoll, aber Kreisausschuss und
        # Kreistag stehen noch aus — entschieden ist damit nichts.
        e = self._eintrag([
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
            {"gremium": "Kreistag", "sitzungsdatum": "2026-06-29"},
        ])
        assert e["ergebnis"] == "empfohlen"
        assert e["roh_ergebnis"] == "angenommen"
        assert e["mehrheit"] == "einstimmig"

    def test_letzte_station_bleibt_angenommen(self):
        e = self._eintrag([
            {"gremium": "Vorberatung", "sitzungsdatum": "2026-05-02"},
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
        ])
        assert e["ergebnis"] == "angenommen"
        assert "roh_ergebnis" not in e

    def test_undatierte_station_macht_aus_einer_entscheidung_keine_vorberatung(self):
        # Ein Verwaltungsausschuss tagt nichtöffentlich und bekommt nie
        # einen Termin; ohne Datum ist keine Reihenfolge feststellbar.
        e = self._eintrag([
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
            {"gremium": "Verwaltungsausschuss", "sitzungsdatum": None},
        ])
        assert e["ergebnis"] == "angenommen"

    def test_nur_die_annahme_wird_abgeschwaecht(self):
        # Für eine abgelehnte Vorberatung gibt es keinen eigenen Wert, und einen
        # für vier Fälle zu erfinden waere teurer als der Gewinn.
        e = self._eintrag([
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
            {"gremium": "Kreistag", "sitzungsdatum": "2026-06-29"},
        ], ergebnis="abgelehnt")
        assert e["ergebnis"] == "abgelehnt"


class TestNachziehen:
    """Die deterministischen Regeln neu anwenden, ohne das Modell zu fragen."""

    def test_bestandseintrag_wird_zur_vorberatung_abgeschwaecht(self):
        rec = _rec(beratungen=[
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
            {"gremium": "Kreistag", "sitzungsdatum": "2026-06-29"},
        ])
        art = _artefakt({"melle:1": {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                                     "sitzungsdatum": "2026-06-18", "stufe": "protokoll"}})
        n = bs.nachziehen([rec], art)
        assert n == 1
        assert art["status"]["melle:1"]["ergebnis"] == "empfohlen"
        assert art["status"]["melle:1"]["roh_ergebnis"] == "angenommen"

    def test_zweiter_lauf_aendert_nichts(self):
        rec = _rec(beratungen=[
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-06-18"},
            {"gremium": "Kreistag", "sitzungsdatum": "2026-06-29"},
        ])
        art = _artefakt({"melle:1": {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                                     "sitzungsdatum": "2026-06-18", "stufe": "protokoll"}})
        bs.nachziehen([rec], art)
        assert bs.nachziehen([rec], art) == 0


class TestVorberatungKenntnisnahme:
    """Eine Kenntnisnahme NACH der Entscheidung macht sie nicht vorläufig."""

    def _eintrag(self, beratungen):
        rec = _rec(beratungen=beratungen)
        stand = bs.stand_fuer(rec, _index(fundstellen=[
            _fund(AUSZUG_RAT, "s2", "2026-05-19", gremium="Rat")]))
        return bs.baue_eintrag(
            stand, {"ergebnis": "angenommen", "mehrheit": "mehrheitlich", "beleg": "x"},
            model="m", now="2026-08-24T10:00:00+00:00", rec=rec)

    def test_spaetere_kenntnisnahme_schwaecht_nicht_ab(self):
        # Manche Städte reichen beschlossene Vorlagen anschließend durch die
        # Fachausschüsse — zur Kenntnis, nicht zur Entscheidung.
        e = self._eintrag([
            {"gremium": "Rat", "sitzungsdatum": "2026-05-19", "status": "Entscheidung"},
            {"gremium": "Schul- und Sportausschuss", "sitzungsdatum": "2026-06-25",
             "status": "Kenntnisnahme"},
        ])
        assert e["ergebnis"] == "angenommen"

    def test_eine_spaetere_entscheidung_schwaecht_weiterhin_ab(self):
        e = self._eintrag([
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-05-19",
             "status": "Vorberatung"},
            {"gremium": "Ausschuss", "sitzungsdatum": "2026-06-25",
             "status": "Kenntnisnahme"},
            {"gremium": "Rat", "sitzungsdatum": "2026-06-29", "status": "Entscheidung"},
        ])
        assert e["ergebnis"] == "empfohlen"

    def test_ohne_angabe_bleibt_es_bei_der_vorsichtigen_lesart(self):
        # Session/OParl füllen `status` nicht durchgängig; ohne Angabe ist die
        # Abschwächung die konservative Wahl.
        e = self._eintrag([
            {"gremium": "Fachausschuss", "sitzungsdatum": "2026-05-19"},
            {"gremium": "Rat", "sitzungsdatum": "2026-06-29"},
        ])
        assert e["ergebnis"] == "empfohlen"


class TestLabelAlsRueckfall:
    """Gemeldet aus der Redaktion (VO/2023/8169): das RIS sagt „ungeändert
    beschlossen", die Karte zeigte gar keine Status-Pille. Das Protokoll-Urteil
    war `unklar` und schlug trotzdem den eindeutigen Ergebnis-Vermerk des RIS."""

    BERATUNGEN = [
        {"gremium": "Ausschuss", "sitzungsdatum": "2023-11-30", "beschluss": "vertagt"},
        {"gremium": "Ausschuss", "sitzungsdatum": "2024-01-18",
         "beschluss": "ungeändert beschlossen"}]

    def test_ein_neuerer_ris_vermerk_schlaegt_ein_aelteres_protokoll(self):
        """Das Protokoll der jüngeren Sitzung ist oft noch nicht da; ohne diese
        Regel stünde über einem Beschluss weiter das Urteil der Vorberatung."""
        stand = bs.stand_fuer(
            _rec(beratungen=self.BERATUNGEN),
            _index(fundstellen=[_fund(AUSZUG_AUSSCHUSS, "s1", "2023-11-30",
                                      gremium="Ausschuss")]))
        assert stand["stufe"] == "beratungsfolge"
        assert stand["quelle"]["sitzungsdatum"] == "2024-01-18"

    def test_unklares_protokoll_faellt_auf_den_ris_vermerk_zurueck(self):
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2024-01-18",
                                        gremium="Ausschuss")])
        bs.run(s3=s3, records=[_rec(beratungen=self.BERATUNGEN)], index=idx,
               llm_aufruf=lambda *a, **k: {"ergebnis": "unklar", "mehrheit": "unklar",
                                           "beleg": ""},
               now="2026-09-23T10:00:00+00:00")
        eintrag = _gelesen(s3)["status"]["melle:1"]
        assert (eintrag["ergebnis"], eintrag["stufe"]) == ("angenommen", "beratungsfolge")
        assert eintrag["sitzungsdatum"] == "2024-01-18"
        assert eintrag["mehrheit"] == "unklar"

    def test_unklares_protokoll_ohne_vermerk_bleibt_unklar(self):
        s3 = _FakeS3()
        idx = _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2024-01-18")])
        bs.run(s3=s3, records=[_rec()], index=idx,
               llm_aufruf=lambda *a, **k: {"ergebnis": "unklar", "mehrheit": "unklar",
                                           "beleg": ""},
               now="2026-09-23T10:00:00+00:00")
        assert _gelesen(s3)["status"]["melle:1"]["ergebnis"] == "unklar"

    def test_nachziehen_heilt_den_bestand_ohne_modell(self):
        """Der Bestand trägt tausende gespeicherte `unklar`; sie neu zu bezahlen
        änderte am Auszug nichts. Der Vermerk ist eine Tabellen-Zuordnung."""
        art = _artefakt({"melle:1": {
            "ergebnis": "unklar", "mehrheit": "unklar", "stufe": "protokoll",
            "gremium": "Ausschuss", "sitzungsdatum": "2024-01-18", "beleg": "",
            "pdf_url": "https://example/s2.pdf", "model": "gpt-5.4-nano",
            "fingerprint": "abc"}})
        assert bs.nachziehen([_rec(beratungen=self.BERATUNGEN)], art) == 1
        e = art["status"]["melle:1"]
        assert (e["ergebnis"], e["stufe"], e["sitzungsdatum"]) == (
            "angenommen", "beratungsfolge", "2024-01-18")
        assert e["fingerprint"] == "abc"
        assert "beleg" not in e and "model" not in e
        assert bs.nachziehen([_rec(beratungen=self.BERATUNGEN)], art) == 0

    def test_ein_aelterer_vermerk_ersetzt_kein_unklares_juengeres_protokoll(self):
        """Ausschuss lehnt am 01.02. ab, der Rat tagt am 01.03., dessen
        Protokoll bleibt unklar. „abgelehnt" über der Vorlage wäre eine falsche
        Tatsachenbehauptung über den Rat — dann lieber „beraten, Ergebnis offen"."""
        rec = _rec(beratungen=[
            {"gremium": "Ausschuss", "sitzungsdatum": "2024-02-01", "beschluss": "abgelehnt"},
            {"gremium": "Rat", "sitzungsdatum": "2024-03-01"}])
        s3 = _FakeS3()
        bs.run(s3=s3, records=[rec],
               index=_index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2024-03-01")]),
               llm_aufruf=lambda *a, **k: {"ergebnis": "unklar", "mehrheit": "unklar",
                                           "beleg": ""},
               now="2026-09-23T10:00:00+00:00")
        assert _gelesen(s3)["status"]["melle:1"]["ergebnis"] == "unklar"
        art = _artefakt({"melle:1": {"ergebnis": "unklar", "mehrheit": "unklar",
                                     "stufe": "protokoll", "gremium": "Rat",
                                     "sitzungsdatum": "2024-03-01", "fingerprint": "x"}})
        assert bs.nachziehen([rec], art) == 0

    def test_eine_spaetere_kenntnisnahme_ohne_status_schlaegt_kein_protokoll(self):
        """Musterstadt reicht Ratsbeschlüsse an Fachausschüsse zur Kenntnis durch,
        und nicht jede Station trägt ihre Beratungsart."""
        stand = bs.stand_fuer(
            _rec(beratungen=[
                {"gremium": "Rat", "sitzungsdatum": "2026-05-19",
                 "beschluss": "ungeändert beschlossen"},
                {"gremium": "Schulausschuss", "sitzungsdatum": "2026-06-25",
                 "status": None, "beschluss": "zur Kenntnis genommen"}]),
            _index(fundstellen=[_fund(AUSZUG_RAT, "s2", "2026-05-19")]))
        assert stand["stufe"] == "protokoll"
