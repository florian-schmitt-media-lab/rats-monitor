"""Die Storyalarm-Mail (`storyalarm_mail.render`), Aufbau nach Variante 6,
Bildschirm 7: je Fund Kategorie, Signal, Titel-Link auf die Fundseite,
Kurztext mit KI-Etikett, erstes geprüftes Zitat und drei Rückmeldelinks.
"""
import datetime
import urllib.parse

import pytest

import abo_mail
import analytics_pseudonym
import storyalarm_mail as sm
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _storyalarm_abdeckung(monkeypatch):
    """Ab Werk deckt der Storyalarm keine Kommune ab; die Tests nutzen die
    Test-Abdeckung aus tests/portal_cfgs.py."""
    PC.storyalarm_abdeckung(monkeypatch)

HEUTE = datetime.date(2026, 10, 7)
ABO = {"id": "abc123def456", "typ": "storyalarm", "email": "l.test@redaktion.example",
       "gebiete": ["osnabrueck"], "kategorien": ["geld", "aufsicht", "vorhaben",
                                                 "abstimmungen", "personen"],
       "nur_stark": False, "takt": {"art": "sofort"}}


def fund(fid, **kw):
    f = {"id": fid, "slug": "melle", "gebiet": "osnabrueck", "kategorie": "geld",
         "signale": ["kostensprung", "langlaeufer"], "staerke": "stark",
         "titel": "Marktplatz: 4,2 Millionen Euro mehr — neun Monate nach der Freigabe",
         "kurz": "Im Dezember 2025 gibt der Rat 18,35 Millionen Euro frei.",
         "ereignis_am": "2026-09-29", "gefunden_am": "2026-10-07", "bestand": False}
    f.update(kw)
    return f


DETAIL = {"belege": [
    {"nr": 1, "zitat": "nicht geprüft", "quelle": "DS/2026/1", "geprueft": False},
    {"nr": 2, "zitat": "Mehrbedarf in Höhe von 4.180.000 €.",
     "quelle": "DS/2026/8353, Beschlussvorlage vom 01.09.2026", "geprueft": True}]}


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    """Ohne Secret: Direktlinks; das Rückmelde-Token als Stub nach der
    vereinbarten Signatur `storyalarm_token(fund_id, urteil, email)`."""
    monkeypatch.delenv("ANALYTICS_PSEUDONYM_SECRET", raising=False)
    monkeypatch.setattr(analytics_pseudonym, "storyalarm_token",
                        lambda fid, urteil, email: f"T.{fid}.{urteil}.{email}",
                        raising=False)


def render(funde, details=None, **kw):
    return sm.render(funde, abo=kw.pop("abo", ABO), empfaenger="l.test@redaktion.example",
                     abmelde_link="https://abo.example/abbestellen?t=v2.x",
                     details=details or {}, heute=HEUTE, versandkennung="kennung-1", **kw)


def test_betreff_bei_einem_und_bei_mehreren_funden():
    betreff, _, _ = render([fund("f-1")])
    assert betreff.startswith("Storyalarm Landkreis Osnabrück: Marktplatz: 4,2 Millionen Euro mehr")
    betreff, _, _ = render([fund("f-1"), fund("f-2")])
    assert betreff.endswith(" und 1 weiterer Fund")
    betreff, _, _ = render([fund("f-1"), fund("f-2"), fund("f-3")])
    assert betreff.endswith(" und 2 weitere Funde")
    assert "—" not in betreff


def test_kopf_sagt_neu_erfasst_nicht_neu_geschehen():
    _, html, text = render([fund("f-1"), fund("f-2")])
    assert "2 neue Funde im Landkreis Osnabrück" in html
    assert "neu erfasst, nicht neu geschehen" in html.lower()
    assert "neu erfasst, nicht neu geschehen" in text.lower()


def test_ein_fund_mit_kategorie_signal_link_ki_etikett_und_geprueftem_zitat():
    _, html, text = render([fund("f-3a9c1e0b7d42")], {"f-3a9c1e0b7d42": DETAIL})
    assert "Geld und Bauprojekte" in html and "Kostensprung" in html and "Langläufer" in html
    assert f'{abo_mail.WEB_BASIS}/storyalarm/f-3a9c1e0b7d42"' in html
    assert sm.KI_ETIKETT == "KI-ausgearbeitet, Zitate geprüft" and sm.KI_ETIKETT in html
    assert abo_mail.ZITAT_ETIKETT in html
    assert "Mehrbedarf in Höhe von 4.180.000 €." in html and "nicht geprüft" not in html
    assert "DS/2026/8353" in html
    assert "Im Dezember 2025" in html and "Im Dezember 2025" in text


