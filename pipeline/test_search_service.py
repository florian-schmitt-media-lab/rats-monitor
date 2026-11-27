"""Tests des Volltext-Such-Service (Flask + DbHolder).

Netz-frei: der GCS-Zugriff wird ueber einen Fake-Bucket injiziert, der die
s3util-Schnittstelle (get_blob().download_as_bytes()/download_to_filename())
erfuellt. So testen wir Hot-Swap + Endpoint-Verhalten ohne echte Cloud.
"""
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time

import pytest
import zstandard

import analytics_pseudonym as ap
import search_service as svc


# --- Hilfen: echte kleine FTS5-DB auf Platte -------------------------------
def _write_db(path, rows):
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.execute("""CREATE TABLE docs(
        id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT, stadt TEXT,
        vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT,
        body TEXT, detail_url TEXT, pdf_view_url TEXT)""")
    cur.execute("""CREATE VIRTUAL TABLE docs_fts USING fts5(
        betreff, body, content='docs', content_rowid='id',
        tokenize = "unicode61 remove_diacritics 2")""")
    cur.executemany("""INSERT INTO docs(id, doc_id, slug, stadt, vorlagennummer,
        betreff, rolle, label, body, detail_url, pdf_view_url) VALUES
        (:id,:doc_id,:slug,:stadt,:vorlagennummer,:betreff,:rolle,:label,
         :body,:detail_url,:pdf_view_url)""", rows)
    cur.execute("INSERT INTO docs_fts(rowid, betreff, body) "
                "SELECT id, betreff, body FROM docs")
    con.commit()
    con.close()


def _row(**over):
    base = dict(id=1, doc_id="d1", slug="melle", stadt="Melle", vorlagennummer="VL-1",
                betreff="Klimaschutz", rolle="vorlage", label="Vorlage",
                body="Klimaschutzkonzept beschlossen", detail_url="http://x",
                pdf_view_url="http://x.pdf")
    base.update(over)
    return base


class _FakeBlob:
    def __init__(self, *, data=None, src=None):
        self._data = data
        self._src = src

    def download_as_bytes(self):
        return self._data

    def download_to_filename(self, dst):
        shutil.copyfile(self._src, dst)


class _FakeBucket:
    """Minimaler GCS-Bucket-Ersatz: Manifest als JSON-Blob, DB als Datei-Blob."""
    def __init__(self, db_key, db_file):
        self._db_key = db_key
        self._db_file = db_file
        self.download_count = 0

    def set(self, db_key, db_file):
        self._db_key, self._db_file = db_key, db_file

    def get_blob(self, key):
        if key == svc.MANIFEST_KEY:
            return _FakeBlob(data=json.dumps({"db": self._db_key}).encode("utf-8"))
        if key == self._db_key:
            self.download_count += 1
            return _FakeBlob(src=self._db_file)
        return None


# ---------------------------------------------------------------------------
# needs_reload — reine Entscheidungslogik.
# ---------------------------------------------------------------------------
def test_needs_reload_when_key_differs():
    assert svc.needs_reload("data/fulltext-aaa.db", "data/fulltext-bbb.db") is True


def test_needs_reload_when_nothing_cached():
    assert svc.needs_reload(None, "data/fulltext-aaa.db") is True


def test_no_reload_when_key_same():
    assert svc.needs_reload("data/fulltext-aaa.db", "data/fulltext-aaa.db") is False


def test_no_reload_when_manifest_has_no_key():
    # Kein gueltiger Manifest-Key -> nicht auf "nichts" umschwenken.
    assert svc.needs_reload("data/fulltext-aaa.db", None) is False


# ---------------------------------------------------------------------------
# DbHolder — laedt die DB und sucht darin; swappt bei Hash-Wechsel.
# ---------------------------------------------------------------------------
def test_holder_searches_real_db(tmp_path):
    dbf = tmp_path / "v1.db"
    _write_db(str(dbf), [_row(id=1, vorlagennummer="VL-1")])
    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)))
    hits = holder.search("klima")
    assert len(hits) == 1
    assert hits[0]["vorlagennummer"] == "VL-1"
    assert "\x01" in hits[0]["snip"]


def test_holder_hot_swaps_on_key_change(tmp_path):
    db1 = tmp_path / "v1.db"
    db2 = tmp_path / "v2.db"
    _write_db(str(db1), [_row(id=1, vorlagennummer="ALT")])
    _write_db(str(db2), [_row(id=1, vorlagennummer="NEU")])
    bucket = _FakeBucket("data/fulltext-v1.db", str(db1))
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)  # ttl=0 -> jeder Call prueft
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    bucket.set("data/fulltext-v2.db", str(db2))
    # Stale-while-revalidate: dieser Request stösst den Tausch nur an und
    # sucht noch in der alten DB; danach ist die neue da.
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert holder.wait_for_refresh(5)
    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"
    assert bucket.download_count == 2  # zweimal geladen (Swap)


def test_holder_search_respects_limit(tmp_path):
    dbf = tmp_path / "many.db"
    _write_db(str(dbf), [_row(id=i, vorlagennummer=f"VL-{i}", betreff="Klimaschutz",
                              body="klima") for i in range(1, 61)])
    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)))
    assert len(holder.search("klima")) == 50          # Default
    assert len(holder.search("klima", limit=5)) == 5  # custom


