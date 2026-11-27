"""Der Zustell-Lauf des Storyalarms (`storyalarm_abo_lauf.lauf`) mit Doppelgängern.

Kein Netz, kein Resend: Index aus dem Speicher, Mail als Doppelgänger, Abos
im echten lokalen Store (tmp_path). Geprüft wird, was die Redakteurin merkt:
wann eine Mail kommt, welche Funde darin stehen und dass kein Fund zweimal
kommt; dazu, dass ein kaputter Index den Lauf ungesund macht.
"""
import datetime

import pytest

import abo_store
import storyalarm_abo_lauf as lauf_mod
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _storyalarm_abdeckung(monkeypatch):
    """Ab Werk deckt der Storyalarm keine Kommune ab; die Tests nutzen die
    Test-Abdeckung aus tests/portal_cfgs.py."""
    PC.storyalarm_abdeckung(monkeypatch)

UTC = datetime.timezone.utc
# Montag, 12.10.2026, 9 Uhr Berlin (MESZ).
JETZT = datetime.datetime(2026, 10, 12, 7, 0, tzinfo=UTC)


def fund(fid, **kw):
    f = {"id": fid, "slug": "melle", "gebiet": "osnabrueck", "kategorie": "geld",
         "signale": ["kostensprung"], "staerke": "stark", "titel": f"Titel {fid}",
         "kurz": "kurz", "ereignis_am": "2026-10-01", "gefunden_am": "2026-10-12",
         "bestand": False}
    f.update(kw)
    return f


def abo(aid="a1", email="l.test@redaktion.example", **kw):
    a = {"id": aid, "typ": "storyalarm", "titel": "Storyalarm", "email": email,
         "aktiv": True, "erstellt": "2026-10-01T10:00:00+00:00",
         "gebiete": ["osnabrueck"],
         "kategorien": ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"],
         "nur_stark": False, "takt": {"art": "sofort"},
         "zustellung": {"geliefert": {}, "letzte_zustellung": None}}
    a.update(kw)
    return a


class MailDoppel:
    def __init__(self, scheitert=False):
        self.scheitert = scheitert
        self.gesendet = []
        self.gerendert = []

    def render(self, funde, *, abo, empfaenger, abmelde_link, details, heute,
               versandkennung):
        self.gerendert.append({"funde": [f["id"] for f in funde], "abo": abo["id"],
                               "details": details, "link": abmelde_link})
        return (f"{len(funde)} Funde", "<p>html</p>", "text")

    def sende(self, empfaenger, betreff, html, text, *, idempotenz=None):
        self.gesendet.append({"an": empfaenger, "betreff": betreff, "kennung": idempotenz})
        return not self.scheitert


class JournalDoppel:
    def __init__(self):
        self.objekte = []

    def schreibe(self, obj, empfangen=None):
        self.objekte.append(obj)
        return "key"


@pytest.fixture(autouse=True)
def kein_echtes_journal(monkeypatch):
    monkeypatch.setattr(lauf_mod.aj, "_STANDARD", JournalDoppel())
    monkeypatch.delenv("STORYALARM_ABO_SUPPRESS", raising=False)


class Umgebung:
    def __init__(self, tmp_path, abos, funde):
        self.speicher = abo_store.LokalerStore(tmp_path / "abos.json")
        for a in abos:
            self.speicher.abo_anlegen(a)
        self.index = {"melle": {"v": 1, "slug": "melle", "funde": funde}}
        self.mail = MailDoppel()
        self.journal = JournalDoppel()

    def index_laden(self, slug):
        wert = self.index.get(slug)
        if isinstance(wert, Exception):
            raise wert
        return wert

    def __call__(self, **kw):
        kw.setdefault("jetzt", JETZT)
        kw.setdefault("journal", self.journal)
        kw.setdefault("mail", self.mail)
        return lauf_mod.lauf(self.speicher, index_laden=self.index_laden,
                             details_laden=lambda slug, fid: {"id": fid},
                             abmelde_link=lambda ids, an: f"link:{','.join(ids)}:{an}", **kw)

    def abo(self, aid="a1"):
        return next(a for a in self.speicher.lade_abos() if a["id"] == aid)


