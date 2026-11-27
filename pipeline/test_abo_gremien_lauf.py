"""Der Gremien-Abo-Lauf (`abo_gremien_lauf.lauf`) mit Doppelgängern.

Kein Netz, kein Resend: Quelle aus In-Memory-Records, Mail als Doppelgänger,
der Zustand im echten lokalen Speicher (tmp_path). Geprüft wird, was die
Redakteurin merkt: wann eine Mail kommt, an wen, mit welchen Meldungen, und
dass sie dieselbe Meldung nie zweimal bekommt.
"""
import datetime

import pytest

import abo_gremien
import abo_gremien_lauf
import abo_mail
import abo_gremien_quelle
import abo_gremien_stand
from test_abo_gremien import (dok, gremium_abo, sitzung, sitzungs_abo, tag, top,
                              vorlage)

JETZT = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
GREMIEN = {"melle": [{"id": "melle:gr-12", "name": "Bau- und Umweltausschuss",
                      "kommune": None, "mitglieder": []},
                     {"id": "melle:gr-1", "name": "Rat der Stadt Melle",
                      "kommune": None, "mitglieder": []}]}


class MailDoppel:
    def __init__(self, scheitert_an=()):
        self.scheitert_an = set(scheitert_an)
        self.gesendet = []
        self.gerendert = []

    def render(self, eintraege, *, empfaenger, takt, abmelde_link, heute=None,
               versandkennung=None):
        self.gerendert.append(eintraege)
        return (f"{takt}: {sum(len(e['ereignisse']) for e in eintraege)}",
                "<p>html</p>", "text")

    def sende(self, empfaenger, betreff, html, text, *, idempotenz=None):
        self.gesendet.append({"an": empfaenger, "betreff": betreff, "kennung": idempotenz})
        return empfaenger not in self.scheitert_an


class SpeicherDoppel:
    def __init__(self, abos):
        self.abos = [dict(a) for a in abos]

    def lade_abos(self):
        return [dict(a) for a in self.abos]


class Lauf:
    """Ein Abo-Bestand, über mehrere Läufe hinweg, mit wechselnder Quelle."""

    def __init__(self, tmp_path, abos, monkeypatch=None):
        self.speicher = SpeicherDoppel(abos)
        self.stand = abo_gremien_stand.LokalerStand(tmp_path / "gremien-stand")
        self.links = []

    def __call__(self, sitzungen, vorlagen=(), *, mail=None, takt="morgen",
                 jetzt=JETZT, zusammenfassungen=None, vorschauen=None, **kw):
        self.mail = mail or MailDoppel()
        quelle = abo_gremien_quelle.Quelle(list(sitzungen), list(vorlagen), GREMIEN,
                                           zusammenfassungen=zusammenfassungen,
                                           vorschauen=vorschauen)

        def link(abo_ids, adresse):
            self.links.append((tuple(abo_ids), adresse))
            return f"https://abo.example/abbestellen?t={adresse}"
        return abo_gremien_lauf.lauf(self.speicher, self.stand,
                                     quelle=lambda: quelle, mail=self.mail,
                                     takt=takt, jetzt=jetzt, abmelde_link=link, **kw)


# Ein Lauf braucht eine gesunde Quelle (Leer-Signal): eine fremde Sitzung und
# eine fremde Vorlage stehen deshalb immer mit drin.
FREMD_S = sitzung("melle:999", gremium="Ortsrat Riemsloh")
FREMD_V = vorlage("melle:v999", beratungen=[{"gremium": "Ortsrat Riemsloh",
                                             "sitzungsdatum": tag(3)}])


def _sitzungen(*s):
    return [FREMD_S, *s]


def _vorlagen(*v):
    return [FREMD_V, *v]


def _vorher(stunden):
    return JETZT - datetime.timedelta(hours=stunden)


