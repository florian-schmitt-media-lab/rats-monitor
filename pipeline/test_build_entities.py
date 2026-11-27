"""Tests für die reinen Helfer + den run()-Ablauf von build_entities.py.

Kein Netz/GCS/LLM: die Enumeration läuft gegen Mini-explorer-/sitzungen-Records
mit gefakten Sidecar-Größen, run() gegen einen Fake-Bucket + einen gestubbten
Extraktor (Muster test_build_summaries).
"""
import json

import pytest
from google.api_core import exceptions as gexc

import build_entities as be


_BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


class _FakeBlob:
    def __init__(self, s3, key):
        self.name = key
        self._s3 = s3
        # Snapshot wie bei echtem GCS: get_blob liefert Inhalt + Generation
        # ZUM Abrufzeitpunkt (für if_generation_match-Tests entscheidend —
        # ein Write DANACH macht die Generation stale, ändert aber nicht
        # rückwirkend das Gelesene).
        self._data = s3.objects[key]
        self.generation = s3.generations.get(key, 0)

    @property
    def size(self):
        return len(self._data)

    def download_as_bytes(self):
        return self._data

    def delete(self):
        del self._s3.objects[self.name]


class _FakeS3:
    """Minimaler Bucket-Ersatz (Muster test_build_summaries), zusätzlich mit
    list_blobs (Sidecar-Größen + Orphan-Scan), blob().delete() und
    GCS-Generationen inkl. if_generation_match-Precondition (Lost-Update-
    Schutz des LLM-Caches)."""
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

    def list_blobs(self, prefix=""):
        return [_FakeBlob(self, k) for k in sorted(self.objects)
                if k.startswith(prefix)]

    def blob(self, key):
        outer = self

        class _W:
            def __init__(self):
                self.cache_control = None
                self.name = key

            def upload_from_string(self, data, content_type=None,
                                   if_generation_match=None):
                outer._store(key, data, if_generation_match)

            def delete(self):
                del outer.objects[key]

        return _W()


class _RecordingS3(_FakeS3):
    """_FakeS3, das die Reihenfolge aller Schreib-/Löschzugriffe protokolliert
    (events = [("put"|"delete", key), …]) — für Publikations-Reihenfolge-Tests."""
    def __init__(self, objects=None):
        super().__init__(objects)
        self.events = []

    def blob(self, key):
        outer, inner = self, super().blob(key)

        class _W:
            name = key
            cache_control = None

            def upload_from_string(self, data, content_type=None, **kw):
                outer.events.append(("put", key))
                inner.upload_from_string(data, content_type, **kw)

            def delete(self):
                outer.events.append(("delete", key))
                inner.delete()

        return _W()

    def list_blobs(self, prefix=""):
        outer = self

        class _RB(_FakeBlob):
            def delete(self):
                outer.events.append(("delete", self.name))
                super().delete()

        return [_RB(self, k) for k in sorted(self.objects)
                if k.startswith(prefix)]


def _vrec(id_, slug="lindental", stadt="Eichendorf", kommune="Samtgemeinde Lindental",
          freigabedatum="2026-06-20", betreff="Neubau Grundschule Nordheide",
          vorlagennummer="BV-69/2025", stem="A1", anlagen=()):
    """Mini-explorer.json-Record: Haupt-PDF + optionale Anlagen (Label-Liste)."""
    url = f"{_BASE}/{slug}/vorlagen/{stem}/00_vorlage.pdf"
    docs = [{"rolle": "vorlage", "label": "Vorlage", "url": url, "reihenfolge": 0}]
    for i, label in enumerate(anlagen, 1):
        docs.append({"rolle": "anlage", "label": label, "reihenfolge": i,
                     "url": f"{_BASE}/{slug}/vorlagen/{stem}/{i:02d}_{label}.pdf"})
    return {"id": id_, "slug": slug, "stadt": stadt, "kommune": kommune,
            "betreff": betreff, "vorlagennummer": vorlagennummer,
            "freigabedatum": freigabedatum, "pdf_view_url": url,
            "dokumente": docs}


