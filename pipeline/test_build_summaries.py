"""Tests für die reinen Helfer + den run()-Ablauf von build_summaries.py.

Kein Netz/GCS/Gemini: die Auswahl-/Merge-Helfer laufen gegen kleine explorer-
Records, run() gegen einen Fake-Bucket + einen gestubbten Generator.
"""
import json

from google.api_core import exceptions as gexc

import build_summaries as bs
import openai_summary
import summary_prompt
import s3util


class _FakeBlob:
    def __init__(self, s3, key):
        self.name = key
        # Snapshot wie bei echtem GCS: Inhalt + Generation ZUM Abrufzeitpunkt
        # (für if_generation_match-Tests entscheidend, s. test_build_entities).
        self._data = s3.objects[key]
        self.generation = s3.generations.get(key, 0)

    def download_as_bytes(self):
        return self._data


class _FakeS3:
    """Minimaler Bucket-Ersatz: hält Objekte als key -> bytes im Speicher.
    Deckt get_blob (für s3util.get_json(_with_generation) + Sidecar-Lesen) und
    blob().upload_from_string (für s3util.put_bytes) ab — inkl. GCS-Generationen
    mit if_generation_match-Precondition (Lost-Update-Schutz, wie
    test_build_entities._FakeS3)."""
    def __init__(self, objects=None):
        self.objects = {k: (v if isinstance(v, bytes) else v.encode())
                        for k, v in (objects or {}).items()}
        self.generations = {k: 1 for k in self.objects}

    def _store(self, key, data, if_generation_match=None):
        current = self.generations.get(key, 0)
        if if_generation_match is not None and if_generation_match != current:
            raise gexc.PreconditionFailed(
                f"412: generation mismatch für {key} "
                f"(erwartet {if_generation_match}, ist {current})")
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


def _rec(id_, art="Antrag", betreff="Irgendein Antrag", slug="melle",
         url="https://storage.googleapis.com/example-ratsmonitor-data/melle/vorlagen/VL1/00_vorlage.pdf"):
    return {"id": id_, "slug": slug, "vorlagenart": art, "betreff": betreff,
            "pdf_view_url": url,
            "dokumente": [{"rolle": "vorlage", "label": "Vorlage", "url": url,
                           "reihenfolge": 0}]}


def test_pending_only_registered_arten_without_summary():
    records = [
        _rec("melle:1"),                       # Antrag, keine Summary -> pending
        _rec("melle:2", art="Personalvorlage"),  # kein registrierter Prompt -> nie
        _rec("melle:3"),                       # Antrag, hat Summary -> raus
        _rec("melle:4"),                       # Antrag, leere Summary -> pending
    ]
    existing = {
        "melle:3": {"text": "schon da"},
        "melle:4": {"text": "   "},            # leer zählt als fehlend
    }
    ids = [r["id"] for r in bs.pending(records, existing)]
    assert ids == ["melle:1", "melle:4"]


def test_text_key_for_mirrors_fulltext_sidecar_key():
    r = _rec("melle:1")  # url .../melle/vorlagen/VL1/00_vorlage.pdf
    assert bs.text_key_for(r) == "melle/text/VL1__00_vorlage.txt"


def _url(slug, stem):
    return (f"https://storage.googleapis.com/example-ratsmonitor-data/{slug}/"
            f"vorlagen/{stem}/00_vorlage.pdf")


def test_run_generates_merges_and_writes_only_for_registered_arten_with_text():
    records = [
        _rec("melle:1", url=_url("melle", "A1")),                    # Antrag + Text -> generiert
        _rec("melle:2", art="Personalvorlage", url=_url("melle", "B1")),  # kein registrierter Prompt
        _rec("melle:3", url=_url("melle", "A3")),                    # Antrag ohne Text-Sidecar -> skip
    ]
    s3 = _FakeS3({
        "melle/text/A1__00_vorlage.txt": "Voller Antragstext eins.".encode(),
        # A3 hat KEIN Sidecar
    })

    calls = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        calls.append(text)
        return "**Fraktion X** fordert etwas. Das steht im Antrag."

    stats = bs.run(s3=s3, records=records, generate=fake_generate,
                   now="2026-07-06T10:00:00+00:00")

    assert calls == ["Voller Antragstext eins."]          # nur der Antrag mit Text
    assert stats["generated"] == 1
    assert stats["skipped_no_text"] == 1
    assert stats["errors"] == 0
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["melle:1"]["text"].startswith("**Fraktion X**")
    assert written["melle:1"]["model"]
    assert written["melle:1"]["generated_at"] == "2026-07-06T10:00:00+00:00"
    assert "melle:2" not in written and "melle:3" not in written


def test_run_counts_generation_errors_and_keeps_going():
    records = [_rec("melle:1", url=_url("melle", "A1")),
               _rec("melle:2", url=_url("melle", "A2"))]
    s3 = _FakeS3({
        "melle/text/A1__00_vorlage.txt": b"text eins",
        "melle/text/A2__00_vorlage.txt": b"text zwei",
    })

    def flaky(text, prompt=None, kontext=None, **_):
        if text == "text eins":
            raise openai_summary.OpenAIError("boom")
        return "ok zwei"

    stats = bs.run(s3=s3, records=records, generate=flaky,
                   now="2026-07-06T10:00:00+00:00")
    assert stats["errors"] == 1
    assert stats["generated"] == 1
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert "melle:1" not in written          # Fehler -> nichts gespeichert
    assert written["melle:2"]["text"] == "ok zwei"