def test_erster_lauf_vermerkt_still_und_mailt_nichts(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    bericht = lauf(_sitzungen(sitzung(dokumente=[dok("einladung", "1")])), _vorlagen())

    assert lauf.mail.gesendet == []
    assert bericht["erststand"] == 1 and bericht["fehler"] == []
    assert "melle:4711" in lauf.stand.lese("g1")["sitzungen"]


def test_neues_protokoll_geht_an_besitzerin_und_zusatzadresse_und_nur_einmal(tmp_path):
    abo = gremium_abo(empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    lauf = Lauf(tmp_path, [abo])
    alt = sitzung(datum=tag(-3))
    lauf(_sitzungen(alt), _vorlagen(), jetzt=_vorher(30))

    neu = sitzung(datum=tag(-3), dokumente=[dok("protokoll", "883")])
    bericht = lauf(_sitzungen(neu), _vorlagen())

    assert sorted(m["an"] for m in lauf.mail.gesendet) == [
        "lokales@redaktion.example", "t.beispiel@redaktion.example"]
    assert bericht["mails"] == 2 and bericht["ereignisse"] == 1
    gemeldet = lauf.stand.lese("g1")["gemeldet"]["sitzdok:melle:4711#protokoll#883"]
    assert sorted(gemeldet["an"]) == ["lokales@redaktion.example", "t.beispiel@redaktion.example"]

    # Am nächsten Morgen: dasselbe Protokoll kommt nicht noch einmal.
    lauf(_sitzungen(neu), _vorlagen(), jetzt=JETZT + datetime.timedelta(days=1))
    assert lauf.mail.gesendet == []


class MailMitAbzug(MailDoppel):
    """Wie `abo_gremien_mail`: render liefert den Abzug der Mail mit."""

    def render(self, eintraege, *, empfaenger, takt, abmelde_link, heute=None,
               versandkennung=None):
        self.kennungen = getattr(self, "kennungen", []) + [versandkennung]
        return abo_mail.Gerendert(*super().render(
            eintraege, empfaenger=empfaenger, takt=takt, abmelde_link=abmelde_link,
            heute=heute, versandkennung=versandkennung), archiv={"mail_id": f"id-{empfaenger}"})

    def sende(self, empfaenger, betreff, html, text, *, idempotenz=None, archiv=None):
        self.gesendet.append({"an": empfaenger, "archiv": archiv})
        return True


def test_der_abzug_jeder_mail_geht_an_den_versand(tmp_path):
    """Ohne Abzug fände ein Feedback aus der Mail nicht zurück zur Mail."""
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
         _vorlagen(), mail=MailMitAbzug())
    assert lauf.mail.gesendet == [{"an": "t.beispiel@redaktion.example",
                                   "archiv": {"mail_id": "id-t.beispiel@redaktion.example"}}]
    # Die Mail-Id hängt an der Versandkennung, s. abo_gremien_mail.render.
    assert lauf.mail.kennungen[0].startswith("gremien-")


def test_jede_adresse_bekommt_ihren_eigenen_abmeldelink(tmp_path):
    abo = gremium_abo(empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
         _vorlagen())

    assert sorted(lauf.links) == [(("g1",), "lokales@redaktion.example"),
                                  (("g1",), "t.beispiel@redaktion.example")]


def test_gescheiterter_versand_wird_nur_fuer_diese_adresse_nachgeholt(tmp_path):
    abo = gremium_abo(empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(60))
    neu = sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])

    bericht = lauf(_sitzungen(neu), _vorlagen(), jetzt=_vorher(30),
                   mail=MailDoppel(scheitert_an={"lokales@redaktion.example"}))
    assert bericht["fehler"]  # ein abgelehnter Versand hält den Deadman an

    lauf(_sitzungen(neu), _vorlagen())
    assert [m["an"] for m in lauf.mail.gesendet] == ["lokales@redaktion.example"]


def test_scheitert_der_vermerk_nach_dem_versand_traegt_der_zweite_versand_dieselbe_kennung(
        tmp_path, monkeypatch):
    """Vermerkt wird erst nach dem Versand. Scheitert genau dieses Schreiben,
    schickt der nächste Lauf dieselbe Mail noch einmal; mit gleicher
    Versandkennung verwirft Resend die Wiederholung (Idempotency-Key, 24 h)."""
    abo = gremium_abo(empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    neu = _sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "883")]))

    echt = lauf.stand.aendere
    monkeypatch.setattr(lauf.stand, "aendere",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("GCS weg")))
    lauf(neu, _vorlagen())
    erste = {m["an"]: m["kennung"] for m in lauf.mail.gesendet}
    monkeypatch.setattr(lauf.stand, "aendere", echt)
    lauf(neu, _vorlagen(), jetzt=JETZT + datetime.timedelta(hours=1))
    zweite = {m["an"]: m["kennung"] for m in lauf.mail.gesendet}

    assert erste == zweite
    assert all(erste.values())
    assert erste["lokales@redaktion.example"] != erste["t.beispiel@redaktion.example"]