def test_holder_reuses_db_within_ttl(tmp_path):
    dbf = tmp_path / "v1.db"
    _write_db(str(dbf), [_row(id=1)])
    bucket = _FakeBucket("data/fulltext-v1.db", str(dbf))
    holder = svc.DbHolder(bucket=bucket, reload_ttl=9999)
    holder.search("klima")
    holder.search("klima")
    assert bucket.download_count == 1  # innerhalb TTL nur einmal geladen



# ---------------------------------------------------------------------------
# Hintergrund-Tausch (stale-while-revalidate): ist schon eine DB geladen, zahlt
# kein Request den Download einer neuen Hash-Version. Nur der allererste Load
# blockiert.
# ---------------------------------------------------------------------------
class _GatedBlob:
    """DB-Blob, dessen Download erst weiterläuft, wenn `gate` gesetzt ist, und
    der auf Wunsch fehlschlägt: so lässt sich „Download läuft noch" und
    „Download scheitert" deterministisch nachstellen."""
    def __init__(self, bucket, src):
        self._bucket = bucket
        self._src = src

    def download_to_filename(self, dst):
        self._bucket.started.set()
        assert self._bucket.gate.wait(5), "Test-Gate nie geöffnet"
        if self._bucket.fail:
            raise RuntimeError("GCS-Schluckauf")
        shutil.copyfile(self._src, dst)


class _GatedBucket(_FakeBucket):
    def __init__(self, db_key, db_file):
        super().__init__(db_key, db_file)
        self.gate = threading.Event()
        self.gate.set()          # erster Load läuft ungebremst
        self.started = threading.Event()
        self.fail = False

    def get_blob(self, key):
        if key == self._db_key and key != svc.MANIFEST_KEY:
            self.download_count += 1
            return _GatedBlob(self, self._db_file)
        return super().get_blob(key)


def _search_within(holder, term, sekunden=2.0):
    """Sucht in einem Thread und scheitert, wenn die Suche blockiert (statt den
    ganzen Testlauf hängen zu lassen)."""
    ergebnis = {}
    t = threading.Thread(target=lambda: ergebnis.setdefault("hits", holder.search(term)))
    t.start()
    t.join(sekunden)
    assert not t.is_alive(), "Suche blockiert auf dem Download der neuen DB"
    return ergebnis["hits"]


@pytest.fixture
def zwei_dbs(tmp_path):
    db1, db2 = tmp_path / "v1.db", tmp_path / "v2.db"
    _write_db(str(db1), [_row(id=1, vorlagennummer="ALT")])
    _write_db(str(db2), [_row(id=1, vorlagennummer="NEU")])
    return str(db1), str(db2)


def test_warme_instanz_sucht_waehrend_des_downloads_in_der_alten_db(zwei_dbs):
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"

    bucket.gate.clear()
    bucket.started.clear()
    bucket.set("data/fulltext-v2.db", db2)
    assert _search_within(holder, "klima")[0]["vorlagennummer"] == "ALT"
    assert bucket.started.wait(2), "neuer Download nie gestartet"

    bucket.gate.set()
    assert holder.wait_for_refresh(5)
    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"
    assert holder.key == "data/fulltext-v2.db"


def test_waehrend_eines_downloads_startet_kein_zweiter(zwei_dbs):
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    holder.search("klima")
    bucket.gate.clear()
    bucket.set("data/fulltext-v2.db", db2)

    for _ in range(5):
        _search_within(holder, "klima")
    bucket.gate.set()
    assert holder.wait_for_refresh(5)

    assert bucket.download_count == 2  # Erst-Load + genau EIN Tausch


def test_gescheiterter_tausch_behaelt_alte_db_und_versucht_es_erneut(zwei_dbs):
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    holder.search("klima")

    bucket.fail = True
    bucket.set("data/fulltext-v2.db", db2)
    holder.search("klima")
    assert holder.wait_for_refresh(5)
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert holder.key == "data/fulltext-v1.db"

    bucket.fail = False
    holder.wait_for_refresh(5)   # der Such-Call oben kann schon neu angestossen haben
    holder.search("klima")
    assert holder.wait_for_refresh(5)
    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"


def test_gescheiterter_tausch_hinterlaesst_keine_datei(zwei_dbs, tmp_path, monkeypatch):
    monkeypatch.setattr(svc.tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    holder.search("klima")
    bucket.fail = True
    bucket.set("data/fulltext-v2.db", db2)
    holder.search("klima")
    assert holder.wait_for_refresh(5)

    # Nur die geladene v1 liegt noch da — kein halber v2-Download im tmpfs-RAM.
    assert len(list((tmp_path / "tmp").iterdir())) == 1


def test_nach_dem_tausch_ist_die_alte_datei_weg(zwei_dbs):
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    alt = holder.path()
    bucket.set("data/fulltext-v2.db", db2)
    holder.path()
    assert holder.wait_for_refresh(5)
    assert holder.path() != alt
    assert not os.path.exists(alt)  # zwei DBs im RAM-tmpfs nur während des Downloads


def test_suche_ueberlebt_den_tausch_zwischen_pfad_und_oeffnen(zwei_dbs, monkeypatch):
    """Eine Suche holt den Pfad der alten DB, der Tausch löscht die Datei, bevor
    sqlite sie öffnet. Früher: `unable to open database file`, also ein 500 für
    eine Nutzersuche. Jetzt: ein zweiter Versuch mit dem neuen Pfad."""
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=3600)
    alt = holder.path()
    bucket.set("data/fulltext-v2.db", db2)
    holder._download_and_swap("data/fulltext-v2.db")  # Tausch löscht `alt`
    assert not os.path.exists(alt)

    echter_pfad = svc.DbHolder.path
    aufrufe = []

    def veralteter_erster_pfad(self):
        aufrufe.append(1)
        return alt if len(aufrufe) == 1 else echter_pfad(self)

    monkeypatch.setattr(svc.DbHolder, "path", veralteter_erster_pfad)
    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"