def _srec(id_, slug="lindental", stadt="Eichendorf",
          kommune="Samtgemeinde Lindental", gremium="Samtgemeinderat",
          sitzungsdatum="2026-06-01", stem="S1"):
    """Mini-sitzungen.json-Record mit einem Protokoll-PDF."""
    return {"id": id_, "slug": slug, "stadt": stadt, "kommune": kommune,
            "gremium": gremium, "sitzungsdatum": sitzungsdatum,
            "dokumente": [{"doktyp": "protokoll", "label": "Protokoll",
                           "url": f"{_BASE}/{slug}/sitzungen/{stem}/protokoll_123.pdf"}]}


def test_enumerate_docs_applies_window_label_and_size_filters():
    records = [
        _vrec("lindental:1", stem="A1", anlagen=("Begruendung", "Lageplan")),
        _vrec("lindental:2", stem="A2", freigabedatum="2026-01-01"),  # vor dem Fenster
        _vrec("melle:1", slug="melle", stadt="Melle", kommune="Stadt Melle",
              stem="M1"),                                           # kein Sidecar
    ]
    sitzungen = [
        _srec("lindental:s1", stem="S1"),
        _srec("lindental:s2", stem="S2", sitzungsdatum="2026-01-05"),  # vor dem Fenster
    ]
    sizes = {
        "lindental/text/A1__00_vorlage.txt": 500,
        "lindental/text/A1__01_Begruendung.txt": 90,     # zu klein (< 400 Bytes)
        "lindental/text/A1__02_Lageplan.txt": 5000,      # Label-Skip (kein Fließtext)
        "lindental/text/A2__00_vorlage.txt": 5000,       # groß genug, aber zu alt
        "lindental/text/sitzung__S1__protokoll_123.txt": 12000,
        "lindental/text/sitzung__S2__protokoll_123.txt": 12000,  # zu alt
    }

    meta = be.enumerate_docs(records, sitzungen, sizes, since="2026-05-01")

    assert set(meta) == {"lindental/text/A1__00_vorlage.txt",
                         "lindental/text/sitzung__S1__protokoll_123.txt"}
    v = meta["lindental/text/A1__00_vorlage.txt"]
    assert v["art"] == "vorlage"
    assert v["pdf_key"] == "lindental/vorlagen/A1/00_vorlage.pdf"
    assert v["pdf_url"] == f"{_BASE}/lindental/vorlagen/A1/00_vorlage.pdf"
    assert v["datum"] == "2026-06-20"                  # = freigabedatum
    assert v["betreff"] == "Neubau Grundschule Nordheide"
    assert v["vorlage_id"] == "lindental:1"
    assert v["vorlagennummer"] == "BV-69/2025"
    assert (v["slug"], v["stadt"], v["kommune"]) == \
        ("lindental", "Eichendorf", "Samtgemeinde Lindental")
    assert v["sitzung_id"] is None and v["gremium"] is None
    s = meta["lindental/text/sitzung__S1__protokoll_123.txt"]
    assert s["art"] == "sitzung"
    assert s["pdf_key"] == "lindental/sitzungen/S1/protokoll_123.pdf"
    assert s["datum"] == "2026-06-01"                  # = sitzungsdatum
    assert s["sitzung_id"] == "lindental:s1"
    assert s["gremium"] == "Samtgemeinderat"
    assert s["betreff"] is None and s["vorlage_id"] is None
    assert s["label"] == "Protokoll" and s["rolle"] == "protokoll"


