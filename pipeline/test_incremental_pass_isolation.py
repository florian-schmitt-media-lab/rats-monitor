"""Test: die Pässe einer Kommune (Vorlagen, Protokolle) sind entkoppelt.

Bisher lagen Vorlagen- und Protokoll-Pass einer Kommune im SELBEN try-Block:
warf der Vorlagen-Pass (z.B. eine Sperrseite), wurde der Protokoll-Pass
übersprungen. `_run_passes` führt beide als getrennte
Fehler-Domänen aus; der Deadman-Erfolgs-Ping (im Aufrufer) darf nur feuern, wenn
ALLE Pässe der Kommune fehlerfrei liefen.
"""
import pathlib

import scrape_incremental as SI


def test_beide_paesse_ok_summiert_und_pingbar():
    calls = []
    def vorlagen(): calls.append("v"); return (2, [], [{"id": 1}])
    def protokolle(): calls.append("p"); return (3, [])           # 2-Tupel (keine recs)
    ok, up, errs, recs = SI._run_passes([("Stadt", vorlagen), ("Stadt", protokolle)])
    assert ok is True
    assert calls == ["v", "p"]
    assert up == 5
    assert errs == []
    assert recs == [{"id": 1}]


def test_fehler_im_ersten_pass_ueberspringt_zweiten_nicht():
    calls = []
    def vorlagen(): calls.append("v"); raise RuntimeError("Zugriff durch WAF blockiert")
    def protokolle(): calls.append("p"); return (3, [("doc", "download fehlgeschlagen")])
    ok, up, errs, recs = SI._run_passes([("Stadt", vorlagen), ("Stadt", protokolle)])
    assert "p" in calls                       # zweiter Pass lief trotz Fehler im ersten
    assert ok is False                        # Gesamtlauf nicht ok -> kein Deadman-Ping
    assert up == 3                            # Ertrag des zweiten Passes zählt weiter
    assert any("WAF" in repr(e) for _, e in errs)
    assert ("doc", "download fehlgeschlagen") in errs


def test_fehler_nur_im_zweiten_pass():
    def vorlagen(): return (1, [], [{"id": 9}])
    def protokolle(): raise RuntimeError("boom")
    ok, up, errs, recs = SI._run_passes([("Stadt", vorlagen), ("Stadt", protokolle)])
    assert ok is False
    assert up == 1
    assert recs == [{"id": 9}]
    assert any("boom" in repr(e) for _, e in errs)


def test_markup_pass_laeuft_zwischen_volltext_und_zusammenfassungen():
    """Reihenfolge ist keine Kosmetik, sondern die Datenabhängigkeit.

    Der Volltext-Pass bringt die neue Vorlage überhaupt erst in den Index, der
    Markup-Pass baut daraus das Sidecar, und der Summaries-Pass liest es. Rutscht
    Markup hinter Summaries, fasst der Stundenlauf jede neue Vorlage eine Stunde
    zu früh ohne Auszeichnung zusammen — und holt das nie nach, weil eine
    vorhandene Zusammenfassung nicht erneuert wird.
    """
    # Seit dem 16.09.2026 stehen die fuenf teuren Paesse in `nachlauf.py`; die
    # Datenabhaengigkeit ist beim Umzug dieselbe geblieben.
    import nachlauf
    namen = [name for name, _ in nachlauf.PAESSE]
    assert namen.index("Fulltext-Index") < namen.index("Markup") < namen.index("Summaries")


def test_markup_pass_pingt_seinen_deadman_nur_bei_gesundem_lauf():
    """Der Deadman ist das einzige Signal, das den Markup-Pass verlässt.

    Der Erfolgs-Ping hängt ausschließlich am Urteil `lauf_gesund` — nicht daran,
    dass der Pass nicht abgestürzt ist. Liefert der Extraktor zwar Text, aber nie
    mehr eine Auszeichnung, sähe der Lauf gesund aus und die Zusammenfassungen
    würden still schlechter.

    (Der ursprüngliche Anlass, "total_err ist nach dem Fertig-Block eine tote
    Liste", ist mit dem Umzug nach `nachlauf.py` entfallen: der Nachlauf-Job
    berichtet die Fehler seiner Pässe am Ende. Der Deadman bleibt trotzdem das
    Signal, das jemanden erreicht — ein Log liest niemand.)
    """
    quelle = pathlib.Path("nachlauf.py").read_text(encoding="utf-8")
    block = quelle[quelle.index("def _markup("):quelle.index("def _summaries(")]
    assert 'hc.ping_success("markup")' in block
    assert 'stats["gesund"]' in block