def test_suche_wirft_weiter_wenn_die_db_selbst_kaputt_ist(zwei_dbs, tmp_path):
    """Der zweite Versuch gilt nur dem Tausch; eine kaputte aktuelle DB meldet
    weiter ihren Fehler, statt ihn zu verschlucken."""
    db1, _ = zwei_dbs
    holder = svc.DbHolder(bucket=_GatedBucket("data/fulltext-v1.db", db1), reload_ttl=3600)
    pfad = holder.path()
    os.remove(pfad)
    with pytest.raises(svc.sqlite3.OperationalError):
        holder.search("klima")


def _warmup_im_thread(c):
    ergebnis = {}
    t = threading.Thread(target=lambda: ergebnis.setdefault("r", c.get("/warmup")))
    t.start()
    return t, ergebnis


def test_warmup_blockiert_bis_die_erste_db_geladen_ist(zwei_dbs):
    db1, _ = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    bucket.gate.clear()
    holder = svc.DbHolder(bucket=bucket)
    c = svc.create_app(holder=holder, journal=_JournalDoppel()).test_client()

    t, ergebnis = _warmup_im_thread(c)
    assert bucket.started.wait(2)
    t.join(0.3)
    assert t.is_alive(), "Warmup kam zurück, bevor die DB geladen war"

    bucket.gate.set()
    t.join(5)
    assert ergebnis["r"].get_json() == {"ok": True, "key": "data/fulltext-v1.db"}


def test_warmup_wartet_auf_einen_laufenden_tausch(zwei_dbs):
    """Cloud Run drosselt die CPU zwischen Requests: ein Hintergrund-Download
    kommt nur voran, solange irgendein Request offen ist. Der Warmup-Ping des
    Explorers hält deshalb die Instanz so lange wach, bis der Tausch durch ist."""
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    c = svc.create_app(holder=holder, journal=_JournalDoppel()).test_client()
    c.get("/warmup")
    bucket.gate.clear()
    bucket.started.clear()
    bucket.set("data/fulltext-v2.db", db2)

    t, ergebnis = _warmup_im_thread(c)
    assert bucket.started.wait(2)
    t.join(0.3)
    assert t.is_alive(), "Warmup wartete nicht auf den laufenden Tausch"

    bucket.gate.set()
    t.join(5)
    assert ergebnis["r"].get_json()["key"] == "data/fulltext-v2.db"


def test_warmup_wartet_nicht_endlos_auf_den_tausch(zwei_dbs, monkeypatch):
    monkeypatch.setattr(svc, "WARMUP_REFRESH_WAIT", 0.2)
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    c = svc.create_app(holder=holder, journal=_JournalDoppel()).test_client()
    c.get("/warmup")
    bucket.gate.clear()
    bucket.set("data/fulltext-v2.db", db2)

    r = c.get("/warmup")
    assert r.get_json()["key"] == "data/fulltext-v1.db"   # alte DB, kein Hänger
    bucket.gate.set()
    assert holder.wait_for_refresh(5)


# ---------------------------------------------------------------------------
# Plausibilität vor dem Tausch: eine abgeschnittene oder kaputte Datei darf
# die funktionierende DB nie ersetzen.
# ---------------------------------------------------------------------------
class _SizedBlob(_GatedBlob):
    def __init__(self, bucket, src, size):
        super().__init__(bucket, src)
        self.size = size


def test_abgeschnittener_download_ersetzt_die_alte_db_nicht(zwei_dbs):
    db1, db2 = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    holder.search("klima")

    echte_groesse = os.path.getsize(db2)
    bucket.get_blob = lambda key, _orig=bucket.get_blob: (
        _SizedBlob(bucket, db2, echte_groesse + 4096)
        if key == "data/fulltext-v2.db" else _orig(key))
    bucket.set("data/fulltext-v2.db", db2)
    holder.search("klima")
    assert holder.wait_for_refresh(5)

    assert holder.key == "data/fulltext-v1.db"
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"


def test_kaputte_db_datei_ersetzt_die_alte_db_nicht(zwei_dbs, tmp_path):
    db1, _ = zwei_dbs
    kaputt = tmp_path / "kaputt.db"
    kaputt.write_bytes(b"<html>WAF-Seite statt SQLite</html>" * 100)
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    holder.search("klima")

    bucket.set("data/fulltext-v2.db", str(kaputt))
    holder.search("klima")
    assert holder.wait_for_refresh(5)

    assert holder.key == "data/fulltext-v1.db"
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"