def test_run_uses_registered_prompt_for_new_vorlagenart(monkeypatch):
    # Sobald fuer eine weitere Vorlagenart ein Prompt registriert wird, muss diese
    # automatisch mitlaufen und mit IHREM Prompt zusammengefasst werden.
    monkeypatch.setitem(summary_prompt.PROMPTS, "Informationsvorlage", "ROLLE-OV")
    records = [
        _rec("melle:1", art="Informationsvorlage", url=_url("melle", "B1")),
        _rec("melle:2", art="Personalvorlage", url=_url("melle", "Q1")),  # nicht registriert
    ]
    s3 = _FakeS3({
        "melle/text/B1__00_vorlage.txt": b"beschlusstext",
        "melle/text/Q1__00_vorlage.txt": b"anfragetext",
    })
    seen = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        seen.append((text, prompt))
        return "ok"

    stats = bs.run(s3=s3, records=records, generate=fake_generate,
                   now="2026-07-06T10:00:00+00:00")

    assert seen == [("beschlusstext", "ROLLE-OV")]   # nur die registrierte Art
    assert stats["generated"] == 1
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["melle:1"]["text"] == "ok"
    assert "melle:2" not in written


def test_run_summarizes_beschlussvorlagen_with_their_own_prompt():
    # Seit v6 laufen Beschlussvorlagen mit — und zwar mit dem Verwaltungs-Prompt,
    # NICHT mit dem Antrag-Prompt (dessen Satz-1-Regel einen Antragsteller
    # voraussetzt, den eine Verwaltungsvorlage gar nicht hat).
    records = [
        _rec("melle:1", art="Beschlussvorlage", betreff="Neubau Feuerwache",
             url=_url("melle", "B1")),
        _rec("melle:2", url=_url("melle", "A1")),   # Antrag zum Vergleich
    ]
    s3 = _FakeS3({
        "melle/text/B1__00_vorlage.txt": b"beschlusstext",
        "melle/text/A1__00_vorlage.txt": b"antragstext",
    })
    seen = {}

    def fake_generate(text, prompt=None, kontext=None, **_):
        seen[text] = prompt
        return "ok"

    stats = bs.run(s3=s3, records=records, generate=fake_generate,
                   now="2026-08-06T10:00:00+00:00")

    assert seen["beschlusstext"] == summary_prompt.mit_gebiet(
        summary_prompt.BESCHLUSSVORLAGE_PROMPT, "melle")
    assert seen["antragstext"] == summary_prompt.mit_gebiet(
        summary_prompt.SUMMARY_PROMPT, "melle")
    assert stats["generated"] == 2
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["melle:1"]["prompt_version"] == summary_prompt.PROMPT_VERSION


def test_prompt_artifact_carries_beschlussvorlage_prompt_for_frontend():
    # Die Frontend-Regenerierung liest Prompt+Modell NUR aus diesem Artefakt —
    # fehlt die neue Art dort, regeneriert das Frontend Beschlussvorlagen still
    # ohne Prompt (Fallback Antrag-Prompt) statt mit dem richtigen.
    art = bs.build_prompt_artifact()
    assert art["prompt_templates"]["Beschlussvorlage"] is summary_prompt.BESCHLUSSVORLAGE_PROMPT
    assert art["prompt_version"] == summary_prompt.PROMPT_VERSION


def test_run_merges_parallel_write_instead_of_clobbering():
    # Lost-Update-Schutz: schreibt ein FREMDER Schreiber (z. B. die Frontend-
    # Regenerierung) zwischen unserem GET und PUT, muss der PUT an der GCS-
    # Generation scheitern und der Lauf erneut lesen+mergen — der fremde
    # Eintrag darf nicht verloren gehen.
    records = [_rec("melle:1", url=_url("melle", "A1"))]
    s3 = _FakeS3({
        "data/summaries.json": json.dumps({}).encode(),
        "melle/text/A1__00_vorlage.txt": b"text eins",
    })
    orig_store = s3._store
    injected = {"done": False}

    def store_with_parallel_writer(key, data, if_generation_match=None):
        if key == bs.SUMMARIES_KEY and not injected["done"]:
            injected["done"] = True
            cur = json.loads(s3.objects[key].decode())
            cur["fremd:1"] = {"text": "fremd"}
            orig_store(key, json.dumps(cur).encode())  # fremder Schreiber
        orig_store(key, data, if_generation_match=if_generation_match)

    s3._store = store_with_parallel_writer
    stats = bs.run(s3=s3, records=records,
                   generate=lambda t, prompt=None, kontext=None, **_: "neu",
                   now="2026-07-10T10:00:00+00:00")
    assert stats["generated"] == 1
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["fremd:1"]["text"] == "fremd"   # nicht verloren
    assert written["melle:1"]["text"] == "neu"


