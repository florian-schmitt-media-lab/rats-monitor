"""Tests für die reinen PDF-Text-Helfer (pdftext.py).

Verhalten, nicht Implementierung: die reinen Kernfunktionen werden über ihre
öffentliche Schnittstelle geprüft (Brauchbarkeits-Schwelle, Whitespace-Kollaps,
Silbentrennungs-Zusammenführung, Umlaut-Erhalt). Kein Netzwerk, kein PDF nötig.
"""
import time

import pdftext


# --- is_usable ------------------------------------------------------------

def test_is_usable_zaehlt_nur_nicht_whitespace_zeichen():
    # Genau 200 Nicht-Whitespace-Zeichen (Default-Schwelle) -> brauchbar
    assert pdftext.is_usable("a" * 200) is True
    # 199 -> nicht brauchbar
    assert pdftext.is_usable("a" * 199) is False


def test_is_usable_ignoriert_whitespace_beim_zaehlen():
    # Viel Whitespace, aber zu wenig echter Text -> nicht brauchbar
    text = ("wort " * 40)  # 40*4 = 160 Nicht-Whitespace-Zeichen
    assert pdftext.is_usable(text) is False


def test_is_usable_leer_und_none_sind_nicht_brauchbar():
    assert pdftext.is_usable("") is False
    assert pdftext.is_usable("   \n\t  ") is False
    assert pdftext.is_usable(None) is False


def test_is_usable_respektiert_min_chars_parameter():
    assert pdftext.is_usable("a" * 10, min_chars=10) is True
    assert pdftext.is_usable("a" * 9, min_chars=10) is False


# --- normalize_text -------------------------------------------------------

def test_normalize_kollabiert_whitespace():
    assert pdftext.normalize_text("a   b\t\tc") == "a b c"


def test_normalize_kollabiert_zeilenumbrueche_zu_einem_leerzeichen():
    assert pdftext.normalize_text("zeile eins\nzeile zwei") == "zeile eins zeile zwei"
    assert pdftext.normalize_text("a\n\n\nb") == "a b"


def test_normalize_verbindet_silbentrennung_am_zeilenende():
    # 'wort-\nfortsetzung' -> 'wortfortsetzung'
    assert pdftext.normalize_text("wort-\nfortsetzung") == "wortfortsetzung"
    assert pdftext.normalize_text("Klima-\nschutz ist wichtig") == "Klimaschutz ist wichtig"


def test_normalize_verbindet_silbentrennung_mit_whitespace_vor_umbruch():
    # Auch mit Leerzeichen zwischen Bindestrich und Umbruch
    assert pdftext.normalize_text("Verwal-  \n  tung") == "Verwaltung"


def test_normalize_laesst_echten_bindestrich_ohne_umbruch_stehen():
    # Bindestrich mitten in der Zeile ist keine Silbentrennung
    assert pdftext.normalize_text("B-Plan Nr. 42") == "B-Plan Nr. 42"
    # Bindestrich mit folgendem Leerzeichen (kein Umbruch) bleibt
    assert pdftext.normalize_text("Grüne- SPD") == "Grüne- SPD"


def test_normalize_erhaelt_umlaute_und_scharfes_s():
    assert pdftext.normalize_text("Grünflächen für Straßen") == "Grünflächen für Straßen"
    assert pdftext.normalize_text("Möhre\nÜbung äöü") == "Möhre Übung äöü"


def test_normalize_trimmt_raender():
    assert pdftext.normalize_text("  hallo welt  ") == "hallo welt"


def test_normalize_leer_und_none():
    assert pdftext.normalize_text("") == ""
    assert pdftext.normalize_text(None) == ""


# --- extract_text (leichter Smoke-Test) -----------------------------------

def test_extract_text_wirft_nie_bei_muell_bytes():
    # Kein gültiges PDF -> "" statt Exception
    assert pdftext.extract_text(b"das ist kein pdf") == ""
    assert pdftext.extract_text(b"") == ""


def _pdf_mit_seiten(n: int) -> bytes:
    """Echtes n-seitiges Text-PDF; Seite i trägt den Marker 'SEITENMARKER-i'."""
    import fitz
    doc = fitz.open()
    for i in range(1, n + 1):
        page = doc.new_page()
        page.insert_text((72, 100), f"SEITENMARKER-{i}")
    data = doc.tobytes()
    doc.close()
    return data


def test_extract_text_liest_per_default_weit_ueber_15_seiten_hinaus():
    # Langes Text-PDF: Seite 40 muss mit den Defaults noch im Text landen.
    # (Vorher endete die Extraktion bei Seite 15 -> lange Vorlagen waren im
    # Volltext nur zum vorderen Teil durchsuchbar.)
    pdf = _pdf_mit_seiten(40)
    text = pdftext.extract_text(pdf, timeout=120)
    assert "SEITENMARKER-1" in text
    assert "SEITENMARKER-40" in text


def test_maxpages_default_gilt_auch_im_kindprozess():
    # Der Seitendeckel steht an zwei Stellen: Signatur-Default und Fallback im
    # Kindprozess-Code (falls argv[1] fehlt). Laufen die auseinander, extrahiert
    # ein Direktaufruf ohne maxpages still weniger Seiten als erwartet.
    import inspect
    import re

    sig_default = inspect.signature(pdftext.extract_text).parameters["maxpages"].default
    m = re.search(r"else (\d+)\s*$", pdftext._EXTRACT_CODE, re.MULTILINE)
    assert m, "Fallback-Default im Kindprozess-Code nicht auffindbar"
    assert int(m.group(1)) == sig_default


def test_extract_text_respektiert_maxpages_grenze():
    pdf = _pdf_mit_seiten(40)
    text = pdftext.extract_text(pdf, maxpages=3, timeout=120)
    assert "SEITENMARKER-3" in text
    assert "SEITENMARKER-4" not in text


# --- _run_python_subprocess (Prozess-isolierter Hang-Schutz) --------------
# Getestet mit winzigen `python -c`-Skripten, ohne echtes haengendes/kaputtes
# PDF. Kern: ein Haenger wird per Timeout GEKILLT (nicht ausgewartet); stdin
# wird an den Kindprozess durchgereicht; Nicht-Null-Exit -> "".

def test_subprocess_killt_haenger_schnell():
    # sleep(5) mit 0.5s-Timeout -> "" (gekillt), deutlich VOR den 5s.
    start = time.monotonic()
    result = pdftext._run_python_subprocess("import time; time.sleep(5)", b"", timeout=0.5)
    elapsed = time.monotonic() - start
    assert result == ""
    assert elapsed < 4.0  # grosszuegige Marge ueber Start-Overhead, aber << 5s


def test_subprocess_liefert_stdout_bei_erfolg():
    out = pdftext._run_python_subprocess(
        "import sys; sys.stdout.write('hallo welt')", b"", timeout=10)
    assert out == "hallo welt"


def test_subprocess_reicht_stdin_durch():
    out = pdftext._run_python_subprocess(
        "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())", b"echo123", timeout=10)
    assert out == "echo123"


def test_subprocess_leer_bei_nichtnull_exit():
    # Kindprozess wirft -> Nicht-Null-Exit, stdout leer -> "" (keine Exception)
    assert pdftext._run_python_subprocess("raise ValueError('x')", b"", timeout=10) == ""