# ---------------------------------------------------------------------------
# download_db — parallel in Stücken, Rückfall auf den Einzel-Stream.
# ---------------------------------------------------------------------------
def test_download_db_nimmt_per_default_den_einzel_stream(tmp_path):
    """Gemessen 2026-09-24: GCS→Cloud Run deckelt bei ~60–70 MiB/s je Instanz,
    egal ob 1, 2 oder 4 vCPU, Threads oder Prozesse. Parallel bringt nichts und
    kostet auf 1 vCPU die ganze CPU — also Einzel-Stream, solange nicht
    ausdrücklich Worker konfiguriert sind."""
    src = tmp_path / "src.db"
    src.write_bytes(b"ganz")
    dst = tmp_path / "dst.db"

    def chunked(blob, filename, workers):
        raise AssertionError("Parallel-Download darf per Default nicht laufen")

    art = svc.download_db(_FakeBlob(src=str(src)), str(dst), workers=1, chunked=chunked)
    assert dst.read_bytes() == b"ganz"
    assert art == "einzel-stream"


def test_download_db_laedt_parallel_wenn_es_geht(tmp_path):
    src = tmp_path / "src.db"
    src.write_bytes(b"x" * 100)
    dst = tmp_path / "dst.db"
    aufrufe = []

    def chunked(blob, filename, workers):
        aufrufe.append(filename)
        shutil.copyfile(str(src), filename)

    class _KeinEinzelStream:
        def download_to_filename(self, _):
            raise AssertionError("Einzel-Stream darf nicht laufen")

    art = svc.download_db(_KeinEinzelStream(), str(dst), workers=8, chunked=chunked)
    assert aufrufe == [str(dst)]
    assert dst.read_bytes() == b"x" * 100
    assert art.startswith("parallel")


def test_download_db_faellt_bei_fehler_auf_einzel_stream_zurueck(tmp_path):
    src = tmp_path / "src.db"
    src.write_bytes(b"ganz")
    dst = tmp_path / "dst.db"

    def kaputt(blob, filename, workers):
        with open(filename, "wb") as f:
            f.write(b"halb")
        raise RuntimeError("DataCorruption")

    art = svc.download_db(_FakeBlob(src=str(src)), str(dst), workers=8, chunked=kaputt)
    assert dst.read_bytes() == b"ganz"
    assert art == "einzel-stream"

# ---------------------------------------------------------------------------
# Komprimierte Kopie (db_zst): ~1/3 der Bytes über die Netz-Decke von
# ~60–70 MiB/s, entpackt wird beim Download im selben Strom. Jede Panne
# (fehlt, kaputt, zu kurz, passt nicht zur DB) fällt auf die normale DB zurück.
# ---------------------------------------------------------------------------

class _DateiBlob:
    """GCS-Blob-Ersatz über eine lokale Datei: kennt beide Download-Wege und
    liefert die Bytes in Stücken, wie der echte Client."""
    def __init__(self, src, zaehler, key):
        self._src, self._zaehler, self._key = src, zaehler, key
        self.size = os.path.getsize(src)

    def download_to_filename(self, dst):
        self._zaehler.append(self._key)
        shutil.copyfile(self._src, dst)

    def download_to_file(self, f):
        self._zaehler.append(self._key)
        with open(self._src, "rb") as s:
            for stueck in iter(lambda: s.read(4096), b""):
                f.write(stueck)


class _ZstBucket:
    """Manifest als dict, Objekte als Pfade. `geladen` hält die Reihenfolge der
    tatsächlich heruntergeladenen Keys fest."""
    def __init__(self, manifest, objekte):
        self.manifest, self.objekte, self.geladen = manifest, objekte, []

    def get_blob(self, key):
        if key == svc.MANIFEST_KEY:
            return _FakeBlob(data=json.dumps(self.manifest).encode("utf-8"))
        if key in self.objekte:
            return _DateiBlob(self.objekte[key], self.geladen, key)
        return None


def _zst(src, dst):
    with open(src, "rb") as s, open(dst, "wb") as d:
        zstandard.ZstdCompressor(level=3).copy_stream(s, d)
    return dst


@pytest.fixture
def zst_dbs(tmp_path):
    db1, db2 = tmp_path / "v1.db", tmp_path / "v2.db"
    _write_db(str(db1), [_row(id=1, vorlagennummer="ALT")])
    _write_db(str(db2), [_row(id=1, vorlagennummer="NEU")])
    return {
        "v1": str(db1), "v1.zst": _zst(str(db1), str(tmp_path / "v1.db.zst")),
        "v2": str(db2), "v2.zst": _zst(str(db2), str(tmp_path / "v2.db.zst")),
    }


def _manifest_mit_zst(name, pfad, groesse=None):
    key = f"data/fulltext-{name}.db"
    return {"db": key, "db_zst": f"{key}.zst",
            "db_size": os.path.getsize(pfad) if groesse is None else groesse}


