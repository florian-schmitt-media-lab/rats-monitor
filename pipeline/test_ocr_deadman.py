"""Tests für die Deadman-Ping-Entscheidung des OCR-Backfills (ocr_backfill.py).

Der OCR-Job hatte bewusst keinen Deadman-Switch -> ein Document-AI-Ausfall
alarmierte nie (leere ocr_pending-Sidecars stapelten sich still). Jetzt pingt
er healthchecks.io analog zum Scraper: EIN Erfolgs-Ping am Ende eines GESUNDEN
Laufs, kein /fail-Ping (die 6h-Grace-Semantik ergibt sich allein aus dem
ausbleibenden Erfolgs-Ping).

Kern-Knackpunkt und Grund für die reine Funktion `_run_healthy`: Weil jeder
einzelne OCR-Fehler pro Dokument abgefangen wird (try/except), läuft der Job
auch bei einem TOTALEN Document-AI-Ausfall bis zum Ende durch -> ein naiver
Ping am Laufende würde den Ausfall grün maskieren. `_run_healthy` unterscheidet
darum: ruhiger Lauf (nichts zu tun) und Lauf mit >=1 Document-AI-Antwort =
gesund -> Ping; Arbeit vorhanden, aber KEINE einzige Antwort = systematischer
Ausfall -> KEIN Ping -> Deadman alarmiert nach Grace.
"""
import ocr_backfill


def test_ruhiger_lauf_ohne_arbeit_ist_gesund():
    # Nichts zu OCR-en (alles schon erledigt/permanent blank) -> gesunder
    # Leerlauf, muss pingen, sonst Fehlalarm an jedem ruhigen Tag.
    assert ocr_backfill._run_healthy(0, {}) is True


def test_erfolgreicher_lauf_ist_gesund():
    assert ocr_backfill._run_healthy(5, {"ocr": 5}) is True


def test_blank_zaehlt_als_docai_antwort():
    # 'blank' = Document AI hat geantwortet (nur kein nutzbarer Text) -> gesund.
    assert ocr_backfill._run_healthy(3, {"blank": 3}) is True


def test_einzelnes_kaputtes_pdf_bei_sonst_erfolg_ist_gesund():
    assert ocr_backfill._run_healthy(4, {"ocr": 3, "ocr_error": 1}) is True


def test_systematischer_docai_ausfall_ist_ungesund():
    # Arbeit vorhanden, aber keine einzige Document-AI-Antwort -> KEIN Ping.
    assert ocr_backfill._run_healthy(6, {"ocr_error": 6}) is False


def test_alle_downloads_kaputt_ist_ungesund():
    # Datenbucket unerreichbar: kein Fortschritt trotz Arbeit -> KEIN Ping.
    assert ocr_backfill._run_healthy(6, {"download_failed": 6}) is False


def test_kein_url_mapping_flaechendeckend_ist_ungesund():
    assert ocr_backfill._run_healthy(2, {"kein_url_mapping": 2}) is False