def test_sammelmail_je_adresse_und_takt(tmp_path):
    rat = gremium_abo(id="g2", titel="Rat der Stadt Melle",
                      gremium={"slug": "melle", "stadt": "Melle", "id": "melle:gr-1",
                               "name": "Rat der Stadt Melle", "kommune": None})
    sofort = gremium_abo(id="g3", titel="Rat sofort", takt="sofort",
                         gremium=rat["gremium"])
    lauf = Lauf(tmp_path, [gremium_abo(), rat, sofort])
    bau = sitzung("melle:1", datum=tag(-3))
    ratssitzung = sitzung("melle:2", datum=tag(-4), gremium="Rat der Stadt Melle")
    lauf(_sitzungen(bau, ratssitzung), _vorlagen(), jetzt=_vorher(30))

    lauf(_sitzungen(sitzung("melle:1", datum=tag(-3),
                            dokumente=[dok("protokoll", "1", sid="melle:1")]),
                    sitzung("melle:2", datum=tag(-4), gremium="Rat der Stadt Melle",
                            dokumente=[dok("protokoll", "2", sid="melle:2")])),
         _vorlagen())

    # Zwei täglich fällige Abos derselben Adresse: EINE Mail. Das Sofort-Abo
    # kommt in seiner eigenen.
    assert sorted(m["betreff"] for m in lauf.mail.gesendet) == ["sofort: 1", "taeglich: 2"]


def test_dasselbe_ereignis_aus_gremien_und_sitzungs_abo_steht_einmal_in_der_mail(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo(takt="sofort"), sitzungs_abo()])
    s = sitzung(datum=tag(10))
    lauf(_sitzungen(s), _vorlagen(), jetzt=_vorher(2))

    tops = [top("Ö 1", "Eröffnung", 0)]
    bericht = lauf(_sitzungen(sitzung(datum=tag(10), tops=tops)), _vorlagen())

    assert [m["betreff"] for m in lauf.mail.gesendet] == ["sofort: 1"]
    assert bericht["ereignisse"] == 1
    # Beide Abos vermerken es, sonst käme es über das andere später doch.
    for abo_id in ("g1", "s1"):
        assert any(k.startswith("tops:") for k in lauf.stand.lese(abo_id)["gemeldet"])


def test_stuendlicher_lauf_laesst_taegliche_abos_liegen(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))

    bericht = lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
                   _vorlagen(), takt="stunde")
    assert bericht["abos"] == 0 and lauf.mail.gesendet == []


def test_vorlage_ueber_die_beratungsfolge_und_die_namensform_des_kalenders(tmp_path):
    abo = gremium_abo()
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(), _vorlagen(), jetzt=_vorher(30))

    v = vorlage("melle:v7", beratungen=[{"gremium": "Sitzung des Bau- und "
                                                    "Umweltausschusses (39)",
                                         "sitzungsdatum": tag(10)}])
    bericht = lauf(_sitzungen(), _vorlagen(v))
    assert bericht["ereignisse"] == 1
    assert "vorlage:melle:v7" in lauf.stand.lese("g1")["gemeldet"]


def test_sitzungs_abo_sieht_nur_vorlagen_seiner_sitzung(tmp_path):
    lauf = Lauf(tmp_path, [sitzungs_abo()])
    lauf(_sitzungen(sitzung()), _vorlagen(), jetzt=_vorher(2))

    passend = vorlage("melle:v1")  # Beratung am Sitzungstag
    andere = vorlage("melle:v2", beratungen=[{"gremium": "Bau- und Umweltausschuss",
                                              "sitzungsdatum": tag(40)}])
    lauf(_sitzungen(sitzung()), _vorlagen(passend, andere))
    gemeldet = lauf.stand.lese("s1")["gemeldet"]
    assert "vorlage:melle:v1" in gemeldet and "vorlage:melle:v2" not in gemeldet


