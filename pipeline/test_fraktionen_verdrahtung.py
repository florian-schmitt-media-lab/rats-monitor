"""Die Kennzeichnung „RIS fuehrt keine Fraktionen" muss beim Aufrufer ankommen.

Der Kern (`s3gremien`, `s3personen`) nimmt einen Resolver entgegen und kennt
bewusst keinen Adapter. Ohne diese Verdrahtung waere das Flag gebaut, getestet
und wirkungslos — genau der Fehler, der beim Bohmte-Fix schon einmal drohte.

Ein Dispatcher je Kommune, aus den Adapter-Registries gebaut: Session-Slugs
fragen `adapter_session`, alle uebrigen RIS-Familien fuehren Fraktionen (bisher
nicht belegt, dass eine andere Kommune die Angabe gar nicht fuehrt).
"""
import adapter_session
import scrape_stammdaten
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Die Portale dieser Tests sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, adapter_session)


def test_hilter_fuehrt_keine_fraktionen():
    assert scrape_stammdaten.weist_fraktionen_aus("hilter") is False


def test_uebrige_session_kommunen_fuehren_fraktionen():
    # Bohmte gehoert ausdruecklich dazu: dort steht die Fraktion in den
    # Gruppen-Ueberschriften statt in der Spalte. Gefuehrt wird sie also.
    for slug in ("melle", "bohmte", "badessen", "sessiona"):
        assert scrape_stammdaten.weist_fraktionen_aus(slug) is True


def test_andere_ris_familien_und_unbekannte_slugs_fuehren_fraktionen():
    for slug in ("oparla", "lindental", "lkos", "regisafea", "gibtsnicht"):
        assert scrape_stammdaten.weist_fraktionen_aus(slug) is True


def test_dispatcher_deckt_alle_session_kommunen_ab():
    # Waechter: Wer der Registry eine Kommune mit fraktionen_im_ris: False
    # hinzufuegt, bekommt sie hier automatisch mitgetragen.
    ohne = [s for s in adapter_session.CITIES if not adapter_session.weist_fraktionen_aus(s)]
    # Zweiter Fall: Testportal G (ein Amt) fuehrt in keinem seiner Gremien
    # eine Fraktion.
    assert sorted(ohne) == ["hilter", "sessiong"]
    for slug in ohne:
        assert scrape_stammdaten.weist_fraktionen_aus(slug) is False
