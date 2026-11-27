"""Stundenlauf und Portal-Sperre (portal_sperre.py).

Sperrt ein Portal jede Anfrage, darf der Stundenlauf nicht weiter jede Stunde
anfragen, auch nicht über den Protokoll-Pass oder den Retry am Laufende. Es gilt:
eine Sperre bricht die Kommune sofort ab (kein zweiter Pass, kein Retry) und wird
vermerkt; ein pausierter Slug wird gar nicht erst angefragt.
"""
from datetime import datetime, timedelta, timezone

import adapter_allrisnet as AN
import portal_sperre as PS
import scrape_incremental as SI
from test_incremental_retry import _patch_main
from tests import portal_cfgs as PC
import pytest


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    """Birkenhain und Rosenhagen sind Fantasie-Testportale; ihre cfgs kommen aus
    tests/portal_cfgs.py."""
    PC.einsetzen(monkeypatch, AN)


def _gesperrt():
    raise AN.PortalGesperrt("[Stadt Birkenhain] Portal sperrt: Zu viele Zugriffe")


def test_sperre_bricht_die_kommune_ab_ohne_retry_und_wird_vermerkt(monkeypatch):
    vermerkt, zweiter = [], []
    monkeypatch.setattr(SI.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))

    failed = []
    ok, _, errors, _ = SI._run_passes(
        [("Stadt Birkenhain", _gesperrt),
         ("Stadt Birkenhain", lambda: zweiter.append(1) or (0, []))],
        failed_out=failed, slug="allrisnetj")

    assert ok is False
    assert zweiter == []                 # kein zweiter Request an das gesperrte Portal
    assert failed == []                  # und kein Retry am Laufende
    assert vermerkt == ["allrisnetj"]
    assert "Zu viele Zugriffe" in errors[0][1]


def test_pausierter_slug_wird_nicht_angefragt_und_nicht_gepingt(monkeypatch):
    pings, merged, angefragt = [], [], []
    _patch_main(monkeypatch, pings, merged)
    jetzt = datetime.now(timezone.utc)
    stand = PS.vermerke({}, "allrisnetj", "Zu viele Zugriffe", jetzt - timedelta(hours=1))
    monkeypatch.setattr(SI.portal_sperre, "laden", lambda s3: stand)
    monkeypatch.setattr(SI, "html_vorlagen_incremental",
                        lambda cfg, *a, **k: angefragt.append(cfg["slug"]) or (0, [], []))

    SI.main(["--slug", "allrisnetj", "--slug", "allrisneth"])

    assert angefragt == ["allrisneth"]
    assert "allrisnetj" not in pings       # der Slug-Deadman bleibt rot: das ist das Signal
    assert "allrisneth" in pings


def test_gesunde_kommune_mit_vermerk_hebt_die_sperre_auf(monkeypatch):
    pings, merged, aufgehoben = [], [], []
    _patch_main(monkeypatch, pings, merged)
    alt = datetime.now(timezone.utc) - timedelta(days=3)
    monkeypatch.setattr(SI.portal_sperre, "laden",
                        lambda s3: PS.vermerke({}, "allrisnetj", "x", alt))
    monkeypatch.setattr(SI.portal_sperre, "aufheben",
                        lambda s3, slug: aufgehoben.append(slug))

    SI.main(["--slug", "allrisnetj", "--slug", "allrisneth"])

    assert aufgehoben == ["allrisnetj"]    # nur, wer vermerkt war
    assert "allrisnetj" in pings


def test_geschluckte_sperre_im_pool_pass_bricht_die_kommune_ab(monkeypatch):
    """Die Pool-Pässe fangen die Ausnahme je Fetch als Einzelfehler und kehren
    normal zurück. Der Befund aus `portal_block` holt sie nach dem Pass ein."""
    import portal_block
    vermerkt, zweiter = [], []
    monkeypatch.setattr(SI.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))
    portal_block.merken("alt.example", "von der vorigen Kommune")

    def pool_pass():
        portal_block.merken("allrisnet-j.example.org", "Zu viele Zugriffe")
        return (0, [("vo", "PortalGesperrt geschluckt")], [])

    failed = []
    ok, _, errors, _ = SI._run_passes(
        [("Stadt Birkenhain", pool_pass),
         ("Stadt Birkenhain", lambda: zweiter.append(1) or (0, []))],
        failed_out=failed, slug="allrisnetj")

    assert ok is False
    assert zweiter == [] and failed == []
    assert vermerkt == ["allrisnetj"]
    assert "Zu viele Zugriffe" in errors[-1][1]
    assert "von der vorigen Kommune" not in errors[-1][1]
    portal_block.vergessen()


def test_ohne_befund_laeuft_der_naechste_pass(monkeypatch):
    import portal_block
    portal_block.merken("alt.example", "von der vorigen Kommune")
    ok, _, errors, _ = SI._run_passes([("A", lambda: (1, [])), ("A", lambda: (1, []))])
    assert ok is True and errors == []