def test_leere_quelle_ist_ein_fehler_und_schreibt_nichts(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    bericht = lauf([], [vorlage()])

    assert bericht["fehler"] and bericht["fehler"][0][0] == "quelle"
    assert lauf.stand.lese("g1") is None


def test_probelauf_schreibt_und_sendet_nichts(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    vorher = lauf.stand.lese("g1")

    bericht = lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
                   _vorlagen(), dry_run=True)
    assert lauf.mail.gesendet == [] and lauf.stand.lese("g1") == vorher
    assert bericht["ereignisse"] == 1


def test_kill_switch_sendet_nichts_und_haelt_das_ereignis_offen(tmp_path, monkeypatch):
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(60))
    neu = _sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")]))

    monkeypatch.setenv("GREMIEN_ABO_SUPPRESS", "1")
    bericht = lauf(neu, _vorlagen(), jetzt=_vorher(30))
    assert lauf.mail.gesendet == [] and bericht["fehler"] == []

    monkeypatch.delenv("GREMIEN_ABO_SUPPRESS")
    lauf(neu, _vorlagen())
    assert [m["an"] for m in lauf.mail.gesendet] == ["t.beispiel@redaktion.example"]


def test_abgemeldete_zusatzadresse_bekommt_nichts(tmp_path):
    abo = gremium_abo(empfaenger=[{"email": "k.probe@redaktion.example", "status": "abgemeldet"}])
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
         _vorlagen())
    assert [m["an"] for m in lauf.mail.gesendet] == ["t.beispiel@redaktion.example"]


def test_an_adresse_schickt_alles_dorthin_ohne_zu_vermerken(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    vorher = lauf.stand.lese("g1")
    lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
         _vorlagen(), an="test@inbox.example")
    assert [m["an"] for m in lauf.mail.gesendet] == ["test@inbox.example"]
    assert lauf.stand.lese("g1") == vorher


@pytest.mark.parametrize("bericht,gesund", [
    ({"fehler": []}, True),
    ({"fehler": [("quelle", "0 Sitzungen")]}, False),
])
def test_lauf_gesund(bericht, gesund):
    assert abo_gremien_lauf.lauf_gesund(bericht) is gesund


def test_deadman_pingt_nur_bei_gesundem_lauf(monkeypatch):
    pings = []
    monkeypatch.setattr(abo_gremien_lauf.hc, "ping_success", pings.append)
    abo_gremien_lauf.deadman({"fehler": [("g1", "Versand abgelehnt")]})
    abo_gremien_lauf.deadman({"fehler": []})
    assert pings == ["gremien_abos"]


def test_themen_lauf_ueberspringt_gremien_und_sitzungs_abos():
    """Ohne den Guard liefe ein Gremien-Abo im Themen-Zweig: `regel` fehlt, das
    Urteil liefe gegen nichts, und im schlimmsten Fall ginge eine Themen-Mail
    ohne Thema raus."""
    import abo_lauf
    from test_abo_lauf import MailDoppel as ThemenMail
    from test_abo_lauf import JournalDoppel
    from test_abo_lauf import SpeicherDoppel as ThemenSpeicher

    aufrufe = []
    post = ThemenMail()
    bericht = abo_lauf.lauf(
        ThemenSpeicher([gremium_abo(), sitzungs_abo()]), korpus=lambda: [],
        durchlaufen=lambda regel, alle: aufrufe.append(regel) or {"treffer": [{"id": "x"}]},
        suche_person=lambda n: [], ereignisse=lambda: [], mail=post, jetzt=JETZT,
        journal=JournalDoppel())

    assert aufrufe == [] and post.gesendet == [] and bericht["fehler"] == []


# ---------------------------------------------------------------------------
# Versand-Journal: der Nenner von „Klicks je versandter Abo-Mail"
#
# Wie beim Themen-Lauf (`abo_lauf._versand_journal`): ein Objekt je echtem
# Lauf, auch ohne Mail, denn „nichts zugestellt" ist eine Aussage. Eigene
# Adressen und Abnahme-Identitäten bekommen die Mail, zählen aber nicht.
# ---------------------------------------------------------------------------
class JournalDoppel:
    def __init__(self, wirft=False):
        self.objekte = []
        self.wirft = wirft

    def schreibe(self, obj, empfangen=None):
        if self.wirft:
            raise RuntimeError("GCS ist gerade schlecht gelaunt")
        self.objekte.append(obj)
        return "key"


