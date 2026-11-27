"""Reine PDF-Text-Helfer für den Volltext-Index (build_fulltext_db.py).

Extrahiert die Textebene eines PDFs (pdfminer.six), prüft ob sie brauchbar ist
(genug echter Text -> kein reiner Bild-Scan) und normalisiert sie fürs FTS5-
Indexing (Whitespace-Kollaps, Silbentrennung am Zeilenende zusammenführen,
Umlaute erhalten).

Bewusst frei von Netzwerk/GCS/State: die Kernfunktionen sind rein und unit-
getestet (test_pdftext.py). extract_text wirft nie und HÄNGT NIE — ein kaputtes
oder pathologisches PDF darf den Index-Lauf weder abbrechen noch blockieren.
"""
import re
import subprocess
import sys


# --- Extraktion mit hartem Timeout ----------------------------------------
# pdfminer ist reines Python und kann an pathologischen (oft gescannten) PDFs
# CPU-gebunden minutenlang hängen. Ein Thread-Timeout griffe wegen des GIL NICHT
# (der hängende Parse gibt den GIL nicht her). Darum läuft jede Extraktion als
# frischer Python-Subprozess (`python -c ...`), der das PDF über stdin bekommt
# und den Text über stdout zurückgibt; subprocess.run(timeout=...) killt einen
# Hänger hart (SIGKILL) und reapt ihn. fork()+exec() ist fork-sicher — anders als
# ein multiprocessing-fork gibt es kein Deadlock-Risiko aus dem multithreaded
# Aufrufer (build_fulltext_db.py, ThreadPoolExecutor mit offenen GCS-Sockets).

# Seitendeckel der Extraktion. EINE Quelle für beide Stellen (Signatur-Default
# UND Fallback im Kindprozess-Code) — sonst laufen die zwei Defaults auseinander,
# sobald einer angepasst wird (test_pdftext hält sie zusätzlich gleich).
DEFAULT_MAXPAGES = 60

# Kindprozess-Code: PDF von stdin lesen, Text nach stdout. maxpages = argv[1].
_EXTRACT_CODE = (
    "import sys, io\n"
    "from pdfminer.high_level import extract_text as e\n"
    f"mp = int(sys.argv[1]) if len(sys.argv) > 1 else {DEFAULT_MAXPAGES}\n"
    "txt = e(io.BytesIO(sys.stdin.buffer.read()), maxpages=mp) or ''\n"
    "sys.stdout.buffer.write(txt.encode('utf-8', 'replace'))\n"
)


def _run_python_subprocess(code, input_bytes, timeout, extra_args=()):
    """`python -c code [extra_args]` mit input_bytes an stdin; stdout als str.

    "" bei Timeout (Prozess wird gekillt), Nicht-Null-Exit (z.B. kaputtes PDF ->
    pdfminer wirft) oder jedem anderen Fehler. Wirft nie.
    """
    try:
        r = subprocess.run(
            [sys.executable, "-c", code, *extra_args],
            input=input_bytes,
            capture_output=True,
            timeout=timeout,
        )
        return r.stdout.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - TimeoutExpired / OSError / ... -> leer
        return ""


def extract_text(pdf_bytes: bytes, maxpages: int = DEFAULT_MAXPAGES, timeout: int = 60) -> str:
    """Textebene der ersten `maxpages` Seiten. "" bei Fehler/Timeout (wirft nie).

    maxpages begrenzt Laufzeit/Speicher. 60 Seiten (vorher 15) decken die
    gemessene Länge realer Vorlagen/Protokolle praktisch vollständig ab —
    Beschlüsse und Debattenteile stehen in Protokollen oft weit hinten, mit 15
    Seiten war der hintere Teil im Volltext unsichtbar. timeout kappt
    CPU-gebundene pdfminer-Hänger (s. oben) hart ab; er MUSS mit maxpages
    mitwachsen (Aufrufer: build_fulltext_db.EXTRACT_TIMEOUT), sonst liefert ein
    langes Text-PDF "" und gilt fälschlich als Bild-Scan -> teures OCR.
    """
    if not pdf_bytes:
        return ""
    return _run_python_subprocess(_EXTRACT_CODE, pdf_bytes, timeout, extra_args=[str(maxpages)])


def is_usable(text: str, min_chars: int = 200) -> bool:
    """True, wenn der Text >= min_chars Nicht-Whitespace-Zeichen hat.

    Filtert Bild-only-Scans (OCR nötig) und quasi-leere Textebenen aus: die
    haben zwar evtl. Layout-Whitespace, aber kaum echte Zeichen.
    """
    if not text:
        return False
    non_ws = sum(1 for c in text if not c.isspace())
    return non_ws >= min_chars


# 'wort-' + optionaler Whitespace + Zeilenumbruch + optionaler Whitespace + 'fortsetzung'
# -> zu 'wortfortsetzung' zusammenziehen. Nur ein Buchstabe vor dem Bindestrich
# gilt als echte Silbentrennung (nicht z.B. 'Nr.-\n' o.ä.).
_HYPHEN_BREAK = re.compile(r"([A-Za-zÄÖÜäöüß])-[ \t]*\n[ \t]*([A-Za-zÄÖÜäöüß])")
_WHITESPACE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Fürs FTS5-Indexing aufbereiten: Silbentrennung zusammenführen, Whitespace
    kollabieren, Ränder trimmen. Umlaute/ß bleiben erhalten.

    Reihenfolge ist wichtig: erst die Silbentrennung am Zeilenende auflösen
    (braucht das \\n als Marker), DANN allen Whitespace zu einzelnen Leerzeichen
    kollabieren.
    """
    if not text:
        return ""
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _WHITESPACE.sub(" ", text)
    return text.strip()
