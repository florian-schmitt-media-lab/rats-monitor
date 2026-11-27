"""Tests für das Archiv-Fenster des OParl-Adapters (`_list_since`).

Warum es diese Tests gibt: der Seiten-Deckel war bis 2026-08-26 hart auf 25
kodiert und wurde an KEINEN Aufrufer durchgereicht — die Schleife brach beim
Erreichen still ab, ohne Fehler und ohne Log. Im 30-Tage-Regelbetrieb (1-2
Seiten) fiel das nie auf; für den Archiv-Backfill (Musterstadt ab 2021-06-01
= 48 Seiten) hätte er zwei Drittel des Bestands verschluckt.

Kein Netz: die Fake-Session liefert die Seiten aus einer Liste.
"""
import pytest

import adapter_oparl as O
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


@pytest.fixture(autouse=True)
def _ohne_pause(monkeypatch):
    """Die Höflichkeitspause gegenüber der Quelle kostet in den Tests nur Zeit."""
    monkeypatch.setattr(O, "REQUEST_PAUSE", 0)


class _FakeResp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


class _FakeSession:
    """Liefert `seiten` (1-basiert) als OParl-Listenantworten; zählt die Abrufe."""

    def __init__(self, seiten):
        self.seiten = seiten
        self.geholt = []

    def get(self, url, timeout=None):
        import re
        m = re.search(r"[?&]page=(\d+)", url)
        page = int(m.group(1)) if m else 1
        self.geholt.append(page)
        return _FakeResp({"pagination": {"totalPages": len(self.seiten)},
                          "data": self.seiten[page - 1]})


def _seiten(*tage_je_seite):
    """Baut Listenseiten aus Datums-Listen: [['2021-01-01', ...], ...]."""
    return [[{"id": f"p{i}_{j}", "date": d} for j, d in enumerate(tage)]
            for i, tage in enumerate(tage_je_seite)]


# ---- Der Deckel darf nicht mehr still greifen -------------------------------
def test_der_seiten_deckel_ist_einstellbar_und_greift_nicht_mehr_still(capsys):
    # 6 Seiten, alle im Fenster -> mit Deckel 3 fehlen die drei ältesten.
    sess = _FakeSession(_seiten(["2021-01-01"], ["2021-02-01"], ["2021-03-01"],
                                ["2021-04-01"], ["2021-05-01"], ["2021-06-01"]))
    out = O._list_since(sess, "https://x/papers", "date", "2020-01-01", cap_pages=3)
    assert len(out) == 3
    # ... aber er sagt es. Ein stiller Abbruch sieht aus wie ein leeres Archiv.
    assert "Deckel" in capsys.readouterr().out


def test_ohne_deckel_argument_gilt_die_modul_konstante():
    sess = _FakeSession(_seiten(*[["2021-01-01"]] * 40))
    alt = O.MAX_LIST_PAGES
    O.MAX_LIST_PAGES = 4
    try:
        out = O._list_since(sess, "https://x/papers", "date", "2020-01-01")
    finally:
        O.MAX_LIST_PAGES = alt
    assert len(out) == 4


# ---- Vollscan: kein vorzeitiger Abbruch ------------------------------------
def test_regelbetrieb_bricht_bei_der_ersten_komplett_aelteren_seite_ab():
    # Seite 3 (jüngste) im Fenster, Seite 2 komplett älter -> Abbruch,
    # der Nachzügler auf Seite 1 wird NICHT mehr gesehen.
    sess = _FakeSession(_seiten(["2022-11-15"], ["2020-01-01"], ["2026-01-01"]))
    out = O._list_since(sess, "https://x/papers", "date", "2021-06-01")
    assert [r["date"] for r in out] == ["2026-01-01"]


def test_vollscan_liest_jede_seite_und_findet_den_nachzuegler():
    """Die OParl-Liste ist NICHT streng nach Datum sortiert, nur nach id.

    Hinter der ersten komplett älteren Seite kann noch ein Nachzügler liegen.
    Für den stündlichen Lauf ist der Frühabbruch trotzdem richtig (er spart fast
    alle Seitenabrufe); ein Archiv-Lauf darf ihn sich nicht leisten.
    """
    sess = _FakeSession(_seiten(["2022-11-15"], ["2020-01-01"], ["2026-01-01"]))
    out = O._list_since(sess, "https://x/papers", "date", "2021-06-01",
                        vollstaendig=True)
    assert sorted(r["date"] for r in out) == ["2022-11-15", "2026-01-01"]


def test_vollscan_ignoriert_den_seiten_deckel():
    """Der Deckel ist die Notbremse des Regelbetriebs, nicht des Archiv-Laufs.

    Sonst müsste jeder Backfill zwei Schalter richtig setzen — und ein
    vergessener zweiter Schalter kappte den Bestand wieder still."""
    sess = _FakeSession(_seiten(*[["2021-01-01"]] * 40))
    out = O._list_since(sess, "https://x/papers", "date", "2020-01-01",
                        cap_pages=3, vollstaendig=True)
    assert len(out) == 40


def test_vollstaendig_wird_bis_zu_den_listen_shells_durchgereicht():
    """`list_papers_since` & Co. müssen den Schalter annehmen — sonst ist er
    für den Backfill wertlos (die Shells sind die einzigen Aufrufer)."""
    import inspect
    for fn in (O.list_papers_since, O.list_meetings_since,
               O.rohe_meetings_since, O.termin_map_since):
        assert "vollstaendig" in inspect.signature(fn).parameters, fn.__name__
