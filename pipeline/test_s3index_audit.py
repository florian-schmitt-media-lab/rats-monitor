"""Test: explorer.json aus den GCS-Sidecars bauen und gegen Drift absichern.

Hintergrund: `data/explorer.json` wurde bisher NUR inkrementell gepflegt
(`merge_new` im stündlichen Lauf). Ging der Rückgabewert eines Passes verloren
(Wurf nach dem ersten Upload), lag das PDF in GCS, fehlte aber im Index — und
weil `build_fulltext_db` seine Vorlagen-Dokumente AUS explorer.json zieht, fehlte
es damit auch in der Volltextsuche: still unsichtbar, ohne Heilungspfad. Der
einzige Vollbau (`build_s3_index.py`) las aus der LOKALEN SQLite-DB und hätte den
Index beim Lauf sogar auf deren veralteten Stand geschrumpft.

Autoritativ sind die Metadaten-Sidecars `<slug>/meta/<source_id>.json` in GCS:
sie werden im selben Schritt wie das PDF geschrieben und tragen alle Felder, die
`to_index_record` braucht.
"""
import json
import s3index


class FakeBlob:
    def __init__(self, name):
        self.name = name


class FakeBucket:
    """Minimaler Bucket-Stub: Präfix-Listing + JSON-Objekte."""

    def __init__(self, objects):
        self.objects = dict(objects)     # key -> python-Objekt (wird als JSON geliefert)
        self.written = {}

    def list_blobs(self, prefix=""):
        return [FakeBlob(k) for k in sorted(self.objects) if k.startswith(prefix)]


def _rec(slug, sid, betreff="Betreff", freigabe="2026-08-01"):
    return {"id": f"{slug}:{sid}", "slug": slug, "stadt": slug.title(),
            "source_id": sid, "vorlagennummer": f"VL {sid}", "betreff": betreff,
            "dienststelle": "Amt", "vorlagenart": "Beschlussvorlage",
            "freigabedatum": freigabe, "detail_url": f"https://ris/{sid}",
            "s3_key": f"{slug}/vorlagen/{sid}/00_vorlage.pdf",
            "dokumente": [], "beratungen": []}


def test_liest_alle_sidecars_einer_kommune(monkeypatch):
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        "melle/meta/VL-2.json": _rec("melle", "VL-2"),
        "melle/vorlagen/VL-1/00_vorlage.pdf": None,   # kein Sidecar -> ignorieren
    })
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.objects.get(key, default))

    records = s3index.load_records_from_gcs(bucket, ["melle"])

    assert sorted(r["id"] for r in records) == ["melle:VL-1", "melle:VL-2"]


def test_audit_findet_vorlage_die_im_index_fehlt(monkeypatch):
    """Der Drift-Fall aus der Praxis: PDF + Sidecar liegen in GCS, der Index kennt
    die Vorlage nicht — sie fehlt damit auch in der Volltextsuche."""
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        "melle/meta/VL-2.json": _rec("melle", "VL-2"),
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.objects.get(key, default))

    report = s3index.audit(bucket, ["melle"])

    assert report["sidecars"] == 2
    assert report["index"] == 1
    assert report["missing_in_index"] == ["melle:VL-2"]
    assert report["index_only"] == []
    assert report["drift"] is True


def _patch_write(monkeypatch, bucket, geschrieben):
    """Faengt den Schreibweg ab — seit dem Lost-Update-Schutz ist das `_cas`,
    nicht mehr `write_index`: der Merge sitzt IM mutator, damit ein paralleler
    Schreiber nicht überbügelt wird (s. test_index_lost_update.py)."""
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.objects.get(key, default))

    def fake_cas(s3, mutator, **kw):
        neu = mutator(s3index.load_index(s3))
        if neu is None:
            return None
        neu = s3index._fertig(neu)
        geschrieben.append(neu)
        return len(neu)

    monkeypatch.setattr(s3index, "_cas", fake_cas)


def test_repair_schreibt_den_index_neu_wenn_eine_vorlage_fehlt(monkeypatch):
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        "melle/meta/VL-2.json": _rec("melle", "VL-2"),
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    report = s3index.repair(bucket, ["melle"])

    assert report["repaired"] is True
    assert len(geschrieben) == 1
    assert sorted(r["id"] for r in geschrieben[0]) == ["melle:VL-1", "melle:VL-2"]