def test_komprimierte_db_wird_geladen_statt_der_normalen(zst_dbs):
    bucket = _ZstBucket(_manifest_mit_zst("v1", zst_dbs["v1"]), {
        "data/fulltext-v1.db": zst_dbs["v1"],
        "data/fulltext-v1.db.zst": zst_dbs["v1.zst"],
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert holder.key == "data/fulltext-v1.db"
    assert bucket.geladen == ["data/fulltext-v1.db.zst"]


def test_manifest_ohne_zst_laedt_die_normale_db(zst_dbs):
    """Alte Manifeste (und alte Pipeline-Revisionen) kennen kein db_zst."""
    bucket = _ZstBucket({"db": "data/fulltext-v1.db"}, {
        "data/fulltext-v1.db": zst_dbs["v1"],
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert bucket.geladen == ["data/fulltext-v1.db"]


def test_zst_einer_anderen_db_wird_nie_geladen(zst_dbs):
    """Ein Lauf, der das Manifest fortschreibt, ohne db_zst zu kennen (alte
    Revision), trägt das db_zst der VORIGEN DB weiter. Dann gehört die
    komprimierte Kopie nicht zu `db` — sie zu laden, hieße unter dem neuen Key
    den alten Stand ausliefern."""
    manifest = {"db": "data/fulltext-v2.db", "db_zst": "data/fulltext-v1.db.zst",
                "db_size": os.path.getsize(zst_dbs["v1"])}
    bucket = _ZstBucket(manifest, {
        "data/fulltext-v2.db": zst_dbs["v2"],
        "data/fulltext-v1.db.zst": zst_dbs["v1.zst"],
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"
    assert bucket.geladen == ["data/fulltext-v2.db"]


def test_kaputtes_zst_faellt_auf_die_normale_db_zurueck(zst_dbs, tmp_path):
    kaputt = tmp_path / "kaputt.zst"
    kaputt.write_bytes(b"<html>kein zstd</html>" * 100)
    bucket = _ZstBucket(_manifest_mit_zst("v1", zst_dbs["v1"]), {
        "data/fulltext-v1.db": zst_dbs["v1"],
        "data/fulltext-v1.db.zst": str(kaputt),
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert bucket.geladen[-1] == "data/fulltext-v1.db"


def test_fehlendes_zst_faellt_auf_die_normale_db_zurueck(zst_dbs):
    bucket = _ZstBucket(_manifest_mit_zst("v1", zst_dbs["v1"]), {
        "data/fulltext-v1.db": zst_dbs["v1"],
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert bucket.geladen == ["data/fulltext-v1.db"]


def test_zst_wird_gegen_die_entpackte_groesse_aus_dem_manifest_geprueft(zst_dbs):
    """Ein abgeschnittener zstd-Strom wirft beim Entpacken nicht zwingend. Die
    Größe des GCS-Objekts taugt nicht als Maßstab (das ist die komprimierte),
    maßgeblich ist `db_size` aus dem Manifest."""
    falsch = os.path.getsize(zst_dbs["v1"]) + 4096
    bucket = _ZstBucket(_manifest_mit_zst("v1", zst_dbs["v1"], groesse=falsch), {
        "data/fulltext-v1.db": zst_dbs["v1"],
        "data/fulltext-v1.db.zst": zst_dbs["v1.zst"],
    })
    holder = svc.DbHolder(bucket=bucket)

    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"
    assert bucket.geladen == ["data/fulltext-v1.db.zst", "data/fulltext-v1.db"]


def test_warme_instanz_tauscht_auf_die_neue_komprimierte_db(zst_dbs):
    bucket = _ZstBucket(_manifest_mit_zst("v1", zst_dbs["v1"]), {
        "data/fulltext-v1.db.zst": zst_dbs["v1.zst"],
        "data/fulltext-v2.db.zst": zst_dbs["v2.zst"],
    })
    holder = svc.DbHolder(bucket=bucket, reload_ttl=0)
    assert holder.search("klima")[0]["vorlagennummer"] == "ALT"

    bucket.manifest = _manifest_mit_zst("v2", zst_dbs["v2"])
    holder.search("klima")
    assert holder.wait_for_refresh(5)

    assert holder.key == "data/fulltext-v2.db"
    assert holder.search("klima")[0]["vorlagennummer"] == "NEU"
    assert bucket.geladen == ["data/fulltext-v1.db.zst", "data/fulltext-v2.db.zst"]


# ---------------------------------------------------------------------------
# /search Endpoint — JSON-Trefferliste, leere Query, CORS.
# ---------------------------------------------------------------------------
@pytest.fixture
def client(tmp_path):
    dbf = tmp_path / "v1.db"
    _write_db(str(dbf), [
        _row(id=1, vorlagennummer="VL-1", betreff="Klimaschutz"),
        _row(id=2, vorlagennummer="VL-2", betreff="Radweg", body="Radweg Ausbau"),
    ])
    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)))
    # Fake-Journal: keine Suche im Test soll GCS anfassen (der Write ist
    # fail-open und schluckte den Fehler stumm, kostete aber jedes Mal ein
    # Timeout).
    app = svc.create_app(holder=holder, journal=_JournalDoppel())
    return app.test_client()


def test_search_endpoint_returns_json_hits(client):
    r = client.get("/search?q=klima")
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, list) and len(data) == 1
    assert data[0]["vorlagennummer"] == "VL-1"
    assert "snip" in data[0] and "slug" in data[0]


def test_search_endpoint_empty_query_returns_empty_list(client):
    r = client.get("/search?q=")
    assert r.status_code == 200
    assert r.get_json() == []


def test_search_endpoint_sets_cors_header(client):
    r = client.get("/search?q=klima")
    assert r.headers.get("Access-Control-Allow-Origin") == "*"


@pytest.fixture
def many_client(tmp_path):
    dbf = tmp_path / "many.db"
    _write_db(str(dbf), [_row(id=i, vorlagennummer=f"VL-{i}", betreff="Klimaschutz",
                              body="klima") for i in range(1, 61)])
    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)))
    return svc.create_app(holder=holder, journal=_JournalDoppel()).test_client()


def test_search_endpoint_default_limit_is_50(many_client):
    assert len(many_client.get("/search?q=klima").get_json()) == 50


def test_search_endpoint_respects_limit_param(many_client):
    assert len(many_client.get("/search?q=klima&limit=5").get_json()) == 5


def test_search_endpoint_lookahead_limit_returns_one_extra(many_client):
    # Frontend fragt limit+1 -> bei genug Treffern kommt genau 51 zurueck.
    assert len(many_client.get("/search?q=klima&limit=51").get_json()) == 51


def test_search_endpoint_clamps_huge_limit(many_client):
    # Absurd hohes limit darf den Service nicht sprengen -> auf MAX_LIMIT geklemmt,
    # hier durch die nur 60 Treffer sichtbar (alle 60, kein Fehler).
    r = many_client.get("/search?q=klima&limit=99999999")
    assert r.status_code == 200
    assert len(r.get_json()) == 60


def test_search_endpoint_invalid_limit_falls_back_to_default(many_client):
    assert len(many_client.get("/search?q=klima&limit=abc").get_json()) == 50


# ---------------------------------------------------------------------------
# X-Such-Db-Wartezeit-Ms: wie lange die Anfrage auf die geladene DB gewartet
# hat. Daran erkennt das Frontend den Kaltstart (PostHog `ladezeit`, art=suche,
# lage kalt/warm).
# ---------------------------------------------------------------------------
WARTEZEIT_HEADER = "X-Such-Db-Wartezeit-Ms"


def _wartezeit(r):
    wert = r.headers.get(WARTEZEIT_HEADER)
    assert wert is not None, f"{WARTEZEIT_HEADER} fehlt"
    assert wert.isdigit(), f"keine nicht-negative Ganzzahl: {wert!r}"
    return int(wert)


def test_search_meldet_die_wartezeit_auf_die_db(client):
    _wartezeit(client.get("/search?q=klima"))


def test_warmup_meldet_die_wartezeit_auf_die_db(client):
    _wartezeit(client.get("/warmup"))


LADEDAUER = 0.05  # s; klein halten, der Test soll schnell bleiben


def _langsam_ladende_app(tmp_path):
    dbf = tmp_path / "v1.db"
    _write_db(str(dbf), [_row(id=1)])

    def langsamer_download(blob, filename):
        time.sleep(LADEDAUER)
        blob.download_to_filename(filename)
        return "test"

    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)),
                          download=langsamer_download)
    return svc.create_app(holder=holder, journal=_JournalDoppel()).test_client()