def test_enumerate_docs_dedups_and_honors_slug_filter():
    # pdf_view_url == dokumente[0].url -> nur EIN Kandidat je PDF (URL-Dedup).
    records = [_vrec("lindental:1", stem="A1"),
               _vrec("melle:1", slug="melle", stadt="Melle", stem="M1")]
    sizes = {"lindental/text/A1__00_vorlage.txt": 500,
             "melle/text/M1__00_vorlage.txt": 500}

    meta = be.enumerate_docs(records, [], sizes, since="2026-05-01")
    assert sorted(meta) == ["lindental/text/A1__00_vorlage.txt",
                            "melle/text/M1__00_vorlage.txt"]

    only = be.enumerate_docs(records, [], sizes, since="2026-05-01", slug="melle")
    assert list(only) == ["melle/text/M1__00_vorlage.txt"]


def test_pdf_key_from_url_unquotes_and_strips_bucket_prefix():
    assert be.pdf_key_from_url(
        f"{_BASE}/lindental/vorlagen/BV-69_2025/00_vorlage.pdf"
    ) == "lindental/vorlagen/BV-69_2025/00_vorlage.pdf"
    # URL-encodete Segmente werden dekodiert (bydoc-Key = unquoted Objekt-Key)
    assert be.pdf_key_from_url(
        f"{_BASE}/melle/vorlagen/VL%20X/01_Anlage%20Plan.pdf"
    ) == "melle/vorlagen/VL X/01_Anlage Plan.pdf"
    # Fremde URLs (RIS-Original statt GCS-Kopie) haben keinen Objekt-Key
    assert be.pdf_key_from_url("https://ris.example.de/doc.pdf") is None
    assert be.pdf_key_from_url(None) is None


def _raw_store(docs):
    return json.dumps({"prompt_version": "v2-2026-07-09",
                       "model": "gpt-5.4-mini", "docs": docs}).encode()


_CACHED_EXTRACTION = {
    "entities": [{"typ": "bauprojekt", "text": "Neubau einer Grundschule Nordheide",
                  "kanonisch": "Grundschule Nordheide", "rolle": None}],
    "extracted_at": "2026-07-01T00:00:00+00:00",
    "usage": {"prompt_tokens": 2000, "completion_tokens": 600},
}


def test_run_extracts_only_uncached_docs_and_writes_registry():
    records = [_vrec("lindental:1", stem="A1"),
               _vrec("lindental:2", stem="A2", betreff="Zweite Vorlage",
                     vorlagennummer="BV-70/2025")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "Volltext eins " * 100,
        "lindental/text/A2__00_vorlage.txt": "Volltext zwei " * 100,
        # A1 steht schon im Cache -> darf NIE erneut extrahiert werden.
        "data/entities-raw.json": _raw_store(
            {"lindental/text/A1__00_vorlage.txt": _CACHED_EXTRACTION}),
    })
    calls = []

    def fake_extract(text, stadt=None):
        calls.append((text[:13], stadt))
        return ([{"typ": "organisation", "text": "PQRS GmbH, Berlin",
                  "kanonisch": "PQRS GmbH", "rolle": None}],
                {"prompt_tokens": 100, "completion_tokens": 10})

    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", extract=fake_extract,
                   now="2026-07-09T14:00:00+00:00")

    # Idempotenz: nur A2 (nicht im Cache) geht ans LLM — mit Stadt-Kontext.
    assert calls == [("Volltext zwei", "Eichendorf")]
    assert stats["extracted"] == 1
    assert stats["cached"] == 1
    assert stats["errors"] == 0

    # raw enthält jetzt beide Extraktionen (Cache unangetastet + neu gemergt).
    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    assert raw["prompt_version"] and raw["model"]
    assert set(raw["docs"]) == {"lindental/text/A1__00_vorlage.txt",
                                "lindental/text/A2__00_vorlage.txt"}
    assert raw["docs"]["lindental/text/A1__00_vorlage.txt"] == _CACHED_EXTRACTION
    neu = raw["docs"]["lindental/text/A2__00_vorlage.txt"]
    assert neu["entities"][0]["kanonisch"] == "PQRS GmbH"
    assert neu["extracted_at"] == "2026-07-09T14:00:00+00:00"
    assert neu["usage"] == {"prompt_tokens": 100, "completion_tokens": 10}

    # Register: Index + Detail je Entität + bydoc, deterministisch aus raw gebaut.
    index = json.loads(s3.objects["data/entities-index.json"].decode())
    assert index["generated_at"] == "2026-07-09T14:00:00+00:00"
    assert index["since"] == "2026-05-01"
    by_name = {e["name"]: e for e in index["entities"]}
    assert set(by_name) == {"Grundschule Nordheide", "PQRS GmbH"}
    for e in index["entities"]:
        detail = json.loads(s3.objects[f"data/entities/{e['id']}.json"].decode())
        assert detail["id"] == e["id"] and detail["name"] == e["name"]
    bydoc = json.loads(s3.objects["data/entities-bydoc.json"].decode())
    assert set(bydoc["docs"]) == {"lindental/vorlagen/A1/00_vorlage.pdf",
                                  "lindental/vorlagen/A2/00_vorlage.pdf"}