@pytest.fixture(autouse=True)
def kein_echtes_journal(monkeypatch):
    """Netz-Sperre: das Journal ist fail-open und schluckte einen echten
    GCS-Versuch stumm, würde ihn aber jedes Mal bezahlen."""
    monkeypatch.setattr(abo_gremien_lauf.aj, "_STANDARD", JournalDoppel())


def _versand(journal):
    (obj,) = journal.objekte
    assert obj["quelle"] == "gremien-abo-lauf"
    assert obj["nutzer"] is None
    (ereignis,) = obj["events"]
    assert ereignis["art"] == "versand"
    return ereignis["detail"]


def _mit_protokoll(tmp_path, abo, **kw):
    """Erststand, dann ein neues Protokoll: ein Lauf mit Zustellung."""
    lauf = Lauf(tmp_path, [abo])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30),
         journal=JournalDoppel())
    journal = JournalDoppel()
    bericht = lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
                   _vorlagen(), journal=journal, **kw)
    return lauf, bericht, journal


def test_lauf_schreibt_ein_versand_ereignis_je_art_gremium(tmp_path):
    abo = gremium_abo(empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    _, _, journal = _mit_protokoll(tmp_path, abo)
    assert _versand(journal) == {"mails": 2, "empfaenger": 2, "dokumente": 1,
                                 "mails_gremium": 2, "empfaenger_gremium": 2,
                                 "dokumente_gremium": 1}


def test_auch_ein_lauf_ohne_mail_meldet_sich(tmp_path):
    journal = JournalDoppel()
    Lauf(tmp_path, [gremium_abo()])(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(),
                                    journal=journal)
    assert _versand(journal) == {"mails": 0, "empfaenger": 0, "dokumente": 0,
                                 "mails_gremium": 0, "empfaenger_gremium": 0,
                                 "dokumente_gremium": 0}


def test_eigene_adressen_und_abnahme_identitaeten_zaehlen_nicht(tmp_path):
    """Die Mail geht raus, gezählt wird sie nicht: sonst stünde Florians Mail im
    Nenner, seine Klicks aber nie im Zähler. Eine Meldung, die nur an eigene
    Adressen ging, ist auch keine gemeldete Meldung."""
    abo = gremium_abo(email="flo@redaktion.example",
                      empfaenger=[{"email": "abnahme-x@redaktion.example", "status": "aktiv"}])
    lauf, bericht, journal = _mit_protokoll(tmp_path, abo, ausschluss=[" FLO@redaktion.example "])
    assert len(lauf.mail.gesendet) == 2 and bericht["mails"] == 2
    assert _versand(journal) == {"mails": 0, "empfaenger": 0, "dokumente": 0,
                                 "mails_gremium": 0, "empfaenger_gremium": 0,
                                 "dokumente_gremium": 0}


def test_eigen_abzug_laesst_fremde_zustellung_stehen(tmp_path):
    abo = gremium_abo(email="flo@redaktion.example",
                      empfaenger=[{"email": "lokales@redaktion.example", "status": "aktiv"}])
    _, _, journal = _mit_protokoll(tmp_path, abo, ausschluss=["flo@redaktion.example"])
    d = _versand(journal)
    assert (d["mails"], d["empfaenger"], d["dokumente"]) == (1, 1, 1)


@pytest.mark.parametrize("kw", [{"dry_run": True}, {"an": "test@inbox.example"}])
def test_probe_und_testlauf_schreiben_kein_versand_ereignis(tmp_path, kw):
    _, _, journal = _mit_protokoll(tmp_path, gremium_abo(), **kw)
    assert journal.objekte == []


def test_leere_quelle_schreibt_kein_versand_ereignis(tmp_path):
    """Ein Defekt ist kein ruhiger Lauf: „0 zugestellt" wäre hier geraten."""
    journal = JournalDoppel()
    Lauf(tmp_path, [gremium_abo()])([], [vorlage()], journal=journal)
    assert journal.objekte == []


def test_journal_fehler_kippt_den_lauf_nicht(tmp_path):
    """Fail-open: die Mails sind längst raus, wenn das Journal scheitert."""
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung(datum=tag(-3))), _vorlagen(), jetzt=_vorher(30))
    bericht = lauf(_sitzungen(sitzung(datum=tag(-3), dokumente=[dok("protokoll", "1")])),
                   _vorlagen(), journal=JournalDoppel(wirft=True))
    assert len(lauf.mail.gesendet) == 1 and bericht["fehler"] == []



