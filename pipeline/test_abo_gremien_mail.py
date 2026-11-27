"""Mail der Gremien-Abos (`abo_gremien_mail.render`) und Abmeldelink v2
(`abo_mail.abbestell_token_v2`).

Geprüft wird, was die Empfängerin liest: Betreff, je Gremium ein Block, je
Sitzung und Art eine Zeile, der Schwall-Deckel, kein Gedankenstrich, und der
Abmeldelink, der nur ihre eigene Adresse austrägt.
"""
import datetime
import re

import pytest

import abo_gremien_mail
import abo_mail
import analytics_pseudonym
from test_abo_gremien import gremium_abo, sitzungs_abo, tag

HEUTE = datetime.date.today()
SECRET = "geheim"
ANALYTICS_SECRET = "analytics-test-secret"


@pytest.fixture
def mit_secret(monkeypatch):
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", ANALYTICS_SECRET)


@pytest.fixture(autouse=True)
def ohne_secret(monkeypatch):
    """Standard ist KEIN Secret: sonst hinge grün oder rot an einer .env.local
    auf der Maschine, die den Test gerade fährt."""
    monkeypatch.delenv("ANALYTICS_PSEUDONYM_SECRET", raising=False)


# ---------------------------------------------------------------------------
# Abmeldelink v2
# ---------------------------------------------------------------------------
def test_v2_token_traegt_abos_und_adresse():
    t = abo_mail.abbestell_token_v2(["g1", "s1"], "Lokales@redaktion.example", secret=SECRET)
    assert abo_mail.pruefe_abbestell_token(t, secret=SECRET) == {
        "v": 2, "abo_ids": ["g1", "s1"], "email": "lokales@redaktion.example"}


def test_gefaelschtes_v2_token_gilt_nicht():
    t = abo_mail.abbestell_token_v2(["g1"], "a@redaktion.example", secret=SECRET)
    sig = t.split(".")[2]
    # Fremde Nutzlast (mehr Abos) mit der echten Signatur: abgelehnt.
    fremd = abo_mail.abbestell_token_v2(["g1", "fremd"], "a@redaktion.example", secret="anders")
    assert abo_mail.pruefe_abbestell_token(f"v2.{fremd.split('.')[1]}.{sig}",
                                           secret=SECRET) is None
    assert abo_mail.pruefe_abbestell_token(t, secret="anders") is None


def test_v1_token_bleibt_gueltig_und_v2_ist_kein_v1():
    v1 = abo_mail.unsubscribe_token("abc123", secret=SECRET)
    assert abo_mail.pruefe_abbestell_token(v1, secret=SECRET) == {"v": 1, "abo_id": "abc123"}
    assert abo_mail.verify_unsubscribe_token(v1, secret=SECRET) == "abc123"
    # Der alte Prüfweg darf ein v2-Token nicht als „Abo-Id" missverstehen.
    v2 = abo_mail.abbestell_token_v2(["g1"], "a@redaktion.example", secret=SECRET)
    assert abo_mail.verify_unsubscribe_token(v2, secret=SECRET) is None


# ---------------------------------------------------------------------------
# Rendern
# ---------------------------------------------------------------------------
def ev(eid, art, titel="Protokoll", sid="melle:4711", **over):
    e = {"id": eid, "art": art, "titel": titel, "sid": sid, "slug": "melle",
         "stadt": "Melle", "gremium": "Bauausschuss", "sitzungsdatum": tag(-3),
         "uhrzeit": "18:00", "ort": "Rathaus",
         "url": "https://storage.googleapis.com/x/melle/sitzungen/4711/protokoll_1.pdf"}
    e.update(over)
    return e


def bau(**over):
    return gremium_abo(titel="Bauausschuss",
                       gremium={"slug": "melle", "stadt": "Melle", "id": "melle:gr-3",
                                "name": "Bauausschuss", "kommune": None}, **over)


def render(eintraege, takt="taeglich", empfaenger="t.beispiel@redaktion.example"):
    return abo_gremien_mail.render(eintraege, empfaenger=empfaenger, takt=takt,
                                   abmelde_link="https://abo.example/abbestellen?t=x",
                                   heute=HEUTE)


def test_betreff_einer_einzelnen_meldung_nennt_gremium_kommune_und_art():
    betreff, _, _ = render([{"abo": bau(), "ereignisse": [
        ev("tops:melle:4711#a", "tagesordnung_geaendert", titel="Tagesordnung geändert")]}],
        takt="sofort")
    assert betreff == "Neu im Bauausschuss Melle: Tagesordnung geändert"