def _ents(name, typ="organisation"):
    return [{"typ": typ, "text": name, "kanonisch": name, "rolle": None}]


def test_run_slug_narrows_extraction_but_registry_stays_complete():
    # --slug darf NUR die Extraktion (todo) verengen: das Register wird bei
    # jedem Lauf VOLL überschrieben — ein Slug-Lauf, der nur seine Kommune
    # enumeriert, würde die Entitäten aller anderen Kommunen aus Index/bydoc
    # werfen und deren Detail-JSONs als Orphans löschen.
    records = [_vrec("lindental:1", stem="A1"),
               _vrec("melle:1", slug="melle", stadt="Melle",
                     kommune="Stadt Melle", stem="M1")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "melle/text/M1__00_vorlage.txt": "zwei " * 100,
        # Melle ist bereits extrahiert (LLM-Cache) — muss im Register bleiben.
        "data/entities-raw.json": _raw_store(
            {"melle/text/M1__00_vorlage.txt": _CACHED_EXTRACTION}),
    })
    calls = []

    def fake_extract(text, stadt=None):
        calls.append(stadt)
        return _ents("PQRS GmbH"), {"prompt_tokens": 1, "completion_tokens": 1}

    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", slug="lindental", extract=fake_extract,
                   now="2026-07-09T14:00:00+00:00", log=lambda *_: None)

    # Nur die lindental-Docs gehen ans LLM ...
    assert calls == ["Eichendorf"]
    assert stats["extracted"] == 1
    # ... aber das Register enthält weiterhin BEIDE Kommunen.
    index = json.loads(s3.objects["data/entities-index.json"].decode())
    names = {e["name"] for e in index["entities"]}
    assert names == {"Grundschule Nordheide", "PQRS GmbH"}
    bydoc = json.loads(s3.objects["data/entities-bydoc.json"].decode())
    assert "melle/vorlagen/M1/00_vorlage.pdf" in bydoc["docs"]
    assert "lindental/vorlagen/A1/00_vorlage.pdf" in bydoc["docs"]


def test_run_counts_errors_keeps_going_and_aggregates_usage():
    records = [_vrec("lindental:1", stem="A1"),
               _vrec("lindental:2", stem="A2"),
               _vrec("lindental:3", stem="A3")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "lindental/text/A2__00_vorlage.txt": "zwei " * 100,
        "lindental/text/A3__00_vorlage.txt": "drei " * 100,
    })

    def flaky(text, stadt=None):
        if text.startswith("zwei"):
            raise be.openai_entities.OpenAIEntitiesError("boom")
        return (_ents("PQRS GmbH"),
                {"prompt_tokens": 100, "completion_tokens": 10})

    logs = []
    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", extract=flaky, workers=1,
                   now="2026-07-09T14:00:00+00:00", log=logs.append)

    assert stats["errors"] == 1
    assert stats["extracted"] == 2
    # Usage über alle erfolgreichen Calls aggregiert + $-Kosten daraus.
    assert stats["usage"] == {"prompt_tokens": 200, "completion_tokens": 20}
    # Default-Modell gpt-6-luna: 0,10 $ / 0,50 $ je 1M Tokens.
    assert stats["cost_usd"] == round((200 * 0.10 + 20 * 0.50) / 1e6, 6)
    # Fehler-Key NICHT gecacht -> nächster Lauf versucht ihn erneut.
    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    assert "lindental/text/A2__00_vorlage.txt" not in raw["docs"]
    # Kostenreport auf stdout (hier: log-Sammler).
    assert any("$" in line and "Tokens" in line for line in logs)


