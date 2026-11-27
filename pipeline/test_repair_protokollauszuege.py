"""Tests für die Einmal-Reparatur der Protokollauszüge.

Zwei reine Teile, kein Netz und kein GCS: (1) welche Bestands-Dokumente durch
den neuen Klassifizierer zu `protokollauszug` werden und wohin ihre Objekte
umziehen müssen, (2) der gezielte Index-Patch dafür.
"""
import repair_protokollauszuege as R
import s3sitzungen as s3sitz

BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


def _sitzung(*dokumente, slug="bersenbrueck", sid="2025-12-02_stadtrat"):
    return {"id": f"{slug}:{sid}", "slug": slug, "gremium": "Stadtrat",
            "sitzungsdatum": "2025-12-02", "dokumente": list(dokumente)}


def _doc(doktyp, label, name):
    return {"doktyp": doktyp, "label": label,
            "url": f"{BASE}/bersenbrueck/sitzungen/2025-12-02_stadtrat/{name}"}


def test_findet_die_falsch_einsortierten_auszuege():
    # Bis zur Einführung des Doktyps liefen die SessionNet-Auszüge als
    # Vollprotokoll mit — erkennbar allein am Label.
    idx = [_sitzung(
        _doc("protokoll", "Protokoll öffentlich", "protokoll_141879.pdf"),
        _doc("protokoll", "Auszug Protokoll TOP 4", "protokoll_74015.pdf"),
        _doc("einladung", "Einladung", "einladung_9.pdf"))]
    treffer = R.reklassifizierungen(idx)
    assert len(treffer) == 1
    t = treffer[0]
    assert t["sitzung_id"] == "bersenbrueck:2025-12-02_stadtrat"
    assert t["alt_key"] == "bersenbrueck/sitzungen/2025-12-02_stadtrat/protokoll_74015.pdf"
    assert t["neu_key"] == \
        "bersenbrueck/sitzungen/2025-12-02_stadtrat/protokollauszug_74015.pdf"
    assert t["neu_url"].endswith("/protokollauszug_74015.pdf")


def test_der_sidecar_zieht_mit_um():
    # Ohne den Sidecar-Umzug müsste der Text neu extrahiert werden — bei einem
    # gescannten Auszug hiesse das, die Document-AI-Erkennung erneut zu bezahlen.
    idx = [_sitzung(_doc("protokoll", "Protokollauszug - TOP 09",
                         "protokoll_36229.pdf"))]
    t = R.reklassifizierungen(idx)[0]
    assert t["alt_sidecar"] == \
        "bersenbrueck/text/sitzung__2025-12-02_stadtrat__protokoll_36229.txt"
    assert t["neu_sidecar"] == \
        "bersenbrueck/text/sitzung__2025-12-02_stadtrat__protokollauszug_36229.txt"


def test_ein_beschlusstext_im_bestand_wird_ebenfalls_umgehaengt():
    # Die ss-Schreibweise klassifizierte früher als 'beschlussuebersicht' und
    # liegt so im Bestand — auch die muss mit.
    idx = [_sitzung(_doc("beschlussuebersicht", "Beschlusstext VL-31/2026 (öffentlich)",
                         "beschlussuebersicht_x.pdf"))]
    assert len(R.reklassifizierungen(idx)) == 1


def test_richtig_einsortiertes_bleibt_unberuehrt():
    idx = [_sitzung(
        _doc("protokoll", "Protokoll öffentlich", "protokoll_1.pdf"),
        _doc("beschlussuebersicht", "Beschlussübersicht öffentlich",
             "beschlussuebersicht_2.pdf"),
        _doc("protokollauszug", "Auszug Protokoll TOP 4", "protokollauszug_3.pdf"))]
    assert R.reklassifizierungen(idx) == []


def test_fremde_urls_werden_uebersprungen():
    # Ein Dokument, das (noch) auf das RIS-Original zeigt, hat kein GCS-Objekt,
    # das umziehen könnte.
    idx = [_sitzung({"doktyp": "protokoll", "label": "Auszug Protokoll TOP 4",
                     "url": "https://ris.bersenbrueck.de/bi/getfile.asp?id=74015"})]
    assert R.reklassifizierungen(idx) == []


# ---- der gezielte Index-Patch ---------------------------------------------
class _FakeS3:
    def __init__(self, index):
        self.index = index
        self.geschrieben = 0

    def get_blob(self, key):
        return None

    def blob(self, key):
        raise AssertionError("unerwarteter Write")


