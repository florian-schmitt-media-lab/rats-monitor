"""Der Nachlauf: die teuren Paesse, die frueher hinten am Stundenlauf hingen.

Warum sie ausgezogen sind (Florians Entscheidung vom 16.09.2026): getrennte
Fehler-Domaenen. Solange sie im Scrape-Job sassen, konnte eine Portal-Sperre beim
Scrapen die Zusammenfassungen mitreissen und umgekehrt — und wer das Budget
riss, verlor die spaeten Paesse kommentarlos, weil sie hinten stehen.
"""
import nachlauf


class _Pass:
    """Merkt sich, ob er lief — und wirft auf Wunsch."""

    def __init__(self, ergebnis, wirft=None):
        self.ergebnis, self.wirft, self.laeufe = ergebnis, wirft, 0

    def __call__(self, *a, **kw):
        self.laeufe += 1
        if self.wirft:
            raise self.wirft
        return self.ergebnis


def _stelle(monkeypatch, **abweichungen):
    """Alle fuenf Paesse durch Attrappen ersetzen; gibt sie zum Nachsehen zurueck."""
    standard = {
        "ftidx": {"db": "data/fulltext-a.db", "db_zst": "data/fulltext-a.db.zst", "db_size": 9},
        "build_markup": {"geschrieben": 1, "gesund": True},
        "summarize": {"generated": 1, "errors": 0},
        "beschluss_status": {"klassifiziert": 1, "errors": 0},
        "sitzungsvorschau": {"generated": 1, "errors": 0, "aus": False},
    }
    attrappen = {}
    for name, ergebnis in standard.items():
        p = _Pass(ergebnis, wirft=abweichungen.get(name))
        attrappen[name] = p
        monkeypatch.setattr(getattr(nachlauf, name), "run", p)
    monkeypatch.setattr(nachlauf, "_s3", lambda: object())
    monkeypatch.setattr(nachlauf.hc, "ping_success", lambda *a, **kw: None)
    monkeypatch.setattr(nachlauf.laufzeit, "melden", lambda **kw: None)
    return attrappen


def test_alle_fuenf_paesse_laufen(monkeypatch):
    a = _stelle(monkeypatch)
    assert nachlauf.main([]) == 0
    assert all(p.laeufe == 1 for p in a.values()), {n: p.laeufe for n, p in a.items()}


def test_ein_gescheiterter_pass_stoppt_die_anderen_nicht(monkeypatch):
    # Der Kern der Aufteilung: eigene Fehler-Domaene je Pass. Faellt OpenAI aus,
    # muessen Volltext-Index und Sitzungsvorschau trotzdem laufen.
    a = _stelle(monkeypatch, summarize=RuntimeError("OpenAI weg"))
    assert nachlauf.main([]) == 0
    assert a["ftidx"].laeufe == 1
    assert a["beschluss_status"].laeufe == 1
    assert a["sitzungsvorschau"].laeufe == 1


def test_die_fehler_der_spaeten_paesse_werden_berichtet(monkeypatch, capsys):
    # Im alten Aufbau war `total_err` ab dem "Fertig:"-Block eine tote Liste:
    # alles, was die spaeten Paesse anhaengten, hat nie jemand gelesen.
    _stelle(monkeypatch, summarize=RuntimeError("OpenAI weg"))
    nachlauf.main([])
    ausgabe = capsys.readouterr().out
    assert "Summaries" in ausgabe and "OpenAI weg" in ausgabe


def test_der_laufzeit_waechter_laeuft_auch_hier(monkeypatch):
    _stelle(monkeypatch)
    gesehen = []
    monkeypatch.setattr(nachlauf.laufzeit, "melden",
                        lambda **kw: gesehen.append(kw) or None)
    nachlauf.main([])
    assert gesehen and "dauer" in gesehen[0]
    # Eigener Stand: der Stundenlauf meldet je Gruppe unter anderem Namen.
    assert gesehen[0]["lauf"] == "nachlauf"


def test_der_scrape_lauf_traegt_die_teuren_paesse_nicht_mehr():
    # Gegenstueck zum Verdrahtungstest: die Paesse duerfen nicht versehentlich
    # an BEIDEN Stellen laufen, sonst zahlt Florian jede Zusammenfassung zweimal.
    import inspect
    import scrape_incremental
    quelle = inspect.getsource(scrape_incremental.main)
    for verboten in ("summarize.run(", "beschluss_status.run(",
                     "sitzungsvorschau.run(", "build_markup.run(", "ftidx.run("):
        assert verboten not in quelle, verboten


def test_volltext_pingt_nur_mit_komprimierter_kopie(monkeypatch):
    """Ohne passende zstd-Kopie im Manifest bleibt der Erfolgs-Ping aus: der
    Such-Dienst liefe sonst still mit ~20 s statt ~5 s Kaltstart (docs/alarme.md)."""
    pings = []
    _stelle(monkeypatch)
    monkeypatch.setattr(nachlauf.hc, "ping_success", lambda name, **kw: pings.append(name))
    monkeypatch.setattr(nachlauf.ftidx, "run",
                        lambda **kw: {"db": "data/fulltext-a.db", "db_zst": None, "db_size": None})
    assert nachlauf.main([]) == 0
    assert "fulltext_index" not in pings

    pings.clear()
    monkeypatch.setattr(nachlauf.ftidx, "run", lambda **kw: {
        "db": "data/fulltext-a.db", "db_zst": "data/fulltext-a.db.zst", "db_size": 9})
    nachlauf.main([])
    assert "fulltext_index" in pings
