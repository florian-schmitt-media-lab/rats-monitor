"""Test: ein durch ein Gate blockierter Lauf wird als Fehler gewertet.

Ein Adapter, der Abruffehler zu einer leeren Liste schluckt, liefe sonst ohne
Exception durch -> ping_success() -> Deadman bliebe grün.
_fail_if_gate_blocked() erzwingt den except-Zweig.
"""
import pytest
import scrape_incremental as SI


class _FakeSession:
    def __init__(self, blocked=None):
        if blocked is not None:
            self._gate_blocked = blocked


def test_wirft_wenn_session_gate_blockiert():
    with pytest.raises(RuntimeError):
        SI._fail_if_gate_blocked(_FakeSession(blocked="waf"), "Musterstadt")


def test_wirft_nicht_bei_normaler_session():
    # kein _gate_blocked -> kein Fehler
    SI._fail_if_gate_blocked(_FakeSession(), "Musterstadt")
