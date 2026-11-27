"""Tests für die Fehler-Quarantäne des OCR-Backfills (ocr_backfill.py).

Anlass: vier PDFs, die Document AI jede Stunde mit `InvalidArgument` ablehnte,
hielten den Deadman-Ping vier Wochen lang an (26 Fehlalarme). Ein Key, der
QUARANTAENE_AB Läufe in Folge dokument-spezifisch scheitert, zählt nicht mehr
für die Gesundheitsentscheidung.

Die Gegenrichtung ist genauso hart: ein echter Ausfall darf die Quarantäne nie
füllen, sonst käme der Ping nach drei Stunden still zurück. Drei Riegel:
nur InvalidArgument zählt, nur bei Lebenszeichen (echte Antwort oder
Kanarien-PDF), und höchstens QUARANTAENE_MAX_ABGELEHNT_JE_LAUF frische
Ablehnungen je Lauf. Die Ende-zu-Ende-Tests unten fahren main() über mehrere
Läufe mit Fakes und zählen die Pings.
"""
import ocr_backfill as ob

HEUTE = "2026-09-23"
A, B, C, D = (f"musterort/text/{x}.txt" for x in "abcd")
VIER = [A, B, C, D]


def _fehler(keys):
    return [(k, "u", "ocr_error") for k in keys]


# --- reine Helfer --------------------------------------------------------------

def test_zaehler_grenze_zwei_nein_drei_ja():
    errs = {}
    for lauf in range(1, 4):
        errs = ob._update_error_counts(errs, _fehler([A]), {A}, ob._quarantaene(errs),
                                       heute=HEUTE, docai_lebt=True)
        assert (A in ob._quarantaene(errs)) is (lauf >= ob.QUARANTAENE_AB)


def test_retry_in_quarantaene_zaehlt_nicht_hoch():
    errs = {A: {"fehler": 3, "zuletzt": "2026-09-10"}}
    out = ob._update_error_counts(errs, _fehler([A]), {A}, {A}, heute=HEUTE, docai_lebt=True)
    assert out == {A: {"fehler": 3, "zuletzt": HEUTE}}


def test_ohne_lebenszeichen_zaehlt_ablehnung_nicht():
    # Punkt 1: InvalidArgument für alles, Kanarie tot -> nichts zählt.
    out = ob._update_error_counts({}, _fehler(VIER), set(VIER), set(), heute=HEUTE,
                                  docai_lebt=False)
    assert out == {}


def test_infrastrukturfehler_zaehlt_auch_neben_antworten_nicht():
    # Punkt 3: Timeout/5xx/Quota (nicht in `abgelehnt`) zählt nie, auch wenn
    # ein anderes Dokument im selben Lauf erkannt wurde.
    res = _fehler([A]) + [(B, "u", "ocr")]
    assert ob._update_error_counts({}, res, set(), set(), heute=HEUTE, docai_lebt=True) == {}


def test_download_fehler_und_mapping_lassen_zaehler_stehen():
    errs = {A: {"fehler": 2, "zuletzt": "2026-09-20"}}
    res = [(A, "u", "download_failed"), (B, None, "kein_url_mapping")]
    assert ob._update_error_counts(errs, res, set(), set(), heute=HEUTE,
                                   docai_lebt=True) == errs


def test_welle_von_ablehnungen_zaehlt_nicht():
    viele = [f"x/text/{i}.txt" for i in range(ob.QUARANTAENE_MAX_ABGELEHNT_JE_LAUF + 1)]
    res = _fehler(viele) + [(A, "u", "ocr")]
    assert ob._abgelehnt_welle(res, set(viele), set())
    assert ob._update_error_counts({}, res, set(viele), set(), heute=HEUTE,
                                   docai_lebt=True) == {}


def test_antwort_bricht_die_serie():
    errs = {A: {"fehler": 2, "zuletzt": HEUTE}, B: {"fehler": 5, "zuletzt": HEUTE}}
    res = [(A, "u", "ocr"), (B, "u", "blank")]
    assert ob._update_error_counts(errs, res, set(), {B}, heute=HEUTE, docai_lebt=True) == {}


def test_braucht_kanarie():
    assert ob._braucht_kanarie(_fehler([A]), {A}, set()) is True          # frisch abgelehnt, keine Antwort
    assert ob._braucht_kanarie(_fehler([A]) + [(B, "u", "ocr")], {A}, set()) is False
    assert ob._braucht_kanarie([], set(), {A}) is True                    # alles in Quarantäne
    assert ob._braucht_kanarie([], set(), set()) is False                 # echter ruhiger Tag
    assert ob._braucht_kanarie([(A, "u", "download_failed")], set(), set()) is False


