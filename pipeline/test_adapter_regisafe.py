"""Tests für den regisafe-Adapter (Musterstadt): reine Parser gegen synthetische,
gekürzte Testseiten (loadSessions-JSON, Sitzungsdetail, Personenliste/-detail).
Kein Netz."""
import json
from datetime import date

import adapter_regisafe as R


# ---------------------------------------------------------------------------
# Slice 2: Jahres-Fenster (loadSessions liefert je Jahr) — Jahreswechsel
# ---------------------------------------------------------------------------
def test_years_in_window_einzeljahr():
    assert R._years_in_window(date(2026, 3, 1), date(2026, 7, 1)) == [2026]


def test_years_in_window_ueber_jahreswechsel():
    assert R._years_in_window(date(2025, 11, 1), date(2026, 2, 1)) == [2025, 2026]