def test_neue_funde_gehen_einmal_raus_und_werden_vermerkt(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1"), fund("f-2", bestand=True)])
    bericht = u()
    assert bericht["fehler"] == [] and bericht["mails"] == 1 and bericht["funde"] == 1
    assert u.mail.gerendert[0]["funde"] == ["f-1"]
    assert u.mail.gerendert[0]["details"] == {"f-1": {"id": "f-1"}}
    assert u.mail.gerendert[0]["link"] == "link:a1:l.test@redaktion.example"
    assert u.mail.gesendet[0]["an"] == "l.test@redaktion.example"
    assert u.abo()["zustellung"]["geliefert"] == {"f-1": "2026-10-12T07:00:00+00:00"}
    # Zweiter Lauf: nichts Neues, keine Mail.
    u()
    assert len(u.mail.gesendet) == 1


def test_ohne_neue_funde_keine_mail_aber_ein_gesunder_lauf(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-2", bestand=True)])
    bericht = u()
    assert bericht["mails"] == 0 and bericht["fehler"] == [] and u.mail.gesendet == []
    assert lauf_mod.lauf_gesund(bericht)


def test_versandfehler_vermerkt_nichts(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    bericht = u(mail=MailDoppel(scheitert=True))
    assert bericht["fehler"] and not lauf_mod.lauf_gesund(bericht)
    assert u.abo()["zustellung"]["geliefert"] == {}
    assert len(u().get("fehler")) == 0 and len(u.mail.gesendet) == 1


def test_kill_switch_unterdrueckt_still(tmp_path, monkeypatch):
    monkeypatch.setenv("STORYALARM_ABO_SUPPRESS", "1")
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    bericht = u()
    assert u.mail.gesendet == [] and bericht["fehler"] == [] and bericht["mails"] == 0
    assert u.abo()["zustellung"]["geliefert"] == {}


def test_vor_sieben_uhr_wartet_sofort(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    u(jetzt=datetime.datetime(2026, 10, 12, 4, 30, tzinfo=UTC))  # 6:30 MESZ
    assert u.mail.gesendet == []


def test_woche_nur_im_slot_und_einmal(tmp_path):
    w = abo(takt={"art": "woche", "wochentag": 1, "stunde": 9})
    u = Umgebung(tmp_path, [w], [fund("f-1")])
    u(jetzt=datetime.datetime(2026, 10, 12, 6, 0, tzinfo=UTC))   # 8 Uhr: zu früh
    assert u.mail.gesendet == []
    u(jetzt=datetime.datetime(2026, 10, 12, 7, 0, tzinfo=UTC))   # 9 Uhr
    assert len(u.mail.gesendet) == 1
    u.index["melle"]["funde"].append(fund("f-9"))
    u(jetzt=datetime.datetime(2026, 10, 12, 8, 0, tzinfo=UTC))   # 10 Uhr: Slot bedient
    assert len(u.mail.gesendet) == 1


def test_pausierte_und_andere_abos_bleiben_still(tmp_path):
    u = Umgebung(tmp_path, [abo(aktiv=False), {"id": "g1", "typ": "gremium",
                                               "email": "x@redaktion.example"}], [fund("f-1")])
    assert u()["mails"] == 0 and u.mail.gesendet == []


def test_unlesbarer_oder_leerer_index_ist_ein_fehler_ohne_mail(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    u.index["melle"] = RuntimeError("403")
    bericht = u()
    assert bericht["fehler"] and u.mail.gesendet == [] and u.journal.objekte == []
    u.index["melle"] = None
    assert u()["fehler"]
    u.index["melle"] = {"v": 1, "funde": []}
    assert u()["fehler"]


def test_dry_run_und_testlauf_vermerken_nichts(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    bericht = u(dry_run=True)
    assert bericht["mails"] == 1 and u.mail.gesendet == []
    assert u.abo()["zustellung"]["geliefert"] == {} and u.journal.objekte == []
    u(an="test@inbox.example", jetzt=datetime.datetime(2026, 10, 12, 3, 0, tzinfo=UTC))
    # Der Testlauf geht auch außerhalb des Takts und an die Testadresse.
    assert [m["an"] for m in u.mail.gesendet] == ["test@inbox.example"]
    assert u.abo()["zustellung"]["geliefert"] == {} and u.journal.objekte == []


def test_dry_run_legt_die_mail_als_html_ab(tmp_path):
    u = Umgebung(tmp_path, [abo()], [fund("f-1")])
    u(dry_run=True, html_ordner=tmp_path / "html")
    (datei,) = (tmp_path / "html").iterdir()
    assert datei.read_text(encoding="utf-8") == "<p>html</p>"


def test_idempotenz_kennung_ist_stabil(tmp_path):
    a = lauf_mod.versandkennung("L.Test@redaktion.example ", "a1", ["f-2", "f-1"])
    assert a == lauf_mod.versandkennung("l.test@redaktion.example", "a1", ["f-1", "f-2"])
    assert a != lauf_mod.versandkennung("l.test@redaktion.example", "a1", ["f-1"])
    assert a.startswith("storyalarm-")


def test_versand_journal_je_lauf_auch_ohne_mail(tmp_path):
    u = Umgebung(tmp_path, [abo(), abo("a2", email="abnahme-claude@redaktion.example")],
                 [fund("f-1")])
    u()
    (obj,) = u.journal.objekte
    assert obj["quelle"] == "storyalarm-abo-lauf"
    (ev,) = obj["events"]
    assert ev["art"] == "versand"
    assert ev["detail"] == {"mails": 1, "empfaenger": 1, "dokumente": 1,
                            "mails_storyalarm": 1, "empfaenger_storyalarm": 1,
                            "dokumente_storyalarm": 1}
    u2 = Umgebung(tmp_path / "zwei", [abo()], [fund("f-2", bestand=True)])
    u2()
    assert u2.journal.objekte[0]["events"][0]["detail"]["mails"] == 0


def test_deadman_pingt_nur_bei_gesundem_lauf(monkeypatch):
    pings = []
    monkeypatch.setattr(lauf_mod.hc, "ping_success", pings.append)
    lauf_mod.deadman({"fehler": [("index", "leer")]})
    lauf_mod.deadman({"fehler": []})
    assert pings == ["storyalarm_abos"]


# ---------------------------------------------------------------------------
# Die anderen Läufe überspringen den Typ
# ---------------------------------------------------------------------------
def test_themen_lauf_ueberspringt_storyalarm_abos():
    """Ohne Guard liefe ein Storyalarm-Abo im Themen-Zweig: `regel` fehlt, das
    Urteil liefe gegen nichts."""
    import abo_lauf
    from test_abo_lauf import JournalDoppel as ThemenJournal
    from test_abo_lauf import MailDoppel as ThemenMail
    from test_abo_lauf import SpeicherDoppel as ThemenSpeicher

    aufrufe = []
    post = ThemenMail()
    bericht = abo_lauf.lauf(
        ThemenSpeicher([abo()]), korpus=lambda: [],
        durchlaufen=lambda regel, alle: aufrufe.append(regel) or {"treffer": [{"id": "x"}]},
        suche_person=lambda n: [], ereignisse=lambda: [], mail=post, jetzt=JETZT,
        journal=ThemenJournal())
    assert aufrufe == [] and post.gesendet == [] and bericht["fehler"] == []
    assert bericht["abos"] == 0


def test_gremien_lauf_ueberspringt_storyalarm_abos(tmp_path):
    import abo_gremien_lauf
    import abo_gremien_stand
    from test_abo_gremien_lauf import MailDoppel as GremienMail
    from test_abo_gremien_lauf import SpeicherDoppel as GremienSpeicher
    from test_abo_gremien_lauf import JournalDoppel as GremienJournal
    from test_abo_gremien import sitzung, vorlage

    class Quelle:
        sitzungen = [sitzung()]
        vorlagen = [vorlage()]

        def fuer_abo(self, abo, heute):
            raise AssertionError("Storyalarm-Abo im Gremien-Lauf")

    post = GremienMail()
    bericht = abo_gremien_lauf.lauf(
        GremienSpeicher([abo()]), abo_gremien_stand.LokalerStand(tmp_path / "st"),
        quelle=Quelle, mail=post, jetzt=JETZT, journal=GremienJournal())
    assert bericht["abos"] == 0 and bericht["fehler"] == [] and post.gesendet == []
