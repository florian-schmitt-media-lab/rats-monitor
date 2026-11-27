"""Welche RIS führen gar keine Fraktionen?

Amt Probeland und Amt Beispielmarsch (regisafe) haben keinen Abschnitt „Fraktionen“ an
der Person, `/fraktionen` ist leer, die Suche kennt keine Fraktion. Ohne
Kennzeichnung stünden alle Ratsmitglieder „ohne Fraktion“ da, als
Tatsachenbehauptung (CLAUDE.md: lieber schweigen als raten).
"""
import pytest

import adapter_allrisnet
import adapter_regisafe
from scrape_stammdaten import weist_fraktionen_aus
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die regisafe-Portale sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, adapter_regisafe, adapter_allrisnet)


@pytest.mark.parametrize("slug, erwartet", [
    ("regisafed", False), ("regisafec", False), ("hilter", False),
    ("regisafeb", True), ("melle", True), ("allrisnetc", True),
])
def test_weist_fraktionen_aus(slug, erwartet):
    assert weist_fraktionen_aus(slug) is erwartet