def test_run_counts_non_llm_worker_errors_and_keeps_going():
    # Auch NICHT-LLM-Fehler im Worker (z.B. GCS-Fehler beim Sidecar-Download)
    # dürfen run() nicht crashen: sonst würden ungeflushte bezahlte
    # Extraktionen verworfen und gequeuete LLM-Calls trotzdem bezahlt+verworfen.
    records = [_vrec("lindental:1", stem="A1"),
               _vrec("lindental:2", stem="A2"),
               _vrec("lindental:3", stem="A3")]

    class _FlakyS3(_FakeS3):
        def get_blob(self, key):
            if key == "lindental/text/A2__00_vorlage.txt":
                raise RuntimeError("GCS 503 beim Sidecar-Download")
            return super().get_blob(key)

    s3 = _FlakyS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "lindental/text/A2__00_vorlage.txt": "zwei " * 100,
        "lindental/text/A3__00_vorlage.txt": "drei " * 100,
    })
    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", workers=1,
                   now="2026-07-09T14:00:00+00:00",
                   extract=lambda t, stadt=None: (
                       _ents("PQRS GmbH"),
                       {"prompt_tokens": 1, "completion_tokens": 1}),
                   log=lambda *_: None)

    assert stats["errors"] == 1
    assert stats["extracted"] == 2
    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    # Fehler-Key NICHT gecacht (Retry im nächsten Lauf), Erfolge schon.
    assert set(raw["docs"]) == {"lindental/text/A1__00_vorlage.txt",
                                "lindental/text/A3__00_vorlage.txt"}


def test_run_flushes_paid_extractions_even_on_hard_abort():
    # Bricht der Lauf hart ab (z.B. Ctrl-C/Job-Eviction als BaseException, die
    # das breite except Exception bewusst NICHT fängt), müssen bereits bezahlte
    # Extraktionen trotzdem in den Cache geflusht sein — sonst kostet der
    # nächste Lauf dieselben LLM-Calls erneut.
    records = [_vrec("lindental:1", stem="A1", freigabedatum="2026-06-20"),
               _vrec("lindental:2", stem="A2", freigabedatum="2026-06-01")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "lindental/text/A2__00_vorlage.txt": "zwei " * 100,
    })

    def extract(text, stadt=None):
        if text.startswith("zwei"):        # das ältere Doc, läuft als zweites
            raise KeyboardInterrupt()
        return _ents("PQRS GmbH"), {"prompt_tokens": 1, "completion_tokens": 1}

    with pytest.raises(KeyboardInterrupt):
        be.run(s3=s3, records=records, sitzungen=[], personen=[],
               since="2026-05-01", workers=1, extract=extract,
               now="2026-07-09T14:00:00+00:00", log=lambda *_: None)

    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    assert "lindental/text/A1__00_vorlage.txt" in raw["docs"]   # bezahlt -> gecacht
    # Das Register wird bei einem Abbruch bewusst NICHT (halb) geschrieben.
    assert "data/entities-index.json" not in s3.objects


def test_run_respects_limit_newest_first():
    records = [_vrec("lindental:1", stem="A1", freigabedatum="2026-06-01"),
               _vrec("lindental:2", stem="A2", freigabedatum="2026-06-20")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "lindental/text/A2__00_vorlage.txt": "zwei " * 100,
    })
    calls = []

    def fake_extract(text, stadt=None):
        calls.append(text[:4])
        return _ents("PQRS GmbH"), {"prompt_tokens": 1, "completion_tokens": 1}

    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", extract=fake_extract, limit=1,
                   now="2026-07-09T14:00:00+00:00", log=lambda *_: None)

    assert calls == ["zwei"]                # das neuere Doc zuerst
    assert stats["extracted"] == 1 and stats["todo"] == 1


