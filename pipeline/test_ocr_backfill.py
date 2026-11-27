"""Tests für die reinen Helfer des OCR-Backfills (ocr_backfill.py).

Kein Netz/GCS/Document AI: _text_key_to_url wird gegen kleine explorer-Records
geprüft (deterministisches text_key -> URL-Mapping), _empty_sidecar_keys gegen
einen Fake-Bucket (list_blobs).
"""
import ocr_backfill

BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


class _FakeBlob:
    def __init__(self, name, size):
        self.name = name
        self.size = size


class _FakeS3:
    def __init__(self, blobs_by_prefix):
        self._blobs = blobs_by_prefix

    def list_blobs(self, prefix):
        return self._blobs.get(prefix, [])


# --- _text_key_to_url ------------------------------------------------------

def test_text_key_to_url_mappt_dokumente_auf_urls():
    anlage_url = f"{BASE}/musterstadt/vorlagen/BV-23_2026/01_Lageplan_Bolzplatz.pdf"
    rec = {
        "slug": "musterstadt",
        "id": "musterstadt:BV-23_2026",
        "vorlagennummer": "BV-23/2026",
        "pdf_view_url": f"{BASE}/musterstadt/vorlagen/BV-23_2026/00_vorlage.pdf",
        "dokumente": [
            {"rolle": "vorlage", "label": "Vorlage", "reihenfolge": 0,
             "url": f"{BASE}/musterstadt/vorlagen/BV-23_2026/00_vorlage.pdf"},
            {"rolle": "anlage", "label": "Lageplan", "reihenfolge": 1,
             "url": anlage_url},
        ],
    }
    mapping = ocr_backfill._text_key_to_url([rec])
    key = "musterstadt/text/BV-23_2026__01_Lageplan_Bolzplatz.txt"
    # text_key wird deterministisch aus der PDF-URL abgeleitet und zeigt zurück
    # auf genau diese URL (deckungsgleich mit dokumente[].url).
    assert mapping[key] == anlage_url
    assert all(v.startswith(BASE) for v in mapping.values())


def test_text_key_to_url_ueberspringt_docs_ohne_url():
    rec = {"slug": "melle", "id": "melle:1",
           "dokumente": [{"rolle": "anlage", "reihenfolge": 1}]}  # keine url
    assert ocr_backfill._text_key_to_url([rec]) == {}


# --- _session_text_key_to_url ----------------------------------------------
# Gescannte Protokolle bekommen ein leeres Sidecar unter <slug>/text/sitzung__...;
# damit der OCR-Job sie auflösen kann, braucht er das Sidecar-Key -> PDF-URL-Mapping
# auch für Sitzungs-Dokumente (die stehen NICHT in explorer.json).

def test_session_text_key_to_url_mappt_sitzungs_pdfs():
    key = "melle/sitzungen/4711/protokoll_D1.pdf"
    s3 = _FakeS3({"melle/sitzungen/": [_FakeBlob(key, 100)]})
    mapping = ocr_backfill._session_text_key_to_url(s3, ["melle"])
    assert any(v == f"{BASE}/{key}" for v in mapping.values())
    # Sidecar-Key liegt unter <slug>/text/ mit sitzung__-Präfix (OCR-Discovery sieht ihn).
    assert all(k.startswith("melle/text/sitzung__") for k in mapping)


# --- _empty_sidecar_keys ---------------------------------------------------

def test_empty_sidecar_keys_findet_nur_leere():
    s3 = _FakeS3({
        "musterstadt/text/": [
            _FakeBlob("musterstadt/text/a.txt", 0),      # leer -> ocr_pending
            _FakeBlob("musterstadt/text/b.txt", 500),    # gefüllt -> ignorieren
        ],
        "melle/text/": [
            _FakeBlob("melle/text/c.txt", 0),
        ],
    })
    keys = ocr_backfill._empty_sidecar_keys(s3, ["musterstadt", "melle"])
    assert set(keys) == {"musterstadt/text/a.txt", "melle/text/c.txt"}


def test_empty_sidecar_keys_leerer_slug():
    assert ocr_backfill._empty_sidecar_keys(_FakeS3({}), ["probehof"]) == []


# --- _keys_to_skip ---------------------------------------------------------
# Reine Bild-PDFs (Pläne, Luftbilder, Fotos) kommen aus der OCR dauerhaft leer
# zurück ("blank") und bleiben 0-Byte -> ohne Skip würden sie jede Stunde neu
# vergeblich ge-OCR-t. Der blank-Zustand ist pro Key ein Zähler bestätigter
# Blanks; ab `permanent_after` gilt der Key als gesichert textlos.