def test_build_prompt_artifact_mirrors_python_sources():
    art = bs.build_prompt_artifact()
    assert art["prompt_version"] == summary_prompt.PROMPT_VERSION
    assert art["input_prefix"] == summary_prompt.INPUT_PREFIX
    assert art["input_suffix"] == summary_prompt.INPUT_SUFFIX
    assert art["model"] == openai_summary._model()
    assert art["reasoning_effort"] == openai_summary._reasoning_effort()
    assert art["max_completion_tokens"] == openai_summary.MAX_COMPLETION_TOKENS


def test_prompt_artifact_prompts_sind_abwaertskompatibel_gefuellt():
    # `prompts` traegt seit v8 KEINEN Platzhalter mehr, sondern den mit
    # GEBIET_DEFAULT gefuellten Text: ein Frontend, das {GEBIET} nicht kennt,
    # baut damit exakt den Input, den es bis v7 gebaut hat.
    art = bs.build_prompt_artifact()
    for arten in (art["prompts"], art["prompts_protokoll"]):
        for text in arten.values():
            assert summary_prompt.GEBIET_PLATZHALTER not in text
            assert summary_prompt.GEBIET_DEFAULT in text


def test_prompt_artifact_traegt_vorlagen_und_gebietskarte():
    # Additiv daneben: die Vorlagen MIT Platzhalter plus die Karte, damit die
    # Frontend-Regenerierung dieselbe Region einsetzt wie die Pipeline.
    art = bs.build_prompt_artifact()
    assert art["prompt_templates"] == dict(summary_prompt.PROMPTS)
    assert art["prompts_protokoll_templates"] == dict(summary_prompt.PROMPTS_PROTOKOLL)
    assert art["gebiete"] == dict(summary_prompt.GEBIETE)
    assert art["gebiet_unbekannt"] == summary_prompt.GEBIET_UNBEKANNT
    assert art["gebiet_platzhalter"] == summary_prompt.GEBIET_PLATZHALTER


def test_prompt_artifact_baut_zusammen_mit_prefix_exakt_build_input():
    # Der eigentliche Kopplungstest: aus Vorlage + Gebietskarte + Prefix/Suffix
    # muss das Frontend byte-genau denselben Input bauen wie die Pipeline.
    art = bs.build_prompt_artifact()
    vorlage = art["prompt_templates"]["Antrag"]
    gefuellt = vorlage.replace(art["gebiet_platzhalter"], art["gebiete"]["amtsylt"])
    assert (gefuellt + art["input_prefix"] + "VT" + art["input_suffix"]) == \
        summary_prompt.build_input("VT", prompt=summary_prompt.SUMMARY_PROMPT,
                                   slug="amtsylt")


def test_run_publishes_prompt_artifact_but_not_on_dry_run():
    records = []
    s3 = _FakeS3()
    bs.run(s3=s3, records=records, generate=lambda t, prompt=None, **_: "x",
           now="2026-07-10T10:00:00+00:00", dry_run=True)
    assert bs.PROMPT_ARTIFACT_KEY not in s3.objects

    bs.run(s3=s3, records=records, generate=lambda t, prompt=None, **_: "x",
           now="2026-07-10T10:00:00+00:00")
    # Inhalt prüft test_build_prompt_artifact_mirrors_python_sources — hier
    # zählt nur: run() publiziert, dry_run nicht.
    assert bs.PROMPT_ARTIFACT_KEY in s3.objects


def test_run_respects_existing_summaries_and_limit():
    records = [_rec("melle:1", url=_url("melle", "A1")),
               _rec("melle:2", url=_url("melle", "A2"))]
    s3 = _FakeS3({
        "data/summaries.json": json.dumps(
            {"melle:1": {"text": "schon da"}}).encode(),
        "melle/text/A2__00_vorlage.txt": b"text zwei",
    })
    stats = bs.run(s3=s3, records=records, generate=lambda t, prompt=None, kontext=None, **_: "neu",
                   now="2026-07-06T10:00:00+00:00", limit=5)
    assert stats["generated"] == 1            # nur melle:2 war offen
    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["melle:1"]["text"] == "schon da"   # bestehende bleibt
    assert written["melle:2"]["text"] == "neu"


# --- Beschlussvorlagen mit protokolliertem Ergebnis -------------------------
# Die Zusammenfassung einer Beschlussvorlage wird ERSETZT, sobald ihr
# Beratungsergebnis protokolliert ist. Auslöser ist der Fundstellen-Index
# (protokollauszug), nicht das Feld beratungen[].beschluss — das friert beim
# Erst-Scrape ein und trägt das Ergebnis nie nach.

import protokollauszug as pa

PROTO_PDF = ("https://storage.googleapis.com/example-ratsmonitor-data/"
             "melle/sitzungen/9404/protokoll_73928.pdf")
PROTO_SIDECAR = "melle/text/sitzung__9404__protokoll_73928.txt"
PROTO_TEXT = (
    "Tagesordnung 4. Neubau Feuerwache Vorlage: 01/2026/0137 "
    "P r o t o k o l l: "
    "TOP 4 Neubau Feuerwache Vorlage: 01/2026/0137 "
    "Der Fachbereichsleiter erläutert die Planung. "
    "Beschluss: Der Neubau der Feuerwache wird beschlossen. "
    "Abstimmungsergebnis: Einstimmig angenommen "
    "TOP 5 Verschiedenes"
)
PROTO_SITZUNG = {
    "id": "melle:9404", "slug": "melle", "gremium": "Rat der Stadt Melle",
    "sitzungsdatum": "2026-06-18",
    "dokumente": [{"doktyp": "protokoll", "label": "Niederschrift", "url": PROTO_PDF}],
}