def test_kaltstart_meldet_die_ladezeit_warme_anfrage_fast_null(tmp_path):
    c = _langsam_ladende_app(tmp_path)
    assert _wartezeit(c.get("/search?q=klima")) >= 40
    assert _wartezeit(c.get("/search?q=klima")) < 40


def test_wer_am_erst_load_ansteht_meldet_seine_wartezeit(zwei_dbs):
    db1, _ = zwei_dbs
    bucket = _GatedBucket("data/fulltext-v1.db", db1)
    bucket.gate.clear()
    app = svc.create_app(holder=svc.DbHolder(bucket=bucket),
                         journal=_JournalDoppel())
    antworten = {}

    def frage(name, pfad):
        antworten[name] = app.test_client().get(pfad)

    erste = threading.Thread(target=frage, args=("erste", "/warmup"))
    erste.start()
    assert bucket.started.wait(2)
    zweite = threading.Thread(target=frage, args=("zweite", "/search?q=klima"))
    zweite.start()
    time.sleep(LADEDAUER)          # zweite steht jetzt am Lock an
    bucket.gate.set()
    erste.join(5)
    zweite.join(5)
    assert _wartezeit(antworten["erste"]) >= 40
    assert _wartezeit(antworten["zweite"]) >= 40
    assert bucket.download_count == 1


def test_cors_gibt_den_wartezeit_header_frei(client):
    # Ohne Expose-Header liefert `res.headers.get()` im Browser null.
    for pfad in ("/search?q=klima", "/warmup"):
        freigegeben = client.get(pfad).headers.get(
            "Access-Control-Expose-Headers", "")
        assert WARTEZEIT_HEADER.lower() in \
            [h.strip().lower() for h in freigegeben.split(",")]


def test_health_endpoint_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json().get("ok") is True


# ---------------------------------------------------------------------------
# /terms Endpoint — Schreibvarianten fuers PDF-Highlighting, OHNE DB-Zugriff.
# ---------------------------------------------------------------------------
def test_terms_endpoint_returns_variants(client):
    r = client.get("/terms?q=Hafen-viertel")
    assert r.status_code == 200
    assert r.get_json() == {"q": "Hafen-viertel",
                            "terms": ["Hafen-viertel", "Hafen viertel", "Hafenviertel"]}


def test_terms_endpoint_is_cached_longer_than_search(client):
    # Der after_request-Hook setzt Cache-Control nur per setdefault (30 s) —
    # /terms muss den laengeren Wert selbst setzen, sonst greift der Default.
    assert client.get("/terms?q=Hafen").headers["Cache-Control"] == "public, max-age=3600"
    assert client.get("/search?q=klima").headers["Cache-Control"] == "public, max-age=30"


class _ExplodingHolder:
    """Holder, dessen DB-Zugriff immer wirft — simuliert kalte/kaputte DB."""
    key = None

    def path(self):
        raise AssertionError("/terms darf die DB nicht anfassen")

    def search(self, term, limit=None):
        raise AssertionError("/terms darf nicht suchen")


def test_terms_endpoint_works_without_db():
    # Reine String-Arbeit -> antwortet auch, wenn die DB nicht geladen werden kann.
    c = svc.create_app(holder=_ExplodingHolder()).test_client()
    r = c.get("/terms?q=Hafen-viertel")
    assert r.status_code == 200
    assert r.get_json()["terms"][0] == "Hafen-viertel"


