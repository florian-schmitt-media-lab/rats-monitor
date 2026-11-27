"""Zwischenzertifikate für Portale, die ihre Kette unvollständig ausliefern.

Ein Server muss neben seinem Blatt-Zertifikat die Zwischenstelle mitschicken.
Manche RIS-Portale tun das nicht (openssl: „unable to verify the first
certificate"). Browser und curl laden die Zwischenstelle per AIA nach,
Python/certifi nicht: jeder Abruf wirft `SSLError`, der Pass fällt ganz aus.

`ca_bundle()` legt certifi und die Zwischenstellen hier in EINE Datei, die
`scrape_vorlagen.make_session` als `verify` setzt. Die Prüfung bleibt an: eine
Zwischenstelle kettet nur zu einer Wurzel, der certifi ohnehin vertraut.
Als Python-Modul, weil das Image nur `*.py` kopiert (Dockerfile).

Im offenen Stand braucht kein eingetragenes Portal eine Zwischenstelle,
`ZWISCHENSTELLEN` ist deshalb leer. Eine neue Zwischenstelle: die AIA-URL aus
dem Blatt lesen (`openssl x509 -noout -text | grep "CA Issuers"`), laden, nach
PEM wandeln, unten mit Aussteller, Gültigkeit und Portal eintragen und
`test_zwischenzertifikate.py` erweitern.
"""
import os
import tempfile
import threading

import certifi

# PEM-Blöcke, hintereinander; je Block hier oben als Kommentar Aussteller,
# Gültigkeit, Fingerabdruck und das Portal, das ihn braucht. Derzeit keiner.
ZWISCHENSTELLEN = ""

_PFAD = None
_SPERRE = threading.Lock()


def ca_bundle() -> str:
    """Pfad einer CA-Datei aus certifi plus `ZWISCHENSTELLEN` (einmal je Prozess).

    Die Datei entsteht je Prozess neu per `mkstemp` (zufälliger Name, 0600).
    Nie eine vorgefundene Datei übernehmen: unter einem vorhersagbaren Namen in
    /tmp könnte ein fremder Prozess eigene Wurzeln unterschieben."""
    global _PFAD
    with _SPERRE:
        if _PFAD:
            return _PFAD
        with open(certifi.where(), encoding="utf-8") as f:
            inhalt = f.read().rstrip("\n") + "\n"
        if ZWISCHENSTELLEN.strip():
            inhalt += ZWISCHENSTELLEN.strip() + "\n"
        fd, pfad = tempfile.mkstemp(prefix="ratsmonitor-ca-", suffix=".pem")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(inhalt)
        _PFAD = pfad
        return pfad