def test_gesund_randfall_alles_in_quarantaene_braucht_kanarie():
    # Punkt 2: nichts Relevantes offen, aber Quarantäne vorhanden.
    assert ob._gesund([], {A}, kanarie_ok=True) is True
    assert ob._gesund([], {A}, kanarie_ok=False) is False
    assert ob._gesund([], {A}, kanarie_ok=None) is False
    assert ob._gesund([], set()) is True  # echter ruhiger Tag bleibt gesund


def test_gesund_quarantaene_zaehlt_nicht():
    assert ob._gesund([(A, "u", "ocr_error"), (B, "u", "ocr")], {A}) is True
    assert ob._gesund([(A, "u", "ocr_error"), (B, "u", "ocr_error")], {A}) is False


def test_retry_faellig_nach_sieben_tagen():
    errs = {A: {"fehler": 3, "zuletzt": "2026-09-16"},
            B: {"fehler": 3, "zuletzt": "2026-09-17"},
            C: {"fehler": 3, "zuletzt": None}}
    assert ob._retry_faellig(errs, ob._quarantaene(errs), heute=HEUTE) == {A, C}


def test_parse_error_doc_robust():
    assert ob._parse_error_doc(None) == {}
    assert ob._parse_error_doc(["alt"]) == {}
    assert ob._parse_error_doc({"keys": {A: {"fehler": "x"}, B: "kaputt",
                                         C: {"fehler": 2, "zuletzt": HEUTE}}}) == {
        C: {"fehler": 2, "zuletzt": HEUTE}}


def test_kanarien_pdf_traegt_den_text():
    import fitz
    with fitz.open(stream=ob._kanarien_pdf(), filetype="pdf") as doc:
        assert doc.page_count == 1
        assert ob.KANARIEN_TEXT in doc[0].get_text()


# --- main() Ende-zu-Ende mit Fakes (kein Netz, kein GCS, kein Document AI) -----

class InvalidArgument(Exception):
    """Gleicher Klassenname wie google.api_core.exceptions.InvalidArgument."""


class Unavailable(Exception):
    pass


KANARIE = b"KANARIE"


def _main_lauf(monkeypatch, store, pings, *, doc_fehler=InvalidArgument,
               kanarie_fehler=None, download_ok=True, pending=tuple(VIER), ok=(),
               leer=(), kanarie_leer=False):
    """Ein main()-Lauf. `pending` scheitern mit `doc_fehler`, `ok` werden erkannt.
    Kanarie: antwortet mit Text, außer `kanarie_fehler` ist gesetzt."""
    alle = list(pending) + list(ok) + list(leer)
    monkeypatch.setattr(ob.s3util, "get_client", lambda: object())
    monkeypatch.setattr(ob, "_load_explorer", lambda: [{"slug": "musterort"}])
    monkeypatch.setattr(ob, "_text_key_to_url", lambda recs: {k: f"https://x/{k}" for k in alle})
    monkeypatch.setattr(ob, "_session_text_key_to_url", lambda s3, slugs: {})
    monkeypatch.setattr(ob, "_empty_sidecar_keys", lambda s3, slugs: list(alle))
    monkeypatch.setattr(ob.s3util, "get_json", lambda s3, key, default=None: store.get(key, default))
    monkeypatch.setattr(ob.s3util, "put_bytes",
                        lambda s3, key, data, **kw: store.__setitem__(
                            key, ob.json.loads(data) if key.endswith(".json") else data))

    def cas(s3, key, mutator, *, default=None, **kw):
        neu = mutator(store.get(key, default))
        if neu is not None:
            store[key] = neu
        return neu
    monkeypatch.setattr(ob.s3util, "cas_update", cas)
    monkeypatch.setattr(ob.docai_ocr, "get_processor", lambda: (None, "proc"))
    monkeypatch.setattr(ob, "_download",
                        lambda url: url.encode() if download_ok else None)
    monkeypatch.setattr(ob, "_kanarien_pdf", lambda: KANARIE)
    aufrufe = store.setdefault("_ocr_aufrufe", [])

    def ocr(pdf, client, proc):
        aufrufe.append(pdf)
        if pdf == KANARIE:
            if kanarie_fehler:
                raise kanarie_fehler("tot")
            return "" if kanarie_leer else "Ratsmonitor Lebenszeichen"
        if any(pdf.endswith(k.encode()) for k in leer):
            return ""
        if any(pdf.endswith(k.encode()) for k in ok):
            return "Beschlussvorlage " * 50
        raise doc_fehler("Request contains an invalid argument.")
    monkeypatch.setattr(ob.docai_ocr, "ocr_pdf", ocr)
    monkeypatch.setattr(ob.pdftext, "is_usable", lambda t: bool(t and t.strip()))
    monkeypatch.setattr(ob.hc, "ping_success", lambda name: pings.append(name))
    monkeypatch.setattr("sys.argv", ["ocr_backfill.py", "--max-alter-tage", "0", "--workers", "2"])
    ob.main()