def test_repair_ruehrt_einen_konsistenten_index_nicht_an(monkeypatch):
    """Kein Drift -> kein Write: der Index behält seine Generation, das Frontend
    seinen Cache."""
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    report = s3index.repair(bucket, ["melle"])

    assert report["drift"] is False
    assert report["repaired"] is False
    assert geschrieben == []


def test_repair_schreibt_nicht_wenn_der_index_dabei_einbrechen_wuerde(monkeypatch):
    """Schutz vor genau dem Unfall, den die alte DB-Quelle darstellte: ein Rebuild
    aus einer unvollständigen Quelle hätte den Index zusammengestrichen und die
    fehlenden Vorlagen aus Explorer UND Volltextsuche entfernt."""
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", f"VL-{i}"))
                            for i in range(1, 21)],      # 20 im Index, 1 Sidecar
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    report = s3index.repair(bucket, ["melle"])

    assert report["drift"] is True
    assert report["repaired"] is False
    assert geschrieben == []                       # Index unangetastet
    assert "nicht geschrieben" in report["aborted"]


def test_force_schreibt_auch_ohne_drift(monkeypatch):
    """Ersetzt die Fähigkeit des alten DB-Vollbaus: Index komplett neu schreiben,
    damit Ableitungen in to_index_record (z.B. refine_vorlagenart) rückwirkend
    greifen — ohne Re-Scrape."""
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    report = s3index.repair(bucket, ["melle"], force=True)

    assert report["drift"] is False
    assert report["repaired"] is True
    assert len(geschrieben) == 1


def test_audit_meldet_sidecars_ohne_verwertbare_id(monkeypatch):
    """Legacy-Sidecars des Alt-Scrapers tragen weder id noch slug/source_id
    (etwa oparla/meta/VO_2026_8455.json). Die dürfen NICHT still übergangen
    werden — sonst meldet der Audit 'keine Abweichung', obwohl er einen Teil des
    Bestands gar nicht bewerten konnte."""
    kaputt = {"vorlagennummer": "VO/2026/8284", "betreff": "Alt-Bestand"}
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        "melle/meta/alt.json": kaputt,
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.objects.get(key, default))

    report = s3index.audit(bucket, ["melle"])

    assert report["unusable"] == ["melle/meta/alt.json"]
    assert report["sidecars"] == 1          # nur das verwertbare zählt als erfasst
    assert report["missing_in_index"] == []