def test_keys_to_skip_normaler_lauf_ueberspringt_alle_bekannten():
    counts = {"a/text/plan.txt": 1, "b/text/foto.txt": 3}
    assert ocr_backfill._keys_to_skip(counts, daily_recheck=False, force_recheck=False) == {
        "a/text/plan.txt", "b/text/foto.txt"}


def test_keys_to_skip_daily_recheck_ueberspringt_nur_permanente():
    # count>=2 gilt als permanent -> auch im Tages-Recheck übersprungen;
    # frische Blanks (count<2) laufen zur Selbstheilung mit.
    counts = {"a/text/plan.txt": 1, "b/text/foto.txt": 3}
    assert ocr_backfill._keys_to_skip(counts, daily_recheck=True, force_recheck=False) == {
        "b/text/foto.txt"}


def test_keys_to_skip_force_recheck_ueberspringt_nichts():
    counts = {"a/text/plan.txt": 1, "b/text/foto.txt": 5}
    assert ocr_backfill._keys_to_skip(counts, daily_recheck=True, force_recheck=True) == set()


# --- _update_blank_counts --------------------------------------------------
# Pro Lauf fortgeschrieben: erneut-blank erhöht den Zähler (Richtung permanent),
# jetzt-mit-Text entfernt den Key, Fehler-Status lassen ihn unberührt.

def test_update_blank_counts_erhoeht_und_nimmt_neue_auf():
    counts = {"a/text/plan.txt": 2}
    results = [
        ("a/text/plan.txt", "http://x/plan.pdf", "blank"),    # wieder blank -> 3
        ("b/text/foto.txt", "http://x/foto.pdf", "blank"),    # neu blank -> 1
        ("c/text/antrag.txt", "http://x/antrag.pdf", "ocr"),  # Text -> nicht rein
        ("d/text/kaputt.txt", "http://x/kaputt.pdf", "download_failed"),  # ignorieren
    ]
    assert ocr_backfill._update_blank_counts(counts, results) == {
        "a/text/plan.txt": 3, "b/text/foto.txt": 1}


def test_update_blank_counts_entfernt_jetzt_lesbare():
    counts = {"a/text/plan.txt": 3, "a/text/antrag.txt": 2}
    # recheck ergab: antrag liefert jetzt Text -> raus (Selbstheilung).
    results = [("a/text/antrag.txt", "http://x/antrag.pdf", "ocr")]
    assert ocr_backfill._update_blank_counts(counts, results) == {"a/text/plan.txt": 3}


# --- _should_recheck -------------------------------------------------------
# Selbstheilung: der erste OCR-Lauf jedes Tages prüft die bekannten Blanks einmal
# neu (transient falsch geblacklistete Dokumente heilen sich binnen 24h), statt
# sie dauerhaft zu skippen. Entschieden über das gespeicherte last_recheck-Datum.

def test_should_recheck_wenn_noch_nie():
    assert ocr_backfill._should_recheck("2026-07-09", None) is True


def test_should_recheck_wenn_anderer_tag():
    assert ocr_backfill._should_recheck("2026-07-09", "2026-07-08") is True


def test_should_recheck_nicht_am_selben_tag():
    assert ocr_backfill._should_recheck("2026-07-09", "2026-07-09") is False


# --- _parse_blank_doc ------------------------------------------------------
# data/ocr-blank.json trägt Key->Blank-Zähler + last_recheck-Datum. Robust gegen
# Alt-Format (nur eine Key-Liste) und Müll (leer starten statt crashen).

def test_parse_blank_doc_count_schema():
    counts, last = ocr_backfill._parse_blank_doc(
        {"keys": {"a/text/plan.txt": 3, "b/text/foto.txt": 1}, "last_recheck": "2026-07-09"})
    assert counts == {"a/text/plan.txt": 3, "b/text/foto.txt": 1}
    assert last == "2026-07-09"


def test_parse_blank_doc_alt_listenformat_wird_count_1():
    # Alt-Format ohne Zähler: jeder Key startet provisorisch bei 1.
    counts, last = ocr_backfill._parse_blank_doc(["a/text/plan.txt", "b/text/foto.txt"])
    assert counts == {"a/text/plan.txt": 1, "b/text/foto.txt": 1}
    assert last is None


