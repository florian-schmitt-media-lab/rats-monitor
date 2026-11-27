"""Personen-Scrape ALLRIS net: eine Sperre mitten im Lauf kippt die Kommune.

Als Einzelfehler je Gremium geschluckt, endete Birkenhain mit leeren
Mitgliederlisten als „ok", und der Personen-Job höbe den Sperr-Vermerk auf.
"""
from unittest import mock

import pytest

import adapter_allrisnet as AN
import scrape_stammdaten as SS


def test_sperre_bei_den_mitgliedern_wirft_durch(monkeypatch):
    monkeypatch.setattr(SS, "make_session", lambda: object())
    monkeypatch.setattr(SS, "ALLRISNET_PAUSE", 0)
    monkeypatch.setattr(SS.store, "connect", lambda *a, **k: mock.MagicMock())
    monkeypatch.setattr(SS.adapter_allrisnet, "list_gremien",
                        lambda s, cfg: [{"source_id": "1", "name": "Rat"}])

    def gesperrt(s, cfg, gid):
        raise AN.PortalGesperrt("[T] Portal sperrt: Zu viele Zugriffe")

    monkeypatch.setattr(SS.adapter_allrisnet, "list_mitglieder", gesperrt)

    with pytest.raises(AN.PortalGesperrt):
        SS.scrape_gremien_allrisnet({"slug": "allrisnetj", "stadt": "T"}, workers=1)