def test_betreff_der_sammelmail_zaehlt_meldungen_und_gremien():
    rat = gremium_abo(id="g2", titel="Rat der Stadt Melle",
                      gremium={"slug": "melle", "stadt": "Melle", "id": "melle:gr-1",
                               "name": "Rat der Stadt Melle", "kommune": None})
    betreff, _, _ = render([
        {"abo": bau(), "ereignisse": [ev("a", "protokoll"), ev("b", "einladung")]},
        {"abo": rat, "ereignisse": [ev("c", "protokoll"), ev("d", "vorlage_neu", vid="melle:v1"),
                                    ev("e", "sitzung_neu")]}])
    assert betreff == "Täglich: 5 Neuigkeiten aus 2 Gremien"


def test_je_sitzung_und_art_eine_zeile_mit_anzahl():
    auszuege = [ev(f"sitzdok:melle:4711#protokollauszug#{i}", "protokollauszug",
                   titel=f"TOP {i}") for i in range(12)]
    _, html, text = render([{"abo": bau(), "ereignisse": auszuege}])
    assert text.count("Protokollauszüge veröffentlicht (12)") == 1
    assert "Protokollauszüge veröffentlicht (12)" in html
    # Die Zeile führt auf die Sitzungsseite im Ratsmonitor.
    assert "/sitzung/melle/4711" in html


def test_schwall_deckel_nennt_den_rest():
    viele = [ev(f"vorlage:melle:v{i}", "vorlage_neu", titel=f"Vorlage {i}",
                vid=f"melle:v{i}", sid=None) for i in range(45)]
    _, html, text = render([{"abo": bau(), "ereignisse": viele}])
    assert "5 weitere im Ratsmonitor" in text
    assert "Vorlage 39" in text and "Vorlage 40" not in text


def test_kein_gedankenstrich_auch_nicht_aus_fremdtext():
    betreff, html, text = render([{"abo": bau(), "ereignisse": [
        ev("v", "vorlage_neu", titel="Radweg — Planung", vid="melle:v1", sid=None)]}])
    for teil in (betreff, html, text):
        assert "—" not in teil and "–" not in teil


def test_fusszeile_erklaert_den_eigenen_abmeldelink():
    _, html, text = render([{"abo": bau(), "ereignisse": [ev("a", "protokoll")]}],
                           empfaenger="lokales@redaktion.example")
    assert "https://abo.example/abbestellen?t=x" in html
    assert "nur diese Adresse" in text


def test_sitzungs_abo_block_nennt_die_sitzung():
    abo = sitzungs_abo(titel="Bauausschuss", sitzung={
        "id": "melle:4711", "sitzungsdatum": tag(10), "uhrzeit": "18:00", "ort": "Rathaus"})
    _, _, text = render([{"abo": abo, "ereignisse": [
        ev("tops:x", "tagesordnung_neu", titel="Tagesordnung veröffentlicht",
           sitzungsdatum=tag(10))]}], takt="sofort")
    datum = (HEUTE + datetime.timedelta(days=10)).strftime("%d.%m.%Y")
    assert f"Sitzung am {datum}, 18:00 Uhr" in text


def test_eine_sammelzeile_verdraengt_den_rest_der_mail_nicht():
    """47 Protokollauszüge sind EINE Zeile; der Deckel zählt Zeilen, sonst
    verschwänden die Vorlagen derselben Mail hinter „47 weitere"."""
    auszuege = [ev(f"sitzdok:melle:4711#protokollauszug#{i}", "protokollauszug")
                for i in range(47)]
    vorlagen = [ev("vorlage:melle:v1", "vorlage_neu", titel="Radweg Buer",
                   vid="melle:v1", sid=None)]
    _, _, text = render([{"abo": bau(), "ereignisse": auszuege + vorlagen}])
    assert "Protokollauszüge veröffentlicht (47)" in text
    assert "Neue Vorlage: Radweg Buer" in text and "weitere" not in text


# ---------------------------------------------------------------------------
# Klick-Zähler: jeder Inhaltslink läuft über `/api/klick` (Art `gremium`)
# ---------------------------------------------------------------------------
def _tokens(teil: str) -> list:
    return [analytics_pseudonym.klick_pruefe(t, ANALYTICS_SECRET)
            for t in re.findall(r"/api/klick\?t=([A-Za-z0-9_.\-]+)", teil)]


def _volle_mail(empfaenger="redakteur@redaktion.example"):
    viele = [ev(f"vorlage:melle:v{i}", "vorlage_neu", titel=f"Vorlage {i}",
                vid=f"melle:v{i}", sid=None) for i in range(45)]
    return render([{"abo": bau(id="gr-abo-12345678", email="Redakteur@redaktion.example"),
                    "ereignisse": [ev("a", "protokoll")] + viele}],
                  empfaenger=empfaenger)