def test_patch_setzt_doktyp_und_url(monkeypatch):
    idx = [_sitzung(
        _doc("protokoll", "Protokoll öffentlich", "protokoll_1.pdf"),
        _doc("protokoll", "Auszug Protokoll TOP 4", "protokoll_74015.pdf"))]
    geschrieben = {}
    # Seit dem Lost-Update-Schutz läuft der Patch über `_cas` (der Merge sitzt
    # im mutator, damit ein paralleler Schreiber nicht überbügelt wird).
    monkeypatch.setattr(s3sitz, "_cas",
                        lambda s3, mutator, **kw: geschrieben.setdefault(
                            "idx", mutator(idx)))

    alt = f"{BASE}/bersenbrueck/sitzungen/2025-12-02_stadtrat/protokoll_74015.pdf"
    neu = f"{BASE}/bersenbrueck/sitzungen/2025-12-02_stadtrat/protokollauszug_74015.pdf"
    n = s3sitz.patch_dokument_typ(None, {alt: {"doktyp": "protokollauszug", "url": neu}})
    assert n == 1
    docs = geschrieben["idx"][0]["dokumente"]
    assert docs[0]["doktyp"] == "protokoll"          # unberührt
    assert docs[1]["doktyp"] == "protokollauszug"
    assert docs[1]["url"] == neu


def test_patch_ohne_treffer_schreibt_nicht(monkeypatch):
    idx = [_sitzung(_doc("protokoll", "Protokoll öffentlich", "protokoll_1.pdf"))]
    def kein_write(s3, mutator, **kw):
        assert mutator(idx) is None, "ohne Treffer darf nichts geschrieben werden"

    monkeypatch.setattr(s3sitz, "_cas", kein_write)
    assert s3sitz.patch_dokument_typ(None, {"https://x/y.pdf": {"doktyp": "a"}}) == 0


# ---- _laden: der Merge darf keine Bestands-Dokumente verlieren -------------
class _FakeAdapter:
    QUELLE = "fake"

    def __init__(self):
        self.geholt = []

    def fetch_sitzungsdokument(self, session, bucket, cfg, sitzung, doc):
        self.geholt.append(doc["doktyp"])
        return {"ok": True, "skipped": doc["doktyp"] != "protokollauszug",
                "doktyp": doc["doktyp"], "quelle_doc_id": doc["quelle_doc_id"],
                "s3_key": f"x/{doc['doktyp']}_{doc['quelle_doc_id']}.pdf",
                "label": doc.get("label"), "error": None}


def test_laden_reicht_alle_dokumente_der_sitzung_weiter(monkeypatch):
    # s3sitzungen.merge_new ERSETZT die Dokument-Liste einer Sitzung. Wer nur
    # die Auszüge weiterreicht, wirft Niederschrift, Einladung und Tagesordnung
    # aus dem Index — genau der Datenverlust, den diese Reparatur nicht
    # anrichten darf.
    gemerged = {}
    monkeypatch.setattr(R.s3sitz, "merge_new",
                        lambda s3, recs: gemerged.setdefault("recs", recs))
    sitzung = {"source_id": "42", "gremium": "Rat", "sitzungsdatum": "2026-06-08",
               "oeffentlich": 1, "kommune": "Probehain", "detail_url": None,
               "dokumente": [
                   {"doktyp": "protokoll", "quelle_doc_id": "ns", "label": "Niederschrift"},
                   {"doktyp": "einladung", "quelle_doc_id": "el", "label": "Einladung"},
                   {"doktyp": "protokollauszug", "quelle_doc_id": "bt", "label": "Beschlußtext"}]}
    adapter = _FakeAdapter()
    n = R._laden(None, None, {"slug": "probehain", "stadt": "Probehain"},
                 [sitzung], adapter, dry=False, log=lambda *a: None)
    assert n == 1                                   # gezaehlt werden nur Auszüge
    assert adapter.geholt == ["protokoll", "einladung", "protokollauszug"]
    typen = [d["doktyp"] for d in gemerged["recs"][0]["dokumente"]]
    assert typen == ["protokoll", "einladung", "protokollauszug"]


def test_laden_ueberspringt_sitzungen_ohne_auszug(monkeypatch):
    monkeypatch.setattr(R.s3sitz, "merge_new",
                        lambda s3, recs: (_ for _ in ()).throw(AssertionError("merge")))
    adapter = _FakeAdapter()
    sitzung = {"source_id": "43", "dokumente": [
        {"doktyp": "protokoll", "quelle_doc_id": "ns", "label": "Niederschrift"}]}
    assert R._laden(None, None, {"slug": "x", "stadt": "X"}, [sitzung],
                    adapter, dry=False, log=lambda *a: None) == 0
    assert adapter.geholt == []


# ---- Abbruchsicherheit und Index-Bereinigung ------------------------------
class _FakeBucket:
    """Minimal-Bucket: kennt nur, welche Keys existieren."""

    def __init__(self, keys):
        self.keys = set(keys)
        self.kopiert, self.gelöscht = [], []