def test_main_der_heutige_fall_pingt_ab_lauf_vier(monkeypatch, capsys):
    store, pings = {}, []
    for lauf in range(1, 4):
        _main_lauf(monkeypatch, store, pings)
        assert pings == [], f"Lauf {lauf} darf nicht pingen"
    assert "NEU in Quarantäne" in capsys.readouterr().out
    assert ob._quarantaene(ob._parse_error_doc(store[ob.FEHLER_KEYS_KEY])) == set(VIER)
    store["_ocr_aufrufe"].clear()
    _main_lauf(monkeypatch, store, pings)
    out = capsys.readouterr().out
    assert pings == ["ocr"]
    assert "Quarantäne (4 Dokumente" in out
    assert store["_ocr_aufrufe"] == [KANARIE]  # nur die Kanarie, keine kaputten PDFs


def test_main_totalausfall_als_invalidargument_pingt_nie(monkeypatch):
    # Punkt 1: Processor/Code kaputt, Document AI lehnt ALLES ab, auch die Kanarie.
    store, pings = {}, []
    for _ in range(6):
        _main_lauf(monkeypatch, store, pings, kanarie_fehler=InvalidArgument)
    assert pings == []
    assert ob._parse_error_doc(store.get(ob.FEHLER_KEYS_KEY)) == {}


def test_main_totalausfall_unavailable_pingt_nie(monkeypatch):
    # Punkt 3: 5xx/Quota/Auth zählen nie, auch nicht über viele Läufe.
    store, pings = {}, []
    for _ in range(6):
        _main_lauf(monkeypatch, store, pings, doc_fehler=Unavailable, kanarie_fehler=Unavailable)
    assert pings == []
    assert ob._parse_error_doc(store.get(ob.FEHLER_KEYS_KEY)) == {}


def test_main_download_ausfall_pingt_nie(monkeypatch):
    # Punkt 3: Datenbucket weg -> download_failed zählt nicht und rechnet nichts schön.
    store, pings = {}, []
    for _ in range(6):
        _main_lauf(monkeypatch, store, pings, download_ok=False)
    assert pings == []
    assert ob._parse_error_doc(store.get(ob.FEHLER_KEYS_KEY)) == {}


def test_main_ausfall_nach_quarantaene_pingt_nicht(monkeypatch, capsys):
    # Punkt 2: vier Altlasten in Quarantäne, sonst nichts offen. Fällt Document
    # AI jetzt aus, darf der scheinbar ruhige Lauf nicht pingen.
    store = {ob.FEHLER_KEYS_KEY: {"keys": {k: {"fehler": 3, "zuletzt": HEUTE} for k in VIER}}}
    pings = []
    for _ in range(4):
        _main_lauf(monkeypatch, store, pings, kanarie_fehler=Unavailable)
    assert pings == []
    assert "alles Offene steht in Quarantäne" in capsys.readouterr().out


def test_main_neue_dokumente_scheitern_trotz_quarantaene(monkeypatch):
    # Totalausfall für alles NEUE bleibt sichtbar, auch neben Altlasten in Quarantäne.
    store = {ob.FEHLER_KEYS_KEY: {"keys": {A: {"fehler": 3, "zuletzt": HEUTE}}}}
    pings = []
    for _ in range(4):
        _main_lauf(monkeypatch, store, pings, doc_fehler=Unavailable,
                   kanarie_fehler=Unavailable)
    assert pings == []


