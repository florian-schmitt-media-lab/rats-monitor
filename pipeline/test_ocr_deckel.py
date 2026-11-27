"""Tests für den Per-Lauf-Deckel des OCR-Jobs.

Warum: `ocr_backfill` schickte bisher ALLE offenen Bild-Scans durch den
ThreadPool. Der Job hat 900 s Task-Timeout; ein Schwall frischer Scans (der
Archiv-Backfill einer Stadt erzeugt grob 300) sprengt ihn, der Job wird gekillt,
`hc.ping_success("ocr")` bleibt aus — und der Deadman alarmiert für einen
Zustand, den der nächste Stundenlauf ohnehin weiter abtrüge.

Reine Funktion; der ThreadPool und Document AI bleiben ungetestet (Konvention).
"""
import ocr_backfill as O


def test_der_deckel_nimmt_die_ersten_n():
    assert O._gedeckelt(list("abcdef"), 3) == ["a", "b", "c"]


def test_ohne_deckel_laeuft_alles():
    """0 (bzw. None) heißt ungedeckelt — das ist der Modus für einen bewussten
    Einmal-Lauf, bei dem jemand zusieht."""
    assert O._gedeckelt(list("abcdef"), 0) == list("abcdef")
    assert O._gedeckelt(list("abcdef"), None) == list("abcdef")


def test_ein_negativer_deckel_schneidet_nicht_vom_ende_ab():
    """`pending[:-1]` liesse still den letzten Scan liegen — ein Tippfehler in
    der Env-Var darf nicht in einem stillen Datenverlust enden."""
    assert O._gedeckelt(list("abcdef"), -1) == list("abcdef")


def test_weniger_arbeit_als_der_deckel_bleibt_unveraendert():
    assert O._gedeckelt(["a"], 150) == ["a"]


def test_ein_gedeckelter_lauf_mit_antworten_gilt_als_gesund():
    """Der Deadman darf am Deckel nicht anschlagen: der Rest ist nicht verloren,
    er wandert in den nächsten Stundenlauf."""
    assert O._run_healthy(150, {"ocr": 140, "blank": 10}) is True


def test_arbeit_ohne_eine_einzige_antwort_bleibt_ungesund():
    """Die eigentliche Deadman-Frage (systematischer Doc-AI-Ausfall) darf der
    Deckel nicht verdecken."""
    assert O._run_healthy(150, {"download_failed": 150}) is False


# ---------------------------------------------------------------------------
# Alters-Bremse: das Archiv wird NICHT per Document AI erschlossen
# ---------------------------------------------------------------------------
"""Warum es die Bremse gibt (Florians Entscheidung, 2026-08-26):

Document AI kostet je Seite. Für den laufenden Betrieb ist das richtig
investiert — ein frisch eingegangenes gescanntes Protokoll soll durchsuchbar
sein. Für einen Archiv-Backfill (ab 2021-06-01, grob 300 Bild-Scans
≈ 10 €) ist es das nicht: das Archiv ist Recherche-Material, und ein Scan von
2022 rechtfertigt die Seitenkosten nicht.

Ohne Bremse wäre das keine Entscheidung, sondern ein Automatismus: der
stündliche OCR-Job zieht JEDES leere Sidecar, das der Volltext-Bau erzeugt —
er hätte die Archiv-Scans nach dem Backfill von selbst und still abgearbeitet.
"""


def _datum_map():
    return {"oparla/text/a.txt": "2026-08-01",     # frisch
            "oparla/text/b.txt": "2022-03-04",     # Archiv
            "oparla/text/c.txt": None}             # Datum unbekannt


def test_ohne_grenze_bleibt_alles_im_topf():
    """Default: die Bremse ist AUS. Sie ändert am laufenden Betrieb nichts,
    solange niemand sie ausdrücklich setzt."""
    keys = list(_datum_map())
    assert O._ab_datum(keys, _datum_map(), 0, heute="2026-08-26") == keys


def test_archiv_dokumente_fallen_raus():
    behalten = O._ab_datum(list(_datum_map()), _datum_map(), 500, heute="2026-08-26")
    assert "oparla/text/b.txt" not in behalten


def test_frische_dokumente_bleiben_drin():
    behalten = O._ab_datum(list(_datum_map()), _datum_map(), 500, heute="2026-08-26")
    assert "oparla/text/a.txt" in behalten


def test_ohne_bekanntes_datum_wird_ge_ocr_t():
    """Ein fehlendes Datum ist KEIN Beleg für „alt". Andersherum entschieden
    hiesse: eine Lücke in der Anreicherung nimmt ein frisches Dokument still
    aus der Volltextsuche — teurer Fehler in die falsche Richtung."""
    behalten = O._ab_datum(list(_datum_map()), _datum_map(), 500, heute="2026-08-26")
    assert "oparla/text/c.txt" in behalten


def test_die_grenze_zaehlt_ab_heute_und_ist_rollierend():
    """Kein festes Stichdatum: das müsste jemand pflegen, und es veraltet still."""
    karte = {"k": "2025-06-19"}                     # ältestes Vorlagendatum im Bestand
    assert O._ab_datum(["k"], karte, 500, heute="2026-08-26") == ["k"]
    assert O._ab_datum(["k"], karte, 400, heute="2026-08-26") == []


def test_ein_unlesbares_datum_wird_nicht_als_alt_gelesen():
    assert O._ab_datum(["k"], {"k": "kaputt"}, 500, heute="2026-08-26") == ["k"]