def test_run_dry_run_calls_no_llm_and_writes_nothing():
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _FakeS3({"lindental/text/A1__00_vorlage.txt": "eins " * 100})

    def boom(text, stadt=None):
        raise AssertionError("dry-run darf das LLM nie rufen")

    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", extract=boom, dry_run=True,
                   now="2026-07-09T14:00:00+00:00", log=lambda *_: None)

    assert stats["todo"] == 1
    assert "data/entities-raw.json" not in s3.objects
    assert "data/entities-index.json" not in s3.objects
    assert "data/entities-bydoc.json" not in s3.objects


def test_run_deletes_orphaned_detail_files():
    # Eine Entität ist aus dem Register gefallen (z.B. Doc aus dem Fenster
    # gerutscht) -> ihre data/entities/<id>.json muss verschwinden.
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _FakeS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "data/entities/e-000000000000.json": b"{}",   # verwaist
    })
    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", now="2026-07-09T14:00:00+00:00",
                   extract=lambda t, stadt=None: (
                       _ents("PQRS GmbH"),
                       {"prompt_tokens": 1, "completion_tokens": 1}),
                   log=lambda *_: None)

    assert stats["entities"] == 1
    assert "data/entities/e-000000000000.json" not in s3.objects
    live = [k for k in s3.objects if k.startswith("data/entities/")]
    assert len(live) == 1                       # nur die lebende Entität


def test_registry_publishes_details_before_index_and_deletes_orphans_last():
    # Index/bydoc listen Entitäten, deren Detail-JSONs per sequenziellen PUTs
    # entstehen — stünde der Index zuerst, lieferten neu gelistete Entitäten
    # minutenlang 404 (und ein Crash dazwischen ließe es dauerhaft so).
    # Deshalb: ERST alle Detail-Files, DANN Index+bydoc, ZULETZT Orphans löschen.
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _RecordingS3({
        "lindental/text/A1__00_vorlage.txt": "eins " * 100,
        "data/entities/e-000000000000.json": b"{}",   # verwaist
    })
    be.run(s3=s3, records=records, sitzungen=[], personen=[],
           since="2026-05-01", now="2026-07-09T14:00:00+00:00",
           extract=lambda t, stadt=None: (
               _ents("PQRS GmbH"), {"prompt_tokens": 1, "completion_tokens": 1}),
           log=lambda *_: None)

    detail_puts = [i for i, (op, k) in enumerate(s3.events)
                   if op == "put" and k.startswith("data/entities/")]
    index_put = s3.events.index(("put", "data/entities-index.json"))
    bydoc_put = s3.events.index(("put", "data/entities-bydoc.json"))
    orphan_del = s3.events.index(("delete", "data/entities/e-000000000000.json"))
    assert detail_puts, "es muss mindestens ein Detail-File geben"
    assert max(detail_puts) < min(index_put, bydoc_put)
    assert orphan_del > max(index_put, bydoc_put)


def test_run_local_out_writes_registry_to_dir_instead_of_gcs(tmp_path):
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _FakeS3({"lindental/text/A1__00_vorlage.txt": "eins " * 100})

    stats = be.run(s3=s3, records=records, sitzungen=[], personen=[],
                   since="2026-05-01", now="2026-07-09T14:00:00+00:00",
                   local_out=str(tmp_path),
                   extract=lambda t, stadt=None: (
                       _ents("PQRS GmbH"),
                       {"prompt_tokens": 1, "completion_tokens": 1}),
                   log=lambda *_: None)

    index = json.loads((tmp_path / "entities-index.json").read_text())
    assert len(index["entities"]) == 1
    eid = index["entities"][0]["id"]
    assert json.loads((tmp_path / "entities" / f"{eid}.json").read_text())["id"] == eid
    assert (tmp_path / "entities-bydoc.json").exists()
    # Register NICHT nach GCS (Frontend-Dev ohne Live-Daten anfassen) —
    # der LLM-Cache (raw) geht trotzdem nach GCS (Extraktion kostet Geld).
    assert "data/entities-index.json" not in s3.objects
    assert "data/entities-bydoc.json" not in s3.objects
    assert "data/entities-raw.json" in s3.objects
    assert stats["entities"] == 1