def _bv(id_="melle:1", nummer="01/2026/0137", beratungen=None):
    r = _rec(id_, art="Beschlussvorlage", betreff="Neubau Feuerwache",
             url=_url("melle", "B1"))
    r["vorlagennummer"] = nummer
    r["beratungen"] = beratungen or []
    return r


def _s3_mit_protokoll(extra=None):
    objects = {"melle/text/B1__00_vorlage.txt": b"Der Neubau soll beschlossen werden.",
               PROTO_SIDECAR: PROTO_TEXT}
    objects.update(extra or {})
    return _FakeS3(objects)


def test_protokolliertes_ergebnis_ersetzt_die_bestehende_zusammenfassung():
    s3 = _s3_mit_protokoll({"data/summaries.json": json.dumps(
        {"melle:1": {"text": "Der Rat soll den Neubau beschliessen.",
                     "model": "m", "generated_at": "alt",
                     "prompt_version": "v6"}}).encode()})
    seen = {}

    def fake_generate(text, prompt=None, kontext=None, **_):
        seen["prompt"], seen["kontext"] = prompt, kontext
        return "Der Rat hat den **Neubau der Feuerwache** einstimmig beschlossen."

    stats = bs.run(s3=s3, records=[_bv()], sitzungen=[PROTO_SITZUNG],
                   generate=fake_generate, now="2026-08-21T10:00:00+00:00")

    assert stats["generated"] == 1
    assert seen["prompt"] == summary_prompt.mit_gebiet(
        summary_prompt.BESCHLUSS_PROTOKOLL_PROMPT, "melle")
    # Der Protokollauszug hängt hinter dem Volltext, ohne den Folge-TOP.
    assert "Abstimmungsergebnis: Einstimmig angenommen" in seen["kontext"]
    assert "TOP 5 Verschiedenes" not in seen["kontext"]
    eintrag = json.loads(s3.objects["data/summaries.json"].decode())["melle:1"]
    assert eintrag["text"].startswith("Der Rat hat")
    assert eintrag["stand"]["stufe"] == "protokoll"
    assert eintrag["stand"]["fingerprint"]


def test_zweiter_lauf_erzeugt_bei_unveraendertem_stand_nichts_neu():
    s3 = _s3_mit_protokoll()
    ruft = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        ruft.append(prompt)
        return "ok"

    bs.run(s3=s3, records=[_bv()], sitzungen=[PROTO_SITZUNG],
           generate=fake_generate, now="2026-08-21T10:00:00+00:00")
    stats = bs.run(s3=s3, records=[_bv()], sitzungen=[PROTO_SITZUNG],
                   generate=fake_generate, now="2026-08-21T11:00:00+00:00")
    assert len(ruft) == 1
    assert stats["generated"] == 0


def test_bestand_ohne_ergebnis_bleibt_unangetastet():
    # Alt-Einträge ohne 'stand' dürfen keine Massen-Neuerzeugung auslösen.
    s3 = _FakeS3({
        "melle/text/B1__00_vorlage.txt": b"text",
        "melle/text/A1__00_vorlage.txt": b"antragstext",
        "data/summaries.json": json.dumps(
            {"melle:1": {"text": "alt"}, "melle:2": {"text": "alt"}}).encode(),
    })
    stats = bs.run(s3=s3, records=[_bv(), _rec("melle:2", url=_url("melle", "A1"))],
                   sitzungen=[], generate=lambda t, prompt=None, kontext=None, **_: "neu",
                   now="2026-08-21T10:00:00+00:00")
    assert stats["generated"] == 0


def test_ergebnis_ohne_protokolltext_nutzt_die_beratungsfolge():
    # Landkreis-Fall: das Ergebnis-Label steht in der Beratungsfolge, das
    # Sitzungsprotokoll fehlt im Bestand.
    rec = _bv(beratungen=[{"gremium": "Ausschuss für Planen und Bauen",
                           "sitzungsdatum": "2026-05-27", "status": None,
                           "beschluss": "ungeändert beschlossen",
                           "oeffentlich": None}])
    s3 = _FakeS3({"melle/text/B1__00_vorlage.txt": b"text"})
    seen = {}

    def fake_generate(text, prompt=None, kontext=None, **_):
        seen["prompt"], seen["kontext"] = prompt, kontext
        return "ok"

    bs.run(s3=s3, records=[rec], sitzungen=[], generate=fake_generate,
           now="2026-08-21T10:00:00+00:00")

    assert seen["prompt"] == summary_prompt.mit_gebiet(
        summary_prompt.BESCHLUSS_PROTOKOLL_PROMPT, "melle")
    assert "ungeändert beschlossen" in seen["kontext"]
    assert "kein Abstimmungsergebnis" in seen["kontext"]
    eintrag = json.loads(s3.objects["data/summaries.json"].decode())["melle:1"]
    assert eintrag["stand"]["stufe"] == "beratungsfolge"


