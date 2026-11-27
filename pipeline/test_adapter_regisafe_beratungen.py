"""Tests für die Beratungsfolge des regisafe-Adapters (Musterstadt).

Das regisafe-Portal hat keine Vorlagen-Detailseite; die Beratungsfolge steht
NUR auf Seite 1 des Vorlagen-PDFs (Tabellenkopf "Beratungsfolge | Zur |
Sitzungsart | Sitzungsdatum TOP"). Die Tests arbeiten auf synthetischem
Seitentext. Kein Netz.
"""

import adapter_regisafe as R


# ---------------------------------------------------------------------------
# Slice 4: nicht jedes Vorlagen-PDF trägt den Block
# ---------------------------------------------------------------------------


def test_kaputtes_pdf_wirft_nicht():
    """Die Beratungsfolge ist Beiwerk: ein unlesbares PDF darf die Erfassung der
    Vorlage nicht kippen."""
    assert R.parse_beratungsfolge_pdf(b"kein PDF") == []


# ---------------------------------------------------------------------------
# Slice 7: Station ohne Termin — kommt in den 69 Bestands-PDFs nicht vor, ist
# im Schema aber vorgesehen (store.py: sitzungsdatum nullable). Deshalb gegen
# den reinen Zeilen-Parser geprüft, nicht gegen ein Fixture-PDF.
# ---------------------------------------------------------------------------
_KOPF = [(73.0, "Beratungsfolge"), (268.0, "Zur"),
         (362.0, "Sitzungsart"), (442.0, "Sitzungsdatum  TOP")]


def test_station_ohne_termin_kappt_die_folgenden_nicht():
    """Eine noch unterminierte Station darf die Stationen darunter nicht
    verschlucken — sonst fehlte die Beschlussfassung des Rates still."""
    zeilen = [
        _KOPF,
        [(73.0, "Ausschuss für Ordnung und Soziales"), (268.0, "Vorberatung"),
         (362.0, "öffentlich"), (442.0, "22.09.2025"), (520.0, "4.")],
        [(73.0, "Verwaltungsausschuss"), (268.0, "Vorberatung"), (362.0, "nicht öffentlich")],
        [(73.0, "Gemeinderat"), (268.0, "Beschlussfassung"),
         (362.0, "öffentlich"), (442.0, "09.10.2025"), (520.0, "15.")],
        [(76.0, "Antrag der Fraktion — irgendein Betreff")],
    ]
    b = R._beratungsfolge_aus_zeilen(zeilen)
    assert [(s["gremium"], s["sitzungsdatum"]) for s in b] == [
        ("Ausschuss für Ordnung und Soziales", "2025-09-22"),
        ("Verwaltungsausschuss", None),
        ("Gemeinderat", "2025-10-09"),
    ]