def test_jeder_inhaltslink_laeuft_ueber_den_klick_zaehler(mit_secret):
    """Blockkopf, Sitzungszeile, jede Zeile und „N weitere": ohne Wicklung
    gäbe es aus Gremien-Mails keine einzige Klickzahl."""
    _, html, text = _volle_mail()
    # Der Blockkopf trägt nur in HTML einen Link; die Textfassung nennt ihn ohne.
    assert "/gremium/melle/gr-3" in {t["z"] for t in _tokens(html)}
    for teil in (html, text):
        ziele = {t["z"] for t in _tokens(teil)}
        assert "/sitzung/melle/4711" in ziele          # Sitzungszeile und Zeile
        assert "/vorlage/melle/v0" in ziele            # einzelne Vorlage
        assert "/abos" in ziele                        # „N weitere"
    # Kein Inhaltslink bleibt ungewickelt.
    assert f'href="{abo_mail.WEB_BASIS}/sitzung/' not in html
    assert f'href="{abo_mail.WEB_BASIS}/vorlage/' not in html
    assert f'href="{abo_mail.WEB_BASIS}/abos"' not in html


def test_token_traegt_art_gremium_pseudonym_und_kennung(mit_secret):
    _, html, _ = _volle_mail()
    nutzlast = _tokens(html)[0]
    assert nutzlast["a"] == "gremium"
    assert nutzlast["n"] == analytics_pseudonym.pseudonym("redakteur@redaktion.example",
                                                          ANALYTICS_SECRET)
    assert nutzlast["m"] == abo_mail.mail_kennung("gr-abo-12345678", HEUTE)
    assert "redakteur@redaktion.example" not in html


def test_zusatzadresse_zaehlt_den_klick_ohne_pseudonym(mit_secret):
    """Eine Zusatz-Adresse (Team-Verteiler, Kollegin) hat sich nie angemeldet.
    Mit Pseudonym stünde sie in PostHog als eigene Redakteurin in WAU und
    „Bisher angemeldet", und ein Verteiler bündelte die Klicks vieler Menschen
    unter einer Person. Gezählt wird der Klick trotzdem, mit Art."""
    _, html, _ = _volle_mail(empfaenger="lokales@redaktion.example")
    nutzlast = _tokens(html)[0]
    assert nutzlast["n"] is None
    assert nutzlast["a"] == "gremium"


def test_abmeldelink_bleibt_ungewickelt(mit_secret):
    """Der Abmeldelink ist kein Inhalt; gewickelt zählte jede Abmeldung als Klick."""
    _, html, text = _volle_mail()
    assert 'href="https://abo.example/abbestellen?t=x"' in html
    assert "Diese Adresse abmelden: https://abo.example/abbestellen?t=x" in text


def test_ohne_secret_bleiben_die_direktlinks():
    _, html, text = _volle_mail()
    assert "/api/klick" not in html and "/api/klick" not in text
    assert f"{abo_mail.WEB_BASIS}/sitzung/melle/4711" in html


# ---------------------------------------------------------------------------
# Feedback-Knopf: derselbe wie in den Themen-Abos, mit Abzug der Sammelmail
# ---------------------------------------------------------------------------
def test_sammelmail_traegt_den_feedback_knopf(mit_secret):
    g = _volle_mail()
    _, html, text = g
    ziele = [t["z"] for t in _tokens(html) if "feedback-mail=" in t["z"]]
    assert len(ziele) == 1 and ziele[0].startswith("/?feedback-mail=")
    token = ziele[0].split("feedback-mail=", 1)[1]
    assert analytics_pseudonym.mailfeedback_pruefe(token, ANALYTICS_SECRET) == g.archiv["mail_id"]
    assert abo_mail.FEEDBACK_KNOPF in html and abo_mail.FEEDBACK_KNOPF in text


def test_dieselbe_versandkennung_ergibt_dieselbe_mail_id():
    eintraege = [{"abo": bau(), "ereignisse": [ev("a", "protokoll")]}]
    def mid(kennung):
        return abo_gremien_mail.render(eintraege, empfaenger="a@redaktion.example", takt="taeglich",
                                       abmelde_link="", heute=HEUTE,
                                       versandkennung=kennung).archiv["mail_id"]
    assert mid("gremien-1") == mid("gremien-1") != mid("gremien-2")


