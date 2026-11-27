"""Tests für den Portal-Sperre-Merker (portal_sperre.py).

Sperrt ein Portal jede Anfrage („Zu viele Zugriffe aus Ihrem Netzwerk"), darf
der Stundenlauf nicht weiter stündlich anfragen, sonst hielte er eine
Rate-Sperre womöglich selbst am Leben. Nach einer Sperre pausieren deshalb alle
Jobs den Slug; nach der Pause probt der nächste Lauf mit einem einzigen Abruf.
"""
from datetime import datetime, timedelta, timezone

import portal_sperre as PS

T0 = datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc)


def test_nach_einer_sperre_ist_der_slug_einen_tag_pausiert():
    stand = PS.vermerke({}, "allrisnetj", "Zu viele Zugriffe", T0)

    assert PS.pausiert(stand, "allrisnetj", T0 + timedelta(hours=23))
    assert not PS.pausiert(stand, "allrisnetj", T0 + timedelta(hours=25))
    assert not PS.pausiert(stand, "melle", T0)


def test_jede_weitere_gesperrte_probe_verdoppelt_die_pause_bis_zur_woche():
    stand = {}
    for i in range(6):
        stand = PS.vermerke(stand, "allrisnetj", "Zu viele Zugriffe", T0)
    eintrag = stand["allrisnetj"]

    assert eintrag["fehlversuche"] == 6
    assert PS.pause_stunden({"fehlversuche": 1}) == 24
    assert PS.pause_stunden({"fehlversuche": 3}) == 96
    assert PS.pause_stunden(eintrag) == 168          # gedeckelt: wöchentliche Probe


def test_seit_bleibt_beim_ersten_sperrtag():
    stand = PS.vermerke({}, "allrisnetj", "x", T0)
    stand = PS.vermerke(stand, "allrisnetj", "x", T0 + timedelta(days=2))

    assert stand["allrisnetj"]["seit"] == T0.isoformat(timespec="seconds")


def test_kaputter_stand_pausiert_nie():
    # Fail-open: lieber eine Probe zu viel als eine Kommune, die still ausfällt.
    assert not PS.pausiert({"allrisnetj": {"letzte_probe": "gestern"}}, "allrisnetj", T0)
    assert not PS.pausiert({"allrisnetj": "kaputt"}, "allrisnetj", T0)
    assert not PS.pausiert(None, "allrisnetj", T0)


def test_aufheben_entfernt_nur_den_eigenen_slug():
    stand = PS.vermerke(PS.vermerke({}, "allrisnetj", "x", T0), "allrisneth", "y", T0)

    neu = PS.hebe_auf(stand, "allrisnetj")

    assert set(neu) == {"allrisneth"}
    assert PS.hebe_auf(neu, "allrisnetj") is None      # nichts zu tun -> kein Write


def test_verunstalteter_stand_pausiert_nie_und_wirft_nicht():
    # Der Vermerk wird im Zweifel von Hand bearbeitet (docs/alarme.md). Ein
    # Tippfehler darf keinen der drei Jobs beim Start umbringen.
    probe = T0.isoformat()
    assert not PS.pausiert({"allrisnetj": {"letzte_probe": probe, "fehlversuche": "x"}},
                           "allrisnetj", T0 + timedelta(hours=25))
    assert PS.pausiert({"allrisnetj": {"letzte_probe": probe, "fehlversuche": "x"}},
                       "allrisnetj", T0 + timedelta(hours=1))
    assert not PS.pausiert([1], "allrisnetj", T0)


class _Bucket:
    """Fake für s3util.get_json/cas_update: ein Stand, CAS ohne Konflikt."""
    def __init__(self, stand=None, kaputt=False):
        self.stand, self.kaputt = stand, kaputt


def _fake_s3util(monkeypatch):
    import s3util

    def get_json(b, key, default=None):
        if b.kaputt:
            raise OSError("GCS weg")
        return b.stand if b.stand is not None else default

    def cas_update(b, key, mutator, default=None, **kw):
        if b.kaputt:
            raise OSError("GCS weg")
        neu = mutator(b.stand if b.stand is not None else default)
        if neu is not None:
            b.stand = neu
        return neu

    monkeypatch.setattr(s3util, "get_json", get_json)
    monkeypatch.setattr(s3util, "cas_update", cas_update)


def test_laden_liefert_bei_liste_oder_fehler_einen_leeren_stand(monkeypatch):
    _fake_s3util(monkeypatch)
    assert PS.laden(_Bucket(stand=[1, 2])) == {}
    assert PS.laden(_Bucket(kaputt=True)) == {}


def test_aufheben_mailt_genau_einmal_und_nur_fuer_vermerkte(monkeypatch):
    import notify_captcha
    _fake_s3util(monkeypatch)
    mails = []
    monkeypatch.setattr(notify_captcha, "_send",
                        lambda to, betreff, h, t: mails.append(betreff) or True)
    b = _Bucket(stand=PS.vermerke({}, "allrisnetj", "x", T0))

    PS.aufheben(b, "allrisnetj")
    PS.aufheben(b, "allrisnetj")            # zweiter Job, gleiches Ende der Sperre
    PS.aufheben(b, "melle")               # nie vermerkt

    assert b.stand == {}
    assert len(mails) == 1 and "allrisnetj" in mails[0]


def test_shells_ueberleben_einen_kaputten_bucket(monkeypatch):
    _fake_s3util(monkeypatch)
    PS.vermerken(_Bucket(kaputt=True), "allrisnetj", "x")
    PS.aufheben(_Bucket(kaputt=True), "allrisnetj")


def test_vermerken_schreibt_in_den_bucket(monkeypatch):
    _fake_s3util(monkeypatch)
    b = _Bucket()
    PS.vermerken(b, "allrisnetj", "Zu viele Zugriffe", T0)
    assert PS.pausiert(b.stand, "allrisnetj", T0 + timedelta(hours=1))


def test_jede_sperre_aus_portal_block_ist_eine_sperre():
    """`portal_block` erkennt die Sperre am Abruf aller Adapter;
    ALLRIS net wirft dieselbe Klasse."""
    import adapter_allrisnet as AN
    import portal_block

    assert PS.ist_sperre(portal_block.PortalGesperrt("x"))
    assert AN.PortalGesperrt is portal_block.PortalGesperrt
    assert not PS.ist_sperre(RuntimeError("Zu viele Zugriffe"))