def test_terms_endpoint_without_q_returns_empty_list(client):
    r = client.get("/terms")
    assert r.status_code == 200
    assert r.get_json() == {"q": "", "terms": []}


def test_terms_endpoint_sets_cors_header(client):
    assert client.get("/terms?q=Hafen").headers.get(
        "Access-Control-Allow-Origin") == "*"


# ---------------------------------------------------------------------------
# Journal (SPEC §7): der Such-Service ist die EINE zählende Quelle für
# "hat gesucht". Der Browser spricht direkt mit ihm, vorbei an Vercel und an
# jedem Adblocker-Filter für die App-Domain — deshalb zählt er selbst.
# ---------------------------------------------------------------------------
SECRET = "test-secret"
PSEUDO = "3f9ab2c1d4e5f607"


class _JournalDoppel:
    def __init__(self, wirft=False):
        self.objekte = []
        self.wirft = wirft

    def schreibe(self, obj, empfangen=None):
        if self.wirft:
            raise RuntimeError("GCS ist gerade schlecht gelaunt")
        self.objekte.append(obj)
        return "key"


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", SECRET)
    return SECRET


@pytest.fixture(autouse=True)
def ohne_secret(monkeypatch):
    """Standard ist KEIN Secret — sonst hinge grün oder rot an der .env.local
    der Maschine, die den Test gerade fährt."""
    monkeypatch.delenv("ANALYTICS_PSEUDONYM_SECRET", raising=False)


def _kennung(pseudo=PSEUDO, ablauf=None):
    return ap.kennung_signiere(pseudo, ablauf or (time.time() + 3600), SECRET)


def _app(tmp_path, journal, deckel=None):
    dbf = tmp_path / "v1.db"
    _write_db(str(dbf), [_row(id=1, betreff="Klimaschutz"),
                         _row(id=2, betreff="Klimaplan", body="klima")])
    holder = svc.DbHolder(bucket=_FakeBucket("data/fulltext-v1.db", str(dbf)))
    return svc.create_app(holder=holder, journal=journal,
                          deckel=deckel).test_client()


def test_gueltige_kennung_wird_zum_nutzer_im_journal(tmp_path, secret):
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    r = c.get(f"/search?q=klima&nk={_kennung()}")

    assert r.status_code == 200
    (obj,) = journal.objekte
    assert obj["quelle"] == "search"
    assert obj["nutzer"] == PSEUDO
    (ereignis,) = obj["events"]
    assert ereignis["art"] == "feature"
    assert ereignis["name"] == "search_performed"
    assert ereignis["detail"] == {"treffer": 2}


def test_kennung_im_header_wird_gelesen(tmp_path, secret):
    """Die Kennung gehört in einen HEADER, nicht in die Query.

    Cloud Run protokolliert `httpRequest.requestUrl` vollständig. Stünde die
    Kennung im Query-Parameter, entstünde in Cloud Logging je Suche die Zeile
    `q=<Begriff>&nk=<base64({p:<pseudonym>,…})>` — die Verknüpfung
    Suchbegriff↔Pseudonym in einem DRITTEN Speicher, den weder die Löschroutine
    noch die Datenschutz-Zusage aus SPEC §11 abdeckt."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    r = c.get("/search?q=klima", headers={"X-Nutzungs-Kennung": _kennung()})

    assert r.status_code == 200
    (obj,) = journal.objekte
    assert obj["nutzer"] == PSEUDO


def test_header_schlaegt_query_parameter(tmp_path, secret):
    """Beides gleichzeitig gibt es genau einmal: während des Frontend-Deploys,
    solange ein alter offener Tab noch `nk=` anhängt. Gewinnen muss der Header,
    sonst bliebe die Query der wirksame Weg und der Umbau folgenlos."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)
    anderer = "bbbb2222bbbb2222"

    r = c.get(f"/search?q=klima&nk={_kennung(anderer)}",
              headers={"X-Nutzungs-Kennung": _kennung(PSEUDO)})

    assert r.status_code == 200
    (obj,) = journal.objekte
    assert obj["nutzer"] == PSEUDO


def test_query_parameter_bleibt_als_rueckfall(tmp_path, secret):
    """Ein Frontend-Deploy erreicht nicht jeden offenen Tab sofort. Fiele der
    Query-Rückfall weg, zählten diese Tabs bis zum Reload anonym."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    c.get(f"/search?q=klima&nk={_kennung()}")

    (obj,) = journal.objekte
    assert obj["nutzer"] == PSEUDO


def test_preflight_auf_search_wird_beantwortet(client):
    """`X-Nutzungs-Kennung` ist kein „simple header" — der Browser schickt vor
    JEDER Suche einen OPTIONS-Preflight. Ohne Antwort samt erlaubtem Header
    liefe die Suche in einen 404-Preflight und verlöre die Kennung. `Max-Age`
    ist der Grund, warum das keine Latenz kostet: der Preflight passiert einmal
    am Tag je Origin, nicht je Suche."""
    r = client.options("/search", headers={
        "Origin": "https://ratsmonitor.example",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-nutzungs-kennung"})
    assert r.status_code in (200, 204)
    assert r.headers.get("Access-Control-Allow-Origin") == "*"
    assert "x-nutzungs-kennung" in \
        r.headers.get("Access-Control-Allow-Headers", "").lower()
    assert "GET" in r.headers.get("Access-Control-Allow-Methods", "")
    assert r.headers.get("Access-Control-Max-Age") == "86400"


def test_gefaelschte_kennung_wird_nicht_gezaehlt(tmp_path, secret):
    """Der Service ist `--allow-unauthenticated`; ein nacktes Pseudonym im
    Query-Parameter könnte jeder fälschen. Eine kaputte Kennung darf die Suche
    nicht kosten — gezählt wird sie aber auch nicht."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    kennung = _kennung()[:-4] + "xxxx"
    r = c.get(f"/search?q=klima&nk={kennung}")

    assert r.status_code == 200 and len(r.get_json()) == 2
    assert journal.objekte == []