def test_parse_blank_doc_muell_startet_leer():
    assert ocr_backfill._parse_blank_doc(None) == ({}, None)
    assert ocr_backfill._parse_blank_doc("kaputt") == ({}, None)


# --- Zu große PDFs (Document AI nimmt synchron höchstens 40 MB) -------------
# Anlass: 46-MB-Karten aus einem Bebauungsplan, sechs Worker luden sie
# gleichzeitig in den Speicher, Document AI lehnte ab, der Job starb an signal 9.

class _FakeAntwort:
    """Gestreamte Antwort wie von requests: Content-Length im Kopf, Body per
    iter_content; merkt sich, ob gelesen wurde."""

    status_code = 200

    def __init__(self, laenge, body=b"%PDF"):
        self.headers = {"Content-Length": str(laenge)} if laenge is not None else {}
        self._body = body
        self.gelesen = False

    def iter_content(self, n):
        self.gelesen = True
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeSession:
    def __init__(self, antwort):
        self.antwort = antwort

    def get(self, url, **kw):
        return self.antwort


def _transport(monkeypatch, antwort):
    import dokument_abruf
    monkeypatch.setattr(dokument_abruf, "_session", lambda bucket: _FakeSession(antwort))


def test_download_laedt_zu_grosses_pdf_gar_nicht(monkeypatch):
    antwort = _FakeAntwort(46_305_445)
    _transport(monkeypatch, antwort)
    assert ocr_backfill._download("http://x/karte.pdf") is ocr_backfill.ZU_GROSS
    assert antwort.gelesen is False


def test_download_laedt_pdf_unter_der_grenze(monkeypatch):
    _transport(monkeypatch, _FakeAntwort(1_000_000))
    assert ocr_backfill._download("http://x/scan.pdf") == b"%PDF"


def test_download_ohne_laengenangabe_prueft_die_gelesene_groesse(monkeypatch):
    _transport(monkeypatch, _FakeAntwort(None, b"x" * 50_000_000))
    assert ocr_backfill._download("http://x/karte.pdf") is ocr_backfill.ZU_GROSS


def test_zu_gross_bleibt_aus_der_blank_liste():
    # ocr-blank.json ist für die Kurzzusammenfassung der Beleg „Deckblatt ohne
    # Text"; eine zu große Karte ist das Gegenteil und darf ihn nicht auslösen.
    results = [("a/text/karte.txt", "http://x/karte.pdf", "zu_gross")]
    assert ocr_backfill._update_blank_counts({}, results) == {}


def test_zu_gross_liste_nimmt_auf_und_gibt_frei():
    alt = {"a/text/karte.txt": "2026-08-01", "b/text/plan.txt": "2026-08-01"}
    results = [("c/text/neu.txt", "u", "zu_gross"),
               ("a/text/karte.txt", "u", "zu_gross"),   # erneut bestätigt
               ("b/text/plan.txt", "u", "ocr")]         # an der Quelle ersetzt
    assert ocr_backfill._update_zu_gross(alt, results, heute="2026-09-24") == {
        "a/text/karte.txt": "2026-09-24", "c/text/neu.txt": "2026-09-24"}


def test_zu_gross_wird_nach_30_tagen_erneut_geprueft():
    # Ein an der Quelle ersetztes, kleineres PDF bleibt nicht für immer draußen;
    # der erneute Blick kostet nur den Kopf der Antwort.
    liste = {"a/text/alt.txt": "2026-08-24", "b/text/frisch.txt": "2026-08-26"}
    assert ocr_backfill._zu_gross_skip(liste, heute="2026-09-24") == {"b/text/frisch.txt"}


def test_zu_gross_zaehlt_nicht_fuer_den_deadman():
    # Nichts davon hat Document AI erreicht: weder Lebenszeichen noch Ausfall.
    # Bleibt sonst nichts übrig, beweist erst die Kanarie, dass Document AI lebt.
    nur_gross = [("a/text/karte.txt", "u", "zu_gross")]
    assert ocr_backfill._braucht_kanarie(nur_gross, set(), set()) is True
    assert ocr_backfill._gesund(nur_gross, set(), kanarie_ok=True) is True
    assert ocr_backfill._gesund(nur_gross, set(), kanarie_ok=False) is False
    assert ocr_backfill._gesund(nur_gross + [("b/text/scan.txt", "u", "ocr")], set()) is True
    assert ocr_backfill._gesund([("a/text/karte.txt", "u", "zu_gross"),
                                 ("b/text/scan.txt", "u", "ocr_error")], set()) is False