def test_run_aborts_hard_when_sitzungen_index_unloadable(monkeypatch):
    # Ein transienter Fehler beim Laden von sitzungen.json darf NICHT (wie in
    # ftidx._load_sitzungen) zu [] verschluckt werden: das voll überschreibende
    # Register würde sonst schrumpfen (Sitzungs-Entitäten raus, ihre
    # Detail-Files als Orphans gelöscht). Lauf muss abbrechen, kein Write.
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _FakeS3({"lindental/text/A1__00_vorlage.txt": "eins " * 100})

    def boom(url, timeout=None):
        raise ConnectionError("GCS down")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    with pytest.raises(ConnectionError):
        be.run(s3=s3, records=records, sitzungen=None, personen=[],
               since="2026-05-01", now="2026-07-09T14:00:00+00:00",
               extract=lambda t, stadt=None: (
                   _ents("PQRS GmbH"),
                   {"prompt_tokens": 1, "completion_tokens": 1}),
               log=lambda *_: None)

    assert "data/entities-index.json" not in s3.objects
    assert "data/entities-bydoc.json" not in s3.objects


def test_run_flush_preserves_concurrent_raw_extractions():
    # Lost-Update-Schutz: schreibt ein PARALLELER Lauf zwischen unserem
    # Start-Read und dem Flush eigene (bezahlte!) Extraktionen in
    # data/entities-raw.json, dürfen die nicht überschrieben werden —
    # der Flush muss frisch lesen und fremde text_keys behalten.
    records = [_vrec("lindental:1", stem="A1")]
    s3 = _FakeS3({"lindental/text/A1__00_vorlage.txt": "eins " * 100})

    def extract_and_race(text, stadt=None):
        # Simuliert den parallelen Lauf, der jetzt seinen Cache flusht.
        s3._store("data/entities-raw.json", _raw_store(
            {"melle/text/M1__00_vorlage.txt": _CACHED_EXTRACTION}))
        return _ents("PQRS GmbH"), {"prompt_tokens": 1, "completion_tokens": 1}

    be.run(s3=s3, records=records, sitzungen=[], personen=[],
           since="2026-05-01", extract=extract_and_race,
           now="2026-07-09T14:00:00+00:00", log=lambda *_: None)

    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    assert set(raw["docs"]) == {"melle/text/M1__00_vorlage.txt",
                                "lindental/text/A1__00_vorlage.txt"}


def test_write_raw_uses_generation_precondition_and_retries_on_conflict():
    # Merge allein reicht nicht: schreibt der parallele Lauf ZWISCHEN unserem
    # frischen GET und dem PUT, verlöre ein unbedingter PUT dessen Extraktionen
    # trotzdem. Der PUT muss mit if_generation_match (Generation vom frischen
    # GET) laufen, bei PreconditionFailed erneut lesen+mergen.
    raced = {"done": False}

    class _RacingS3(_FakeS3):
        def get_blob(self, key):
            blob = super().get_blob(key)   # Snapshot (Inhalt + Generation)
            if key == be.RAW_KEY and not raced["done"]:
                raced["done"] = True
                # JETZT flusht der parallele Lauf -> unsere Generation ist stale.
                self._store(be.RAW_KEY, _raw_store({
                    "melle/text/M1__00_vorlage.txt": _CACHED_EXTRACTION,
                    "oparla/text/O1__00_vorlage.txt": _CACHED_EXTRACTION,
                }))
            return blob

    s3 = _RacingS3({"data/entities-raw.json": _raw_store(
        {"melle/text/M1__00_vorlage.txt": _CACHED_EXTRACTION})})

    be._write_raw(s3, {"lindental/text/A1__00_vorlage.txt": _CACHED_EXTRACTION})

    raw = json.loads(s3.objects["data/entities-raw.json"].decode())
    assert set(raw["docs"]) == {"melle/text/M1__00_vorlage.txt",
                                "oparla/text/O1__00_vorlage.txt",
                                "lindental/text/A1__00_vorlage.txt"}


