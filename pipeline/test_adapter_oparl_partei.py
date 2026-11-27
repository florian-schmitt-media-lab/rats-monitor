"""Partei/Wählergemeinschaft aus der Kiosk-Spalte "Herkunft".

OParl kennt nur Fraktionen, keine Parteien. Wer als Einzelvertreter im Rat
sitzt, gehört in manchem Portal der echten OParl-Organisation "ohne Fraktion"
an, und das Profil zeigt dann nur das. Die Partei steht auf der ohnehin
geladenen Kiosk-Seite in der Spalte "Herkunft".

Vorsicht: beim Bürgermeister trägt dieselbe Spalte seine FUNKTION
("Bürgermeister"), nicht seine Partei. Erkennbar daran, dass Herkunft und
"Art der Mitarbeit" identisch sind; solche Zeilen zählen nicht.
"""
import adapter_oparl as O
import pytest
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


def _seite(zeilen):
    tds = "".join(
        "<tr>" + "".join(f"<td><div>{c}</div></td>" for c in z) + "</tr>" for z in zeilen)
    return f"""<html><body>
      <table class="dataTable mgTable"><caption>Mitgliedschaften</caption>
        <thead><tr class="headers">
          <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
          <th><span>Herkunft</span></th><th><span>seit</span></th>
          <th><span>bis</span></th><th><span>Vertretung</span></th>
        </tr></thead><tbody>{tds}</tbody></table></body></html>"""


URL = "https://oparl-a.example.org/public/kp020?KPLFDNR=60311"


def test_partei_aus_der_herkunft_spalte():
    html = _seite([
        ["Rat der Stadt Musterstadt", "Ratsmitglied", "Freie Wähler", "15.09.2023", "", ""],
        ["Seniorenbeirat", "stellv. Mitglied", "Freie Wähler", "15.09.2023", "", ""],
    ])
    assert O.parse_kiosk_person(html, URL)["partei"] == "Freie Wähler"


def test_funktion_in_der_herkunft_gilt_nicht_als_partei():
    html = _seite([
        ["Rat der Stadt Musterstadt", "Bürgermeister", "Bürgermeister",
         "01.11.2019", "", ""],
    ])
    assert O.parse_kiosk_person(html, URL)["partei"] is None


def test_funktion_gilt_auch_in_zeilen_mit_anderer_rolle_nicht_als_partei():
    # Nur die Rats-Zeile nennt in beiden Spalten "Bürgermeister", in den
    # Ausschuss-Zeilen steht daneben eine andere Rolle. Ein Zeilen-Vergleich
    # allein ließe seine Funktion als Partei durch.
    html = _seite([
        ["Rat der Stadt Musterstadt", "Bürgermeister", "Bürgermeister",
         "01.11.2019", "", ""],
        ["Verwaltungsausschuss", "Vorsitzender", "Bürgermeister",
         "01.11.2019", "", ""],
        ["Zweckverband Musterland", "Verbandsmitglied", "Bürgermeister",
         "01.11.2019", "", ""],
    ])
    assert O.parse_kiosk_person(html, URL)["partei"] is None


def test_beendete_mitgliedschaft_bestimmt_die_partei_nicht():
    html = _seite([
        ["Rat der Stadt Musterstadt", "Ratsmitglied", "Grüne", "01.11.2016", "14.03.2019", ""],
        ["Rat der Stadt Musterstadt", "Ratsmitglied", "Volt", "15.03.2019", "", ""],
    ])
    assert O.parse_kiosk_person(html, URL)["partei"] == "Volt"


def test_seite_ohne_mitgliedschaftstabelle():
    assert O.parse_kiosk_person("<html><body>nix</body></html>", URL)["partei"] is None