def test_abgelaufene_kennung_wird_nicht_gezaehlt(tmp_path, secret):
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    r = c.get(f"/search?q=klima&nk={_kennung(ablauf=time.time() - 60)}")

    assert r.status_code == 200
    assert journal.objekte == []


def test_maschinensuche_ohne_kennung_wird_nicht_gezaehlt(tmp_path):
    """Der Abo-Dienst befragt denselben Endpunkt per HTTP (Env `SEARCH_URL`) —
    und ein einziger Abo-Lauf setzt Dutzende Suchen ab.

    Gezählt wurden sie als `nutzer: null`, und `suchen` ist eine der vier
    Zielmetriken vor der Chefredaktion: die Zahl maß damit „wie oft hat die
    Pipeline den Index befragt", nicht „wie oft hat jemand recherchiert".
    Belegt in Produktion: zehn frische Objekte binnen Sekunden, alle
    `quelle: "search"`, alle ohne Nutzer, alle mit demselben Zeitstempel."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    r = c.get("/search?q=klima")

    assert r.status_code == 200 and len(r.get_json()) == 2
    assert journal.objekte == []


def test_ohne_secret_wird_gar_nicht_gezaehlt(tmp_path):
    """Fehlt `ANALYTICS_PSEUDONYM_SECRET` am Dienst, gilt KEINE Kennung
    (fail-closed wie `abo_auth.pruefe`) — und damit zählt auch die Suche eines
    echten Redakteurs nicht. Das ist die richtige Richtung: lieber eine Lücke,
    die der Deadman des Rollups sieht, als eine Zahl aus Maschinen-Suchen."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    c.get(f"/search?q=klima&nk={_kennung()}")

    assert journal.objekte == []


def test_der_suchbegriff_steht_nicht_im_journal(tmp_path, secret):
    """Recherchegeheimnis (Entscheidung 24): das Zählwerk kennt nur
    "hat gesucht". Der Begriff läuft über `/api/suchbegriff` ins Protokoll,
    nicht hierher."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    c.get(f"/search?q=klimaschutz&nk={_kennung()}")

    assert "klima" not in json.dumps(journal.objekte).lower()


def test_warmup_schreibt_nichts(tmp_path):
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    c.get("/warmup")

    assert journal.objekte == []


def test_suche_ohne_begriff_schreibt_nichts(tmp_path):
    """Ein leeres `q` ist keine Suche, sondern ein geleertes Suchfeld."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal)

    c.get("/search?q=")
    c.get("/search")

    assert journal.objekte == []


def test_journal_fehler_kostet_keine_suche(tmp_path, secret):
    """Fail-open: der Write läuft nach dem Antwort-Bau, ein GCS-Schluckauf
    darf die Trefferliste nie kippen. Die Kennung muss gültig sein, sonst
    käme der Schreibversuch gar nicht erst zustande und der Test prüfte
    nichts."""
    c = _app(tmp_path, _JournalDoppel(wirft=True))

    r = c.get("/search?q=klima", headers={"X-Nutzungs-Kennung": _kennung()})

    assert r.status_code == 200 and len(r.get_json()) == 2


def test_deckel_je_kennung_und_tag(tmp_path, secret):
    """Ein Objekt je Suchanfrage ist bei echter Suchfrequenz ein paar Dutzend
    am Tag. Ein Skript, das den offenen Endpunkt hämmert, wäre etwas
    anderes."""
    journal = _JournalDoppel()
    c = _app(tmp_path, journal, deckel=svc.Tagesdeckel(grenze=2))
    kennung = _kennung()

    for _ in range(5):
        r = c.get(f"/search?q=klima&nk={kennung}")

    assert r.status_code == 200
    assert len(journal.objekte) == 2


def test_der_deckel_gilt_je_kennung_getrennt(tmp_path, secret):
    journal = _JournalDoppel()
    c = _app(tmp_path, journal, deckel=svc.Tagesdeckel(grenze=1))

    c.get(f"/search?q=klima&nk={_kennung('aaaa1111aaaa1111')}")
    c.get(f"/search?q=klima&nk={_kennung('aaaa1111aaaa1111')}")
    c.get(f"/search?q=klima&nk={_kennung('bbbb2222bbbb2222')}")

    assert [o["nutzer"] for o in journal.objekte] == ["aaaa1111aaaa1111",
                                                      "bbbb2222bbbb2222"]


def test_der_deckel_faellt_am_naechsten_tag_zurueck():
    deckel = svc.Tagesdeckel(grenze=1)

    assert deckel.darf(PSEUDO, "2026-08-24") is True
    assert deckel.darf(PSEUDO, "2026-08-24") is False
    assert deckel.darf(PSEUDO, "2026-08-25") is True