def test_repair_schreibt_keine_records_ohne_id(monkeypatch):
    """Ein Record ohne ableitbare id würde als kaputter Eintrag (id=None) im
    Explorer landen."""
    bucket = FakeBucket({
        "melle/meta/VL-1.json": _rec("melle", "VL-1"),
        "melle/meta/VL-2.json": _rec("melle", "VL-2"),
        "melle/meta/alt.json": {"vorlagennummer": "X"},
        s3index.INDEX_KEY: [s3index.to_index_record(_rec("melle", "VL-1"))],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    s3index.repair(bucket, ["melle"])

    assert sorted(r["id"] for r in geschrieben[0]) == ["melle:VL-1", "melle:VL-2"]
    assert all(r["id"] for r in geschrieben[0])


def test_audit_findet_pdf_ohne_sidecar_layoutunabhaengig(monkeypatch):
    """Ein PDF, das kein Sidecar referenziert, ist NIRGENDS sichtbar: nicht im
    Explorer und (weil der Volltext-Index seine Vorlagen aus explorer.json zieht)
    auch nicht in der Suche. Genau so sähe der Verlustfall aus, wenn ein Pass nach
    dem Upload wirft.

    Die Zuordnung läuft über den Ordner-Stamm, nicht den vollen Key: im Bucket
    liegen beide Layouts nebeneinander (Alt: `<stem>.pdf`, neu: `<stem>/00_vorlage.pdf`)
    und viele Alt-Sidecars zeigen noch auf die Einzeldatei — ein Key-Vergleich
    würde die alle fälschlich als Waisen melden.
    """
    sc = _rec("melle", "VL-1")
    sc["s3_key"] = "melle/vorlagen/VL-1.pdf"          # Alt-Layout im Sidecar
    bucket = FakeBucket({
        "melle/meta/VL-1.json": sc,
        "melle/vorlagen/VL-1.pdf": None,              # Alt-Datei
        "melle/vorlagen/VL-1/00_vorlage.pdf": None,   # dieselbe Vorlage, neues Layout
        "melle/vorlagen/VL-9/00_vorlage.pdf": None,   # echte Waise
        s3index.INDEX_KEY: [s3index.to_index_record(sc)],
    })
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.objects.get(key, default))

    report = s3index.audit(bucket, ["melle"], check_pdfs=True)

    assert report["orphan_pdfs"] == ["melle/vorlagen/VL-9"]
    assert report["drift"] is True


def test_waisen_loesen_keinen_index_write_aus(monkeypatch):
    """Ein PDF ohne Sidecar kann ein Rebuild NICHT heilen (es gibt keine Metadaten
    dafür). Es wird gemeldet, aber der Index bleibt unangetastet — sonst schriebe
    der nächtliche Lauf jede Nacht denselben unveränderten Index neu."""
    sc = _rec("melle", "VL-1")
    bucket = FakeBucket({
        "melle/meta/VL-1.json": sc,
        "melle/vorlagen/VL-1/00_vorlage.pdf": None,
        "melle/vorlagen/VL-9/00_vorlage.pdf": None,     # Waise
        s3index.INDEX_KEY: [s3index.to_index_record(sc)],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    report = s3index.repair(bucket, ["melle"], check_pdfs=True)

    assert report["orphan_pdfs"] == ["melle/vorlagen/VL-9"]
    assert report["repaired"] is False
    assert geschrieben == []


def test_repair_verarmt_bestehende_eintraege_nicht(monkeypatch):
    """Sidecars sind NICHT immer die reichste Quelle: Alt-Sidecars tragen teils
    leere dokumente/beratungen und noch den Alt-Layout-Key, während der Index-
    Eintrag (aus einem späteren Merge) Anlagen und Beratungsfolge kennt. Ein
    Rebuild, der stumpf ersetzt, löschte die Anlagen-Links — und damit die Anlagen
    aus der Volltextsuche, die ihre Dokumente aus explorer.json zieht.
    """
    arm = _rec("melle", "VL-1")                     # Sidecar ohne dokumente
    reich = s3index.to_index_record(_rec("melle", "VL-1"))
    reich["dokumente"] = [{"rolle": "anlage", "label": "Anlage", "reihenfolge": 1,
                           "url": "https://x/melle/vorlagen/VL-1/01_Anlage.pdf"}]
    reich["beratungen"] = [{"gremium": "Rat", "sitzungsdatum": "2026-07-01"}]
    bucket = FakeBucket({
        "melle/meta/VL-1.json": arm,
        "melle/meta/VL-2.json": _rec("melle", "VL-2"),
        s3index.INDEX_KEY: [reich],
    })
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    s3index.repair(bucket, ["melle"])

    neu = {r["id"]: r for r in geschrieben[0]}
    assert set(neu) == {"melle:VL-1", "melle:VL-2"}      # fehlende Vorlage ergänzt
    assert neu["melle:VL-1"]["dokumente"] == reich["dokumente"]   # Anlagen erhalten
    assert neu["melle:VL-1"]["beratungen"] == reich["beratungen"]


def test_force_rechnet_ableitungen_neu_ohne_zu_verarmen(monkeypatch):
    """--force soll Ableitungen aus to_index_record rückwirkend greifen lassen
    (z.B. refine_vorlagenart), aber die reicheren Bestandsfelder behalten."""
    sc = _rec("melle", "VL-1", betreff="Änderungsantrag zum Haushalt")
    alt = s3index.to_index_record(_rec("melle", "VL-1", betreff="Alter Betreff"))
    alt["vorlagenart"] = "Beschlussvorlage"
    alt["dokumente"] = [{"rolle": "anlage", "label": "Anlage", "reihenfolge": 1,
                         "url": "https://x/melle/vorlagen/VL-1/01_Anlage.pdf"}]
    bucket = FakeBucket({"melle/meta/VL-1.json": sc, s3index.INDEX_KEY: [alt]})
    geschrieben = []
    _patch_write(monkeypatch, bucket, geschrieben)

    s3index.repair(bucket, ["melle"], force=True)

    neu = geschrieben[0][0]
    assert neu["betreff"] == "Änderungsantrag zum Haushalt"   # aus dem Sidecar
    assert neu["vorlagenart"] == "Änderungsantrag"            # Ableitung greift
    assert neu["dokumente"] == alt["dokumente"]               # Bestand nicht verarmt


# ---------------------------------------------------------------------------
# Nächtliche Konsistenz-Stufe: der 3-Uhr-Rebuild-Job heilt den Index, BEVOR er
# die Volltext-DB daraus baut. Ohne das bliebe eine Lücke bis zum nächsten
# manuellen Lauf bestehen — und die Volltext-DB würde sie mit einbauen.
# ---------------------------------------------------------------------------
# Ein Manifest mit passender zstd-Kopie: ohne sie bliebe der Rebuild-Ping aus
# (build_fulltext_db.kopie_gesund).
_GESUND = {"db": "data/fulltext-a.db", "db_zst": "data/fulltext-a.db.zst", "db_size": 9}


def test_naechtlicher_rebuild_heilt_index_vor_dem_volltext_bau(monkeypatch):
    import build_fulltext_db as ftidx

    reihenfolge = []
    monkeypatch.setattr(ftidx.s3index, "repair",
                        lambda *a, **k: reihenfolge.append("repair") or
                        {"drift": False, "repaired": False, "missing_in_index": [],
                         "index_only": [], "unusable": [], "orphan_pdfs": [],
                         "sidecars": 0, "index": 0, "written": 0})
    monkeypatch.setattr(ftidx, "run", lambda **kw: reihenfolge.append("fts") or _GESUND)
    monkeypatch.setattr(ftidx.hc, "ping_success", lambda name: reihenfolge.append("ping"))
    monkeypatch.setattr(ftidx.s3util, "get_client", lambda: object())
    monkeypatch.setattr("sys.argv", ["build_fulltext_db.py", "--rebuild"])

    ftidx.main()

    assert reihenfolge == ["repair", "fts", "ping"]


def test_stuendlicher_append_heilt_nicht(monkeypatch):
    """Der stündliche Append-Lauf soll schnell bleiben: die Konsistenz-Stufe
    (listet alle Sidecars + PDFs) gehört in den Nachtlauf, nicht in jeden Lauf."""
    import build_fulltext_db as ftidx

    reihenfolge = []
    monkeypatch.setattr(ftidx.s3index, "repair",
                        lambda *a, **k: reihenfolge.append("repair"))
    monkeypatch.setattr(ftidx, "run", lambda **kw: reihenfolge.append("fts") or _GESUND)
    monkeypatch.setattr(ftidx.hc, "ping_success", lambda name: None)
    monkeypatch.setattr("sys.argv", ["build_fulltext_db.py", "--append"])

    ftidx.main()

    assert reihenfolge == ["fts"]


def test_fehler_in_der_heilung_killt_den_volltext_bau_nicht(monkeypatch):
    """Ein transienter GCS-Fehler beim Sidecar-Listing darf den nächtlichen
    Volltext-Rebuild nicht verhindern — sonst würde ein Konsistenz-Problem zum
    Ausfall des Suchindex."""
    import build_fulltext_db as ftidx

    reihenfolge = []
    def boom(*a, **k):
        raise ConnectionError("GCS weg")
    monkeypatch.setattr(ftidx.s3index, "repair", boom)
    monkeypatch.setattr(ftidx, "run", lambda **kw: reihenfolge.append("fts") or _GESUND)
    monkeypatch.setattr(ftidx.hc, "ping_success", lambda name: reihenfolge.append("ping"))
    monkeypatch.setattr(ftidx.s3util, "get_client", lambda: object())
    monkeypatch.setattr("sys.argv", ["build_fulltext_db.py", "--rebuild"])

    ftidx.main()

    assert reihenfolge == ["fts", "ping"]