def test_main_kaputtes_pdf_neben_erfolg_braucht_keine_kanarie(monkeypatch):
    store, pings = {}, []
    _main_lauf(monkeypatch, store, pings, pending=(A,), ok=(B,))
    assert pings == ["ocr"]
    assert KANARIE not in store["_ocr_aufrufe"]
    assert ob._parse_error_doc(store[ob.FEHLER_KEYS_KEY])[A]["fehler"] == 1


def test_grund_wird_am_eintrag_gemerkt():
    out = ob._update_error_counts({}, _fehler([A]), {A}, set(), heute=HEUTE, docai_lebt=True,
                                  gruende={A: "PDF document could not be opened"})
    assert out[A]["grund"] == "PDF document could not be opened"
    assert ob._parse_error_doc({"keys": out}) == out


def test_main_cas_fehler_kostet_die_provenance_nicht(monkeypatch, capsys):
    # Review-Befund: wirft cas_update, muss ocr-docs.json trotzdem geschrieben sein.
    store, pings = {}, []

    def kaputt(*a, **kw):
        raise RuntimeError("zu viele Konflikte")
    _main_lauf(monkeypatch, store, pings, pending=(A,), ok=(B,))
    del store[ob.OCR_DOCS_KEY]
    monkeypatch.setattr(ob.s3util, "cas_update", kaputt)
    ob.main()  # zweiter Lauf, übrige Fakes aus dem ersten bleiben aktiv
    assert ob.OCR_DOCS_KEY in store
    assert "nicht geschrieben" in capsys.readouterr().out


# --- Review 2026-09-24 ---------------------------------------------------------

def test_antwort_auf_quarantaene_key_ist_ein_lebenszeichen():
    # Retry-Tag: nur fällige Quarantäne-Keys offen, einer heilt. Document AI hat
    # geantwortet, also braucht es keine Kanarie und der Lauf ist gesund.
    results = [(A, "u", "ocr"), (B, "u", "ocr_error")]
    assert ob._braucht_kanarie(results, set(), {A, B}) is False
    assert ob._gesund(results, {A, B}) is True


def test_lauter_blanks_ohne_einen_text_brauchen_die_kanarie():
    # Käme `text` systematisch leer zurück (Feldmaske, Processor-Wechsel), wäre
    # jedes Dokument `blank`, der Lauf grün, und nach zwei Rechecks stünde der
    # ganze Bestand permanent auf der Skip-Liste.
    blanks = [(f"x/text/{i}.txt", "u", "blank") for i in range(ob.ALLE_BLANK_AB)]
    assert ob._braucht_kanarie(blanks, set(), set()) is True
    assert ob._gesund(blanks, set(), kanarie_ok=False) is False
    assert ob._gesund(blanks, set(), kanarie_ok=True) is True
    wenige = blanks[:ob.ALLE_BLANK_AB - 1]
    assert ob._braucht_kanarie(wenige, set(), set()) is False
    assert ob._gesund(wenige, set()) is True
    gemischt = blanks + [("y/text/1.txt", "u", "ocr")]
    assert ob._braucht_kanarie(gemischt, set(), set()) is False


def test_main_leerer_text_fuer_alles_setzt_nichts_auf_die_skip_liste(monkeypatch):
    # Käme `document.text` systematisch leer (Feldmaske, Processor-Wechsel), wäre
    # jedes Dokument `blank`. Ohne Lebenszeichen der Kanarie dürfen diese Blanks
    # nicht zählen, sonst stünde der Bestand nach zwei Rechecks permanent draußen.
    store, pings = {}, []
    leer = [f"x/text/{i}.txt" for i in range(ob.ALLE_BLANK_AB)]
    for _ in range(3):
        _main_lauf(monkeypatch, store, pings, pending=(), leer=leer, kanarie_leer=True)
        blank = store.get(ob.BLANK_KEYS_KEY) or {}
        store[ob.BLANK_KEYS_KEY] = {**blank, "last_recheck": None}  # jeder Lauf ein Recheck
    assert pings == []
    assert (store.get(ob.BLANK_KEYS_KEY) or {}).get("keys", {}) == {}


def test_main_echte_blanks_mit_lebender_kanarie_zaehlen(monkeypatch):
    store, pings = {}, []
    leer = [f"x/text/{i}.txt" for i in range(ob.ALLE_BLANK_AB)]
    _main_lauf(monkeypatch, store, pings, pending=(), leer=leer)
    assert pings == ["ocr"]
    assert set(store[ob.BLANK_KEYS_KEY]["keys"]) == set(leer)