def test_abzug_nennt_alle_abos_der_sammelmail_und_den_takt():
    rat = gremium_abo(id="g2", titel="Rat der Stadt Melle",
                      gremium={"slug": "melle", "stadt": "Melle", "id": "melle:gr-1",
                               "name": "Rat der Stadt Melle", "kommune": None})
    g = render([{"abo": bau(id="gr-abo-12345678"), "ereignisse": [ev("a", "protokoll")]},
                {"abo": rat, "ereignisse": [ev("c", "protokoll")]}])
    assert g.archiv["art"] == "gremium"
    assert g.archiv["takt"] == "taeglich"
    assert g.archiv["abos"] == [{"abo_id": "gr-abo-12345678", "titel": "Bauausschuss"},
                                {"abo_id": "g2", "titel": "Rat der Stadt Melle"}]
    # Ohne Versandkennung (Hand-Aufruf) Tag plus Zufall wie bei den Themen-Mails.
    assert g.archiv["mail_id"].startswith(HEUTE.strftime("%Y%m%d") + "-gr-abo-1-")


# ---------------------------------------------------------------------------
# KI-Kurzzusammenfassungen: wie in den Themen-Abos gekennzeichnet
# ---------------------------------------------------------------------------
KURZ = ("Die **CDU-Fraktion** beantragt einen Radweg zwischen Buer und Melle. "
        "Die Verwaltung soll die Kosten prüfen.")


def test_neue_vorlage_traegt_ihre_ki_kurzzusammenfassung_mit_etikett():
    _, html, text = render([{"abo": bau(), "ereignisse": [
        ev("vorlage:melle:v1", "vorlage_neu", titel="Radweg Buer", vid="melle:v1",
           sid=None, kurz=KURZ)]}])
    assert f"{abo_mail.KI_ETIKETT}: Die CDU-Fraktion beantragt einen Radweg" in text
    assert "**" not in text and "**" not in html
    assert abo_mail.KI_ETIKETT in html
    assert "<strong" in html and "CDU-Fraktion</strong>" in html
    # Das Etikett steht unter der Vorlage, nicht irgendwo in der Mail.
    assert text.index("Neue Vorlage: Radweg Buer") < text.index(abo_mail.KI_ETIKETT)


def test_fusszeile_sagt_dass_eine_ki_formuliert_nur_wenn_die_mail_ki_text_traegt():
    hinweis = "Die Kurzzusammenfassungen formuliert eine KI aus dem Dokumenttext."
    _, html, text = render([{"abo": bau(), "ereignisse": [
        ev("vorlage:melle:v1", "vorlage_neu", titel="Radweg Buer", vid="melle:v1",
           sid=None, kurz=KURZ)]}])
    assert hinweis in text and hinweis in html
    assert text.index("Neue Vorlage") < text.index(hinweis)
    _, html, text = render([{"abo": bau(), "ereignisse": [
        ev("vorlage:melle:v1", "vorlage_neu", titel="Radweg Buer", vid="melle:v1",
           sid=None, kurz="  ")]}])
    for teil in (html, text):
        assert "KI" not in teil


def test_neue_sitzung_traegt_die_ki_vorschau_aus_der_einladung_einmal():
    vorschau = "Im Bauausschuss geht es um den **Radweg Buer**.\n\nAußerdem um die Kita."
    _, html, text = render([{"abo": bau(), "ereignisse": [
        ev("sitzung:melle:4711", "sitzung_neu", sitzungsdatum=tag(10), kurz=vorschau),
        ev("tops:melle:4711#fp", "tagesordnung_neu", sitzungsdatum=tag(10), tops_n=7,
           kurz=vorschau),
        ev("sitzdok:melle:4711#protokoll#1", "protokoll", sitzungsdatum=tag(10))]}])
    etikett = abo_mail.KI_ETIKETT + " der Einladung"
    assert text.count(etikett) == 1 and html.count(etikett) == 1
    assert f"{etikett}: Im Bauausschuss geht es um den Radweg Buer. Außerdem um die Kita." in text
    assert "Radweg Buer</strong>" in html
    # Sie gehört zur Sitzung: direkt unter deren Zwischenzeile, vor den Meldungen.
    assert text.index("Sitzung am") < text.index(etikett) < text.index("Neue Sitzung angesetzt")


def test_protokoll_allein_bringt_keine_vorschau_der_einladung():
    _, _, text = render([{"abo": bau(), "ereignisse": [
        ev("sitzdok:melle:4711#protokoll#1", "protokoll", kurz="Vorschau")]}])
    assert "KI" not in text



def test_ki_text_wird_vor_der_fettung_escaped_und_ohne_gedankenstrich():
    _, html, text = render([{"abo": bau(), "ereignisse": [
        ev("vorlage:melle:v1", "vorlage_neu", titel="Radweg Buer", vid="melle:v1",
           sid=None, kurz="A & **<b>CDU</b>** — fertig")]}])
    assert "A &amp; <strong" in html and "&lt;b&gt;CDU&lt;/b&gt;</strong>" in html
    assert "<b>" not in html
    for teil in (html, text):
        assert "—" not in teil