def test_spaet_eintreffendes_protokoll_loest_eine_neuerzeugung_aus():
    rec = _bv(beratungen=[{"gremium": "Rat der Stadt Melle",
                           "sitzungsdatum": "2026-06-18", "status": None,
                           "beschluss": "ungeändert beschlossen",
                           "oeffentlich": None}])
    s3 = _FakeS3({"melle/text/B1__00_vorlage.txt": b"text"})
    stufen = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        return "ok"

    bs.run(s3=s3, records=[rec], sitzungen=[], generate=fake_generate,
           now="2026-08-21T10:00:00+00:00")
    stufen.append(json.loads(s3.objects["data/summaries.json"].decode())
                  ["melle:1"]["stand"]["stufe"])

    s3.objects[PROTO_SIDECAR] = PROTO_TEXT.encode()   # Protokoll trifft ein
    stats = bs.run(s3=s3, records=[rec], sitzungen=[PROTO_SITZUNG],
                   generate=fake_generate, now="2026-08-21T11:00:00+00:00")
    stufen.append(json.loads(s3.objects["data/summaries.json"].decode())
                  ["melle:1"]["stand"]["stufe"])

    assert stufen == ["beratungsfolge", "protokoll"]
    assert stats["generated"] == 1


def test_fehlende_zusammenfassungen_kommen_vor_den_neuerzeugungen():
    # Der Lauf-Deckel darf frische Vorlagen nie hinter dem Nachzieh-Bestand
    # verhungern lassen.
    neu = _rec("melle:9", url=_url("melle", "A9"))
    alt = _bv()
    s3 = _s3_mit_protokoll({
        "melle/text/A9__00_vorlage.txt": b"antragstext",
        "data/summaries.json": json.dumps({"melle:1": {"text": "alt"}}).encode(),
    })
    ids = []
    stats = bs.run(s3=s3, records=[alt, neu], sitzungen=[PROTO_SITZUNG], limit=1,
                   generate=lambda t, prompt=None, kontext=None, **_: ids.append(t) or "ok",
                   now="2026-08-21T10:00:00+00:00")
    assert stats["generated"] == 1
    assert ids == ["antragstext"]


def test_prompt_artefakt_traegt_den_protokoll_prompt_und_die_rahmen():
    art = bs.build_prompt_artifact()
    assert (art["prompts_protokoll_templates"]["Beschlussvorlage"]
            is summary_prompt.BESCHLUSS_PROTOKOLL_PROMPT)
    assert art["prompt_templates"]["Beschlussvorlage"] is summary_prompt.BESCHLUSSVORLAGE_PROMPT


def test_kontext_artefakt_versorgt_die_frontend_regenerierung():
    # Ohne dieses Artefakt regeneriert "Erneut erstellen" eine beschlossene
    # Vorlage still mit dem Vorlagen-Prompt und verliert den Protokollauszug.
    s3 = _s3_mit_protokoll()
    bs.run(s3=s3, records=[_bv()], sitzungen=[PROTO_SITZUNG],
           generate=lambda t, prompt=None, kontext=None, **_: "ok",
           now="2026-08-21T10:00:00+00:00")

    kontexte = json.loads(s3.objects[bs.KONTEXT_ARTIFACT_KEY].decode())
    assert kontexte["melle:1"]["stufe"] == "protokoll"
    assert "Abstimmungsergebnis: Einstimmig angenommen" in kontexte["melle:1"]["kontext"]


def test_kontext_artefakt_wird_ohne_aenderung_nicht_neu_geschrieben():
    s3 = _s3_mit_protokoll()
    lauf = dict(records=[_bv()], sitzungen=[PROTO_SITZUNG],
                generate=lambda t, prompt=None, kontext=None, **_: "ok")
    bs.run(s3=s3, now="2026-08-21T10:00:00+00:00", **lauf)
    vorher = s3.generations[bs.KONTEXT_ARTIFACT_KEY]
    bs.run(s3=s3, now="2026-08-21T11:00:00+00:00", **lauf)
    assert s3.generations[bs.KONTEXT_ARTIFACT_KEY] == vorher


def test_slug_lauf_streicht_das_kontext_artefakt_nicht_zusammen():
    # --slug filtert die Arbeitsliste. Das Artefakt deckt aber den GANZEN
    # Bestand ab — aus der gefilterten Liste gebaut löschte ein
    # Ein-Kommunen-Lauf die Kontexte aller übrigen Kommunen.
    fremd = _bv(id_="bramsche:7", nummer="B/2026/1")
    fremd["slug"] = "bramsche"
    fremd_sitzung = {
        "id": "bramsche:1", "slug": "bramsche", "gremium": "Rat der Stadt Bramsche",
        "sitzungsdatum": "2026-06-10",
        "dokumente": [{"doktyp": "protokoll", "label": "Niederschrift",
                       "url": PROTO_PDF.replace("melle", "bramsche")}],
    }
    s3 = _s3_mit_protokoll({
        PROTO_SIDECAR.replace("melle", "bramsche"):
            PROTO_TEXT.replace("01/2026/0137", "B/2026/1"),
    })
    bs.run(s3=s3, records=[_bv(), fremd], sitzungen=[PROTO_SITZUNG, fremd_sitzung],
           slug="melle", generate=lambda t, prompt=None, kontext=None, **_: "ok",
           now="2026-08-21T10:00:00+00:00")

    kontexte = json.loads(s3.objects[bs.KONTEXT_ARTIFACT_KEY].decode())
    assert set(kontexte) == {"melle:1", "bramsche:7"}