# ---------------------------------------------------------------------------
# KI-Kurzzusammenfassungen: aus den fertigen Artefakten, nie im Zustand
# ---------------------------------------------------------------------------
def test_die_mail_bekommt_die_ki_kurzzusammenfassungen_der_quelle(tmp_path):
    lauf = Lauf(tmp_path, [gremium_abo()])
    lauf(_sitzungen(sitzung()), _vorlagen(), jetzt=_vorher(30))
    neu_s = sitzung("melle:4712", datum=tag(12))
    lauf(_sitzungen(sitzung(), neu_s), _vorlagen(vorlage("melle:v2")),
         zusammenfassungen={"melle:v2": "Ein **Bebauungsplan** für Gesmold."},
         vorschauen={"melle:4712": "Es geht um den Haushalt."})

    ev = {e["id"]: e for x in lauf.mail.gerendert[0] for e in x["ereignisse"]}
    assert ev["vorlage:melle:v2"]["kurz"] == "Ein **Bebauungsplan** für Gesmold."
    assert ev["sitzung:melle:4712"]["kurz"] == "Es geht um den Haushalt."


def test_ki_text_landet_nie_im_zustand(tmp_path):
    """Offen gebliebene Meldungen liegen im Zustand; der KI-Text gehört nicht
    dazu, sonst ginge beim Nachholen ein veralteter Stand raus."""
    lauf = Lauf(tmp_path, [gremium_abo(takt="sofort")])
    lauf(_sitzungen(sitzung()), _vorlagen(), jetzt=_vorher(30))
    lauf(_sitzungen(sitzung()), _vorlagen(vorlage("melle:v2")), jetzt=_vorher(2),
         mail=MailDoppel(scheitert_an={"t.beispiel@redaktion.example"}),
         zusammenfassungen={"melle:v2": "Alt."})

    offen = lauf.stand.lese("g1")["offen"]
    assert "vorlage:melle:v2" in offen
    assert all("kurz" not in e for e in offen.values())
    lauf(_sitzungen(sitzung()), _vorlagen(vorlage("melle:v2")),
         zusammenfassungen={"melle:v2": "Neu."})
    ev = {e["id"]: e for x in lauf.mail.gerendert[0] for e in x["ereignisse"]}
    assert ev["vorlage:melle:v2"]["kurz"] == "Neu."



def _hole_mit(**artefakte):
    daten = {"data/sitzungen-aktuell.json": {"records": [FREMD_S]},
             "data/explorer-aktuell.json": {"records": [FREMD_V]},
             "data/gremien.json": GREMIEN, **artefakte}

    def hole(key):
        wert = daten.get(key)
        if isinstance(wert, Exception):
            raise wert
        if wert is None:
            raise OSError(f"404 {key}")
        return wert
    return hole


def test_lade_liest_die_texte_beider_ki_artefakte():
    q = abo_gremien_quelle.lade(_hole_mit(**{
        "data/summaries.json": {"melle:v2": {"text": "Vorlage kurz.", "model": "x"}},
        "data/sitzungs-summaries.json": {
            "melle:4712": {"text": "Vorschau.", "model": "x"},
            "melle:4713": {"uebersprungen": "zu_kurz"}}}))
    assert q.kurzfassung({"art": "vorlage_neu", "vid": "melle:v2"}) == "Vorlage kurz."
    assert q.kurzfassung({"art": "sitzung_neu", "sid": "melle:4712"}) == "Vorschau."
    assert q.kurzfassung({"art": "sitzung_neu", "sid": "melle:4713"}) is None


def test_ohne_lesbare_ki_artefakte_laeuft_der_lauf_ohne_zusammenfassungen():
    """Die Kurzzusammenfassung ist Zugabe: fehlt sie, geht die Meldung ohne sie
    raus, statt den Lauf (und damit die Meldung) anzuhalten."""
    q = abo_gremien_quelle.lade(_hole_mit(**{
        "data/summaries.json": ValueError("kaputtes JSON")}))
    assert q.sitzungen and q.vorlagen
    assert q.kurzfassung({"art": "vorlage_neu", "vid": "melle:v2"}) is None
