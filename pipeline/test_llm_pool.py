"""Der geordnete Pool der LLM-Pässe (llm_pool.py).

Die drei Pässe (Kurzzusammenfassungen, Beschluss-Status, Sitzungsvorschau)
rufen das Modell je Item parallel, verarbeiten die Ergebnisse aber im
Hauptthread in Eingabereihenfolge. Diese Tests halten die Zusage fest, auf der
das beruht: Reihenfolge und Fehlerposition sind dieselben wie seriell.
"""
import threading
import time

import pytest

import llm_pool


def test_liefert_in_eingabereihenfolge_auch_wenn_spaetere_zuerst_fertig_sind():
    # Das erste Item braucht am längsten: fertig werden sie rückwärts.
    def langsam_vorn(i):
        time.sleep(0.05 * (3 - i))
        return i * 10

    with llm_pool.geordnet(langsam_vorn, [0, 1, 2], workers=3) as ergebnisse:
        assert list(ergebnisse) == [(0, 0), (1, 10), (2, 20)]


def test_laeuft_wirklich_parallel():
    # Drei Items warten aufeinander: seriell hinge das bis zum Timeout.
    sperre = threading.Barrier(3, timeout=2)

    def wartet(i):
        sperre.wait()
        return i

    with llm_pool.geordnet(wartet, [0, 1, 2], workers=3) as ergebnisse:
        assert [e for _, e in ergebnisse] == [0, 1, 2]


def test_ein_worker_ist_der_alte_serielle_lauf():
    # Seriell heisst: das nächste Item startet erst, wenn der Aufrufer das
    # vorige verarbeitet hat — wie in der alten for-Schleife.
    spur = []

    def fn(i):
        spur.append(f"fn{i}")
        return i

    with llm_pool.geordnet(fn, [0, 1, 2], workers=1) as ergebnisse:
        for i, _ in ergebnisse:
            spur.append(f"verarbeitet{i}")
    assert spur == ["fn0", "verarbeitet0", "fn1", "verarbeitet1",
                    "fn2", "verarbeitet2"]


def test_ausnahme_kommt_an_der_position_ihres_items():
    def fn(i):
        if i == 1:
            raise ValueError("kaputt")
        return i

    gesehen = []
    with pytest.raises(ValueError):
        with llm_pool.geordnet(fn, [0, 1, 2], workers=3) as ergebnisse:
            for i, e in ergebnisse:
                gesehen.append(i)
    # Item 0 ist verarbeitet, Item 2 nie: dieselbe Grenze wie seriell.
    assert gesehen == [0]


def test_abbruch_startet_keine_wartenden_items_mehr():
    gestartet = []

    def fn(i):
        gestartet.append(i)
        if i == 0:
            raise RuntimeError("Abbruch")
        time.sleep(0.2)
        return i

    with pytest.raises(RuntimeError):
        with llm_pool.geordnet(fn, list(range(10)), workers=2) as ergebnisse:
            for _ in ergebnisse:
                pass
    # Laufende Items dürfen zu Ende laufen, wartende werden nicht mehr bezahlt:
    # zwei Worker haben höchstens Item 0, 1 und je ein Nachrücker angefasst.
    assert len(gestartet) <= 4


def test_leere_eingabe():
    with llm_pool.geordnet(lambda i: i, [], workers=4) as ergebnisse:
        assert list(ergebnisse) == []


@pytest.mark.parametrize("env, erwartet", [
    ({}, 6),
    ({"WORKERS": "3"}, 3),
    ({"WORKERS": "3", "LLM_WORKERS": "1"}, 1),
    ({"LLM_WORKERS": "0"}, 1),
    ({"LLM_WORKERS": "50"}, llm_pool.OBERGRENZE),
    ({"LLM_WORKERS": "quatsch"}, 6),
])
def test_workers_aus_der_umgebung(env, erwartet):
    assert llm_pool.workers_aus(env) == erwartet