def test_write_entry_uebersteht_eine_zwischendurch_geloeschte_generation():
    # Echtes Rennen aus dem Backfill (2026-08-21, 06:00 UTC): der stündliche
    # Job ersetzte summaries.json zwischen unserem Metadaten-Lesen und dem
    # Download der Generation -> GCS antwortet 404 statt 412. Das darf den Lauf
    # nicht abbrechen; die nächste Runde liest den frischen Stand.
    s3 = _FakeS3({"data/summaries.json": json.dumps({"alt:1": {"text": "a"}}).encode()})
    orig = s3.get_blob
    platzt = {"schon": False}

    def get_blob(key):
        if key == bs.SUMMARIES_KEY and not platzt["schon"]:
            platzt["schon"] = True
            raise gexc.NotFound("404 generation weg")
        return orig(key)

    s3.get_blob = get_blob
    bs._write_entry(s3, "melle:1", {"text": "neu"}, log=lambda *a: None)

    written = json.loads(s3.objects["data/summaries.json"].decode())
    assert written["melle:1"]["text"] == "neu"
    assert written["alt:1"]["text"] == "a"      # fremder Eintrag bleibt


# ---------------------------------------------------------------------------
# Nachtraeglicher Backfill: mehrere Kommunen, begrenztes Zeitfenster
# ---------------------------------------------------------------------------
def test_slug_filter_nimmt_mehrere_kommunen():
    """Ein Backfill laeuft ueber eine ganze Region, nicht ueber eine Kommune.
    13 Einzellaeufe waeren 13 Mal Fundstellen-Index und 13 Mal Artefakt-Write."""
    recs = [{"id": "a:1", "slug": "a", "vorlagenart": "Antrag", "freigabedatum": "2026-08-01"},
            {"id": "b:1", "slug": "b", "vorlagenart": "Antrag", "freigabedatum": "2026-08-01"},
            {"id": "c:1", "slug": "c", "vorlagenart": "Antrag", "freigabedatum": "2026-08-01"}]
    assert [r["id"] for r in bs.waehle_records(recs, slug="a,c")] == ["a:1", "c:1"]


def test_seit_begrenzt_das_fenster_auf_das_freigabedatum():
    """`--seit` deckelt die Kosten eines Nachzugs: nur was seither freigegeben
    wurde, wird zusammengefasst."""
    recs = [{"id": "a:1", "slug": "a", "freigabedatum": "2026-08-01"},
            {"id": "a:2", "slug": "a", "freigabedatum": "2026-05-01"}]
    assert [r["id"] for r in bs.waehle_records(recs, seit="2026-06-01")] == ["a:1"]


def test_ohne_freigabedatum_bleibt_die_vorlage_im_fenster():
    """Ein fehlendes Datum ist keine Aussage ueber das Alter. Wer sie
    herausfiltert, verliert genau die Vorlagen, deren Quelle kein
    Freigabedatum fuehrt (ALLRIS classic, regisafe)."""
    recs = [{"id": "a:1", "slug": "a", "freigabedatum": None}]
    assert [r["id"] for r in bs.waehle_records(recs, seit="2026-06-01")] == ["a:1"]


# --- Regionalisierung: {GEBIET} im Lauf ------------------------------------

def test_run_fuellt_das_gebiet_aus_dem_slug():
    """Der Prompt, der ans Modell geht, nennt die Region der Kommune.

    Bis v7 stand dort fest "Stadt und Landkreis Osnabrück" — für die
    Sylter Kommunen schlicht falsch.
    """
    rec = _rec("amtsylt:1", slug="amtsylt", url=_url("amtsylt", "A1"))
    s3 = _FakeS3({"amtsylt/text/A1__00_vorlage.txt": b"Voller Antragstext."})
    gesehen = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        gesehen.append(prompt)
        return "ok"

    bs.run(s3=s3, records=[rec], sitzungen=[], generate=fake_generate,
           now="2026-09-16T10:00:00+00:00")
    assert len(gesehen) == 1
    assert "Ausschüssen in Nordfriesland" in gesehen[0]
    assert summary_prompt.GEBIET_PLATZHALTER not in gesehen[0]


def test_run_fuellt_das_gebiet_auch_beim_protokoll_prompt():
    # Der zweite Prompt-Weg (stand_fuer -> PROMPTS_PROTOKOLL) darf die
    # Regionalisierung nicht umgehen.
    s3 = _s3_mit_protokoll()
    gesehen = []

    def fake_generate(text, prompt=None, kontext=None, **_):
        gesehen.append(prompt)
        return "ok"

    bs.run(s3=s3, records=[_bv()], sitzungen=[PROTO_SITZUNG],
           generate=fake_generate, now="2026-09-16T10:00:00+00:00")
    assert gesehen and summary_prompt.GEBIET_PLATZHALTER not in gesehen[0]
    assert "Stadt und Landkreis Osnabrück" in gesehen[0]


# --- Markup-Sidecar vor Klartext -------------------------------------------