def test_ohne_detail_geht_der_fund_ohne_zitat_raus():
    _, html, _ = render([fund("f-1")])
    assert abo_mail.ZITAT_ETIKETT not in html and "Marktplatz" in html


def test_drei_rueckmeldelinks_mit_token_je_urteil():
    _, html, text = render([fund("f-1")])
    for urteil, wort in (("trifft_zu", "trifft zu"), ("kein_fund", "kein Fund"),
                         ("bekannt", "schon bekannt")):
        t = urllib.parse.quote("T.f-1.%s.l.test@redaktion.example" % urteil, safe="")
        assert f"{abo_mail.WEB_BASIS}/api/storyalarm/rueckmeldung?t={t}" in html
        assert wort in html
    assert "/api/storyalarm/rueckmeldung?t=" in text


def test_ohne_rueckmelde_token_keine_rueckmeldelinks(monkeypatch):
    monkeypatch.setattr(analytics_pseudonym, "storyalarm_token", lambda *a: None,
                        raising=False)
    _, html, _ = render([fund("f-1")])
    assert "/api/storyalarm/rueckmeldung" not in html


def test_personenfund_ohne_wertung_nur_mit_dem_satz():
    f = fund("f-p", kategorie="personen", signale=["abweichler"],
             titel="Ratsherr Meyer stimmt gegen die eigene Fraktion",
             kurz="Eine Wertung, die hier nicht stehen soll.",
             satz="Ratsherr Meyer stimmte gegen den Antrag.")
    _, html, text = render([f])
    assert "Ratsherr Meyer stimmte gegen den Antrag." in html
    assert "Wertung" not in html and "Wertung" not in text
    assert abo_mail.ZITAT_ETIKETT in html


def test_deckel_und_rest_als_link(monkeypatch):
    funde = [fund(f"f-{i}", titel=f"Fund Nummer {i}") for i in range(8)]
    _, html, text = render(funde, deckel=6)
    assert "Fund Nummer 5" in html and "Fund Nummer 6" not in html
    assert "2 weitere im Ratsmonitor" in html and "2 weitere im Ratsmonitor" in text
    monkeypatch.setenv("STORYALARM_MAX_FUNDE_MAIL", "2")
    _, html, _ = render(funde)
    assert "6 weitere im Ratsmonitor" in html


def test_fuss_mit_abo_grund_aendern_abbestellen_und_feedback():
    _, html, text = render([fund("f-1")])
    assert ("Du bekommst diese Mail, weil du den Storyalarm abonniert hast: sofort, "
            "alle fünf Kategorien, Landkreis Osnabrück.") in html
    assert f"{abo_mail.WEB_BASIS}/storyalarm?abo=aendern" in html
    assert "https://abo.example/abbestellen?t=v2.x" in html and "abbestellen" in text
    assert abo_mail.FEEDBACK_KNOPF in html


def test_links_laufen_mit_secret_ueber_den_klick_zaehler_mit_art_storyalarm(monkeypatch):
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", "s")
    _, html, _ = render([fund("f-1")])
    assert f"{abo_mail.WEB_BASIS}/storyalarm/f-1\"" not in html
    tokens = [t.split('"')[0] for t in html.split("/api/klick?t=")[1:]]
    arten = {analytics_pseudonym.klick_pruefe(t, "s").get("a") for t in tokens}
    assert arten == {"storyalarm"}
    # Der Abmeldelink wird nie gewickelt.
    assert "https://abo.example/abbestellen?t=v2.x" in html


def test_keine_gedankenstriche_auch_nicht_aus_fremdtext():
    f = fund("f-1", kurz="Erst so – dann anders — und weiter.")
    _, html, text = render([f], {"f-1": DETAIL})
    assert "—" not in html and "—" not in text
    assert " – " not in html and " – " not in text


def test_abzug_fuer_den_feedback_knopf():
    g = render([fund("f-1")])
    assert g.archiv["art"] == "storyalarm" and g.archiv["takt"] == "sofort"
    assert g.archiv["abos"] == [{"abo_id": "abc123def456", "titel": "Storyalarm"}]
    assert g.archiv["funde"] == ["f-1"]