def _fake_gcs(monkeypatch, bucket):
    monkeypatch.setattr(R.s3util, "object_exists", lambda b, k: k in b.keys)

    def copy(b, src, dst):
        b.kopiert.append((src, dst))
        b.keys.add(dst)
    monkeypatch.setattr(R.s3util, "copy_object", copy)

    def delete(b, k):
        b.gelöscht.append(k)
        b.keys.discard(k)
    monkeypatch.setattr(R.s3util, "delete_object", delete)


T = {"alt_key": "x/sitzungen/1/protokoll_9.pdf",
     "neu_key": "x/sitzungen/1/protokollauszug_9.pdf",
     "alt_sidecar": "x/text/sitzung__1__protokoll_9.txt",
     "neu_sidecar": "x/text/sitzung__1__protokollauszug_9.txt",
     "alt_url": "https://b/x/sitzungen/1/protokoll_9.pdf",
     "neu_url": "https://b/x/sitzungen/1/protokollauszug_9.pdf"}


def test_umzug_kopiert_vor_dem_loeschen(monkeypatch):
    b = _FakeBucket([T["alt_key"], T["alt_sidecar"]])
    _fake_gcs(monkeypatch, b)
    assert R._umziehen(b, dict(T), dry=False, log=lambda *a: None) is True
    assert b.kopiert == [(T["alt_key"], T["neu_key"]),
                         (T["alt_sidecar"], T["neu_sidecar"])]
    assert b.gelöscht == [T["alt_sidecar"], T["alt_key"]]


def test_ein_bereits_umgezogenes_dokument_gilt_als_erledigt(monkeypatch):
    # Bricht ein Lauf NACH dem Umzug, aber VOR dem Index-Patch ab, findet der
    # zweite Lauf das Alt-Objekt nicht mehr. Er muss den Eintrag trotzdem
    # melden, sonst bleibt der Index für immer auf der toten URL stehen —
    # `reklassifizierungen()` findet ihn ja weiter (der Index ist unverändert).
    b = _FakeBucket([T["neu_key"]])
    _fake_gcs(monkeypatch, b)
    assert R._umziehen(b, dict(T), dry=False, log=lambda *a: None) is True
    assert b.kopiert == [] and b.gelöscht == []


def test_ohne_alt_und_ohne_neu_wird_uebersprungen(monkeypatch):
    b = _FakeBucket([])
    _fake_gcs(monkeypatch, b)
    assert R._umziehen(b, dict(T), dry=False, log=lambda *a: None) is False


def test_index_bereinigung_raeumt_die_alten_urls_weg():
    # Der Fundstellen-Index kennt das Dokument unter der ALTEN URL — als
    # gescannt und (falls der alte Pfad etwas fand) mit einer Fundstelle ohne
    # Feld `quelle`. Die zählt als Vollprotokoll (Rang 3) und würde den neu
    # ausgewerteten Auszug (Rang 2) derselben Sitzung für immer verdrängen,
    # obwohl ihre pdf_url auf ein gelöschtes Objekt zeigt.
    index = {"gescannt": {T["alt_url"]: 1234, "https://b/x/sitzungen/1/protokoll_1.pdf": 99},
             "fundstellen": {"x:5": [{"sitzung_id": "x:1", "pdf_url": T["alt_url"],
                                      "auszug": "…", "ergebnis": True},
                                     {"sitzung_id": "x:2", "pdf_url": "https://b/other.pdf",
                                      "auszug": "…", "ergebnis": True}]}}
    n = R.index_bereinigen(index, [T["alt_url"]])
    assert n == 2                                    # 1 gescannt + 1 Fundstelle
    assert T["alt_url"] not in index["gescannt"]
    assert "https://b/x/sitzungen/1/protokoll_1.pdf" in index["gescannt"]
    assert [f["pdf_url"] for f in index["fundstellen"]["x:5"]] == ["https://b/other.pdf"]


def test_index_bereinigung_entfernt_leer_gewordene_vorlagen():
    index = {"gescannt": {}, "fundstellen": {"x:5": [{"pdf_url": T["alt_url"]}]}}
    R.index_bereinigen(index, [T["alt_url"]])
    assert index["fundstellen"] == {}


def test_index_bereinigung_ohne_treffer_aendert_nichts():
    index = {"gescannt": {"https://b/a.pdf": 1}, "fundstellen": {"x:5": [{"pdf_url": "https://b/a.pdf"}]}}
    assert R.index_bereinigen(index, ["https://b/weg.pdf"]) == 0
    assert index["gescannt"] and index["fundstellen"]