def _markup_s3(rec, *, markup=None, klartext="Klartext der Vorlage."):
    import build_markup
    objekte = {bs.text_key_for(rec): klartext}
    if markup is not None:
        objekte[build_markup.markup_key_for(rec)] = markup
    return _FakeS3(objekte)


def test_volltext_bevorzugt_das_markup_sidecar():
    """Die Zusammenfassung muss den gestrichenen Alt-Text vom neuen unterscheiden.

    Das kann sie nur, wenn der Modell-Input die Auszeichnung trägt — im
    Klartext-Sidecar ist sie prinzipbedingt weg.
    """
    rec = _rec("melle:1")
    s3 = _markup_s3(rec, markup="[gestrichen]alt[/gestrichen] [fett]neu[/fett]")
    assert bs._volltext_fuer(s3, rec) == "[gestrichen]alt[/gestrichen] [fett]neu[/fett]"


def test_volltext_faellt_ohne_markup_auf_den_klartext_zurueck():
    # Bild-Scans und der Bestand vor dem Markup-Backfill haben keins. Lieber
    # der Klartext von gestern als gar keine Zusammenfassung.
    rec = _rec("melle:1")
    assert bs._volltext_fuer(_markup_s3(rec), rec) == "Klartext der Vorlage."


def test_volltext_faellt_auch_bei_leerem_markup_zurueck():
    rec = _rec("melle:1")
    assert bs._volltext_fuer(_markup_s3(rec, markup="   "), rec) == "Klartext der Vorlage."


def test_geechote_markup_tags_landen_nie_in_der_zusammenfassung():
    """Ein Modell gibt Eingabe-Markup gern zurück.

    `[fett]` in data/summaries.json stünde wörtlich auf der Vorlagenseite: der
    Renderer kennt nur `**fett**` und zeigt eckige Klammern unverändert an.
    """
    rec = _rec("melle:1")
    s3 = _markup_s3(rec, markup="[fett]Tempo 30[/fett]")
    stats = bs.run(s3=s3, records=[rec], sitzungen=[],
                   generate=lambda *a, **k: "Der Rat will [fett]Tempo 30[/fett] einführen.",
                   log=lambda *a: None)
    assert stats["generated"] == 1
    gespeichert = json.loads(s3.objects[bs.SUMMARIES_KEY])["melle:1"]["text"]
    assert gespeichert == "Der Rat will Tempo 30 einführen."


# --- Gezielte Neuerzeugung (erneuern) --------------------------------------

def _erneuern_s3(recs_und_markup, store):
    import build_markup
    objekte = {bs.SUMMARIES_KEY: json.dumps(store)}
    for rec, markup in recs_und_markup:
        objekte[bs.text_key_for(rec)] = "Klartext ohne Auszeichnung."
        if markup is not None:
            objekte[build_markup.markup_key_for(rec)] = markup
    return _FakeS3(objekte)


def _u(i):
    return ("https://storage.googleapis.com/example-ratsmonitor-data/"
            f"melle/vorlagen/VL{i}/00_vorlage.pdf")


def test_erneuern_nimmt_nur_die_gewaehlte_art_mit_auszeichnung():
    """Neu erzeugen kostet Geld — nur wo sich der Input wirklich geändert hat.

    Ein Dokument ohne Markup-Sidecar (oder mit einem ohne eine einzige Marke)
    bekäme exakt denselben Input wie beim ersten Mal. Es erneut durchs Modell
    zu schicken wäre bezahlte Beschäftigung ohne Ergebnis.
    """
    mit = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    ohne_marken = _rec("melle:2", art="Änderungsantrag", url=_u(2))
    ohne_sidecar = _rec("melle:3", art="Änderungsantrag", url=_u(3))
    falsche_art = _rec("melle:4", art="Antrag", url=_u(4))
    ohne_summary = _rec("melle:5", art="Änderungsantrag", url=_u(5))
    recs = [mit, ohne_marken, ohne_sidecar, falsche_art, ohne_summary]
    store = {r["id"]: {"text": "alt"} for r in recs if r is not ohne_summary}
    s3 = _erneuern_s3([(mit, "[gestrichen]alt[/gestrichen]"),
                       (ohne_marken, "Text ganz ohne Marken"),
                       (ohne_sidecar, None),
                       (falsche_art, "[fett]x[/fett]"),
                       (ohne_summary, "[fett]y[/fett]")], store)

    ids = [r["id"] for r in bs.erneuern_kandidaten(s3, recs, store,
                                                   art="Änderungsantrag")]
    assert ids == ["melle:1"]


def test_erneuern_schreibt_den_neuen_text_und_zaehlt():
    rec = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    s3 = _erneuern_s3([(rec, "[gestrichen]alt[/gestrichen] [fett]neu[/fett]")],
                      {"melle:1": {"text": "alte Fassung"}})
    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=lambda *a, **k: "Neue Fassung.",
                        log=lambda *a: None)
    assert stats["erneuert"] == 1
    assert json.loads(s3.objects[bs.SUMMARIES_KEY])["melle:1"]["text"] == "Neue Fassung."


