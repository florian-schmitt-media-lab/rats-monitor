"""Gemeinsame Test-Riegel.

Die echte `ratsmonitor.db` gibt es nur auf dem Mac. Ein Test, der sie still
mitbenutzt, ist lokal grün und in CI rot, und CI entscheidet über den Deploy
(d771f36, 2026-09-29: `scrape_slug` lief in CI auf eine leere Datei ohne
Tabellen). Der Riegel macht den Test schon lokal rot.
"""
import os
import sqlite3

import pytest

_ECHTE_DB = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          "ratsmonitor.db"))


@pytest.fixture(autouse=True)
def _keine_echte_db(monkeypatch):
    original = sqlite3.connect

    def connect(database, *a, **k):
        if isinstance(database, (str, os.PathLike)) and \
                os.path.realpath(os.fspath(database)) == _ECHTE_DB:
            raise AssertionError(
                "Test greift auf die echte ratsmonitor.db zu, die es in CI nicht gibt. "
                "store.connect(':memory:') bzw. eine tmp_path-DB verwenden.")
        return original(database, *a, **k)

    monkeypatch.setattr(sqlite3, "connect", connect)


@pytest.fixture(autouse=True)
def _robots_ohne_netz(monkeypatch):
    """Kein Test liest eine echte robots.txt: `_holen` antwortet „404" (keine
    robots.txt, alles erlaubt). Tests, die Regeln brauchen, ersetzen `_holen`
    selbst (test_robots_txt.py)."""
    import robots_txt
    robots_txt.zuruecksetzen()
    monkeypatch.setattr(robots_txt, "_holen", lambda url: (404, ""))
    yield
    robots_txt.zuruecksetzen()


@pytest.fixture(autouse=True)
def _takt_ohne_mindestabstand(monkeypatch):
    """Tests mit Fake-Netz sollen nicht je Abruf eine Sekunde schlafen. Den
    Mindestabstand prüft test_takt.py selbst."""
    import takt
    monkeypatch.setattr(takt, "MINDESTABSTAND", 0.0)
    # Ein Crawl-delay aus einem robots-Test soll nicht in den nächsten Test schlafen.
    monkeypatch.setattr(takt, "_ABSTAND", {})
    monkeypatch.setattr(takt, "_LETZTER", {})


@pytest.fixture(autouse=True)
def _riegel_leer():
    """Der Riegel gesperrter Hosts gilt für den ganzen Prozess; je Test frisch."""
    import portal_block
    portal_block.zuruecksetzen()
    yield
    portal_block.zuruecksetzen()


@pytest.fixture(autouse=True)
def _retry_ohne_schlafen(monkeypatch):
    """Der Retry der bewachten Session wartet mindestens 1 s; Tests nicht."""
    monkeypatch.setattr("urllib3.util.retry.Retry.sleep", lambda self, response=None: None)
