"""Tests für die OParl-Stammdaten-Persistenz (Musterstadt): aus geparsten OParl-
Personen (adapter_oparl.person_to_records) werden Gremien, Personen und DATIERTE
Mitgliedschaften geschrieben. Reine DB-Logik gegen synthetische Personen, kein
Netz."""

import adapter_oparl as O
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


# ---------------------------------------------------------------------------
# Foto-Anreicherung über den ALLRIS-Publickiosk (KP020): OParl traegt keine
# Fotos, die Kiosk-Personenseite (person["detail_url"]) aber schon.
# ---------------------------------------------------------------------------


def test_parse_kiosk_person_email_via_mailto_or_label():
    html = """<dl class='text4 personDetails'><dt><span>E-Mail</span></dt>
               <dd><a href='mailto:rat@x.de'>rat@x.de</a></dd></dl>
               <dl class='text4 personDetails'><dt><span>Tel. dienstlich</span></dt>
               <dd><span>0000 000000</span></dd></dl>"""
    det = O.parse_kiosk_person(html, "https://x/KP020?KPLFDNR=1")
    assert det["email"] == "rat@x.de"
    assert det["telefon"] == "0000 000000" and det["mobil"] is None