def test_erneuern_dry_run_zaehlt_ohne_zu_schreiben_und_ohne_modellaufruf():
    rec = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    s3 = _erneuern_s3([(rec, "[fett]x[/fett]")], {"melle:1": {"text": "alt"}})

    def _nie(*a, **k):
        raise AssertionError("dry-run darf das Modell nicht rufen")

    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=_nie, dry_run=True, log=lambda *a: None)
    assert stats["kandidaten"] == 1 and stats["erneuert"] == 0
    assert json.loads(s3.objects[bs.SUMMARIES_KEY])["melle:1"]["text"] == "alt"


def test_erneuern_zaehlt_zusammenfassungen_ohne_pflicht_fettung():
    """Ein Regelverstoß muss im Ergebnis stehen, nicht nur im Text.

    Regel 5 verlangt zwingend genau eine **Fettung**, und das Frontend rendert
    sie. Kommt eine Zusammenfassung ohne zurück, ist das ein stiller Ausfall:
    der Lauf meldet Erfolg, die Karte verliert ihren Anker. Genau das ist beim
    ersten Lauf passiert (19 von 72), ohne dass irgendeine Zahl es verraten
    hätte.
    """
    rec = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    s3 = _erneuern_s3([(rec, "[fett]x[/fett]")], {"melle:1": {"text": "alt"}})
    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=lambda *a, **k: "Ganz ohne Hervorhebung.",
                        log=lambda *a: None)
    assert stats["ohne_fettung"] == 1

    s3 = _erneuern_s3([(rec, "[fett]x[/fett]")], {"melle:1": {"text": "alt"}})
    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=lambda *a, **k: "Mit **einer Hervorhebung**.",
                        log=lambda *a: None)
    assert stats["ohne_fettung"] == 0


def test_erneuern_versucht_eine_fehlende_pflicht_fettung_genau_einmal_neu():
    """Die Fettung ist Pflicht, ihr Ausbleiben aber Streuung, kein Defekt.

    Gemessen: nachdem die Verbotsformulierung aus der Markup-Legende raus war,
    kamen noch rund 7 % der Zusammenfassungen ohne Fettung zurück — dieselbe
    Vorlage lieferte im nächsten Anlauf eine. Genau EIN Wiederholungsversuch,
    nicht mehr: bei echtem Prompt-Problem wäre jeder weitere Aufruf bezahlte
    Wiederholung desselben Fehlers, und der Zähler `ohne_fettung` deckt das auf.
    """
    rec = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    rufe = []

    def wackelig(*a, **k):
        rufe.append(1)
        return "Jetzt mit **Hervorhebung**." if len(rufe) > 1 else "Ohne alles."

    s3 = _erneuern_s3([(rec, "[fett]x[/fett]")], {"melle:1": {"text": "alt"}})
    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=wackelig, log=lambda *a: None)
    assert len(rufe) == 2
    assert stats["ohne_fettung"] == 0
    assert stats["nachgefasst"] == 1
    gespeichert = json.loads(s3.objects[bs.SUMMARIES_KEY])["melle:1"]["text"]
    assert gespeichert == "Jetzt mit **Hervorhebung**."


def test_erneuern_gibt_nach_dem_zweiten_versuch_auf_und_speichert_trotzdem():
    # Ein Text ohne Fettung ist regelwidrig, aber brauchbar — ihn wegzuwerfen
    # wäre schlechter als ihn zu zeigen und zu zählen.
    rec = _rec("melle:1", art="Änderungsantrag", url=_u(1))
    rufe = []

    def nie(*a, **k):
        rufe.append(1)
        return "Bleibt ohne."

    s3 = _erneuern_s3([(rec, "[fett]x[/fett]")], {"melle:1": {"text": "alt"}})
    stats = bs.erneuern(s3, records=[rec], art="Änderungsantrag",
                        generate=nie, log=lambda *a: None)
    assert len(rufe) == 2
    assert stats["ohne_fettung"] == 1 and stats["erneuert"] == 1
    assert json.loads(s3.objects[bs.SUMMARIES_KEY])["melle:1"]["text"] == "Bleibt ohne."


def test_run_und_erneuern_geben_die_kopfzeile_aus_dem_index_mit():
    # Ohne Kommune im Input schrieb das Modell für Berichte einer Gemeinde
    # "Stadtverwaltung". Beide Erzeugungswege reichen den Kopf durch.
    rec = dict(_rec("melle:1", url=_url("melle", "A1")),
               kommune="Stadt Melle", freigabedatum="2026-09-10")
    s3 = _FakeS3({"melle/text/A1__00_vorlage.txt": "Voller Antragstext.".encode()})
    kopfe = []

    def fake_generate(text, prompt=None, kontext=None, kopf="", slug=None):
        kopfe.append(kopf)
        return "Die **Sache** steht fest."

    bs.run(s3=s3, records=[rec], generate=fake_generate,
           now="2026-09-23T10:00:00+00:00")
    assert kopfe == [summary_prompt.kopf_fuer(rec)]
    assert "Stadt Melle" in kopfe[0] and "10. September 2026" in kopfe[0]


def test_prompt_artifact_traegt_die_amtlichen_kommunennamen():
    # Der Zwilling frontend/lib/summary-input.vorlagenKopf braucht dieselbe Karte.
    assert bs.build_prompt_artifact()["kommunen_amtlich"] == summary_prompt.KOMMUNEN_AMTLICH