def test_write_raw_gives_up_after_bounded_retries():
    # Endloser Konflikt (z.B. Dauer-Schreiber) darf nicht endlos loopen:
    # nach begrenzten Versuchen fliegt ein Fehler statt einer Endlosschleife.
    class _AlwaysStaleS3(_FakeS3):
        def get_blob(self, key):
            blob = super().get_blob(key)
            if key == be.RAW_KEY:
                self._store(be.RAW_KEY, _raw_store({}))   # immer dazwischenfunken
            return blob

    s3 = _AlwaysStaleS3({"data/entities-raw.json": _raw_store({})})

    with pytest.raises(Exception, match="entities-raw"):
        be._write_raw(s3, {"lindental/text/A1__00_vorlage.txt": _CACHED_EXTRACTION},
                      log=lambda *_: None)


def test_main_validates_since_as_iso_date(monkeypatch):
    # '09.05.2026' verglich lexikographisch gegen ISO-Daten immer als "kleiner"
    # -> Fenster still deaktiviert -> potenzieller Voll-Archiv-LLM-Lauf.
    # Ein Nicht-ISO-Datum muss deshalb schon am Parser scheitern.
    calls = {}
    monkeypatch.setattr(
        be, "run", lambda **kw: calls.update(kw) or {"errors": 0, "extracted": 0,
                                                     "usage": {}, "entities": 0})

    monkeypatch.setattr("sys.argv", ["build_entities.py", "--since", "09.05.2026"])
    with pytest.raises(SystemExit) as exc:
        be.main()
    assert exc.value.code == 2          # argparse-Fehler, run() nie erreicht
    assert not calls

    # Gültiges ISO-Datum läuft unverändert (als String) nach run() durch.
    monkeypatch.setattr("sys.argv", ["build_entities.py", "--since", "2026-05-01",
                                     "--dry-run"])
    assert be.main() == 0
    assert calls["since"] == "2026-05-01"


def test_run_failed_only_when_all_llm_calls_fail():
    # Muster Zielverhalten: einzelne Fehler tolerieren (nächster Lauf holt sie
    # nach), aber ein systematischer Totalausfall muss den Lauf fehlschlagen.
    assert be._run_failed({"errors": 3, "extracted": 0}) is True
    assert be._run_failed({"errors": 3, "extracted": 1}) is False
    assert be._run_failed({"errors": 0, "extracted": 0}) is False   # ruhiger Lauf
    assert be._run_failed({"errors": 0, "extracted": 5}) is False


def test_kostenbericht_rechnet_mit_dem_preis_des_benutzten_modells(monkeypatch):
    """Ein fest verdrahteter mini-Preis hätte nach dem Wechsel auf Luna das
    Siebenfache ausgewiesen."""
    monkeypatch.setattr(be.s3util, "_ENV", {"OPENAI_MODEL_ENTITAETEN": "gpt-5.4-mini"})
    s3 = _FakeS3({"lindental/text/A1__00_vorlage.txt": "eins " * 100})
    stats = be.run(s3=s3, records=[_vrec("lindental:1", stem="A1")], sitzungen=[],
                   personen=[], since="2026-05-01", workers=1,
                   extract=lambda text, stadt=None: (
                       _ents("PQRS GmbH"),
                       {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}),
                   now="2026-07-09T14:00:00+00:00", log=lambda *_: None)
    assert stats["cost_usd"] == 0.75 + 4.50
