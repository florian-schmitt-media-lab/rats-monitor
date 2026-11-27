"""Stundenlauf in drei parallelen Gruppen nach RIS-Familie (seit 2026-09-23).

A = OParl + SessionNet + gremien.info, B = regisafe, C = ALLRIS classic,
D = ALLRIS net. Eine neue Kommune fällt über ihre Familie von selbst in eine
Gruppe; eine Familie ohne Kommune läuft leer durch.
"""

import pytest

import scrape_incremental as SI


def _alle_slugs():
    return [s for reg in SI._REGISTRIES for s in reg]


def test_jede_registry_liegt_in_genau_einer_gruppe():
    zugeordnet = [ad.CITIES for g in SI.GRUPPEN.values() for ad in g]
    assert len(zugeordnet) == len(SI._REGISTRIES)
    assert {id(r) for r in zugeordnet} == {id(r) for r in SI._REGISTRIES}


def test_gruppen_sind_disjunkt_und_vollstaendig():
    je = {g: set(SI.gruppen_slugs(g)) for g in SI.GRUPPEN}
    assert set().union(*je.values()) == set(_alle_slugs())
    assert sum(len(v) for v in je.values()) == len(_alle_slugs())


def test_gruppe_c_ist_allris_classic_und_d_allris_net():
    """Seit 2026-10-01 getrennt (Messung in docs/infra.md, Laufzeit-Budget)."""
    assert SI.parse_args(["--gruppe", "c"]).slugs == list(SI.AL.CITIES)
    assert SI.parse_args(["--gruppe", "d"]).slugs == list(SI.AN.CITIES)


def test_gruppe_und_slug_schliessen_sich_aus():
    with pytest.raises(SystemExit):
        SI.parse_args(["--gruppe", "a", "--slug", "melle"])


def test_unbekannte_gruppe_ist_ein_fehler():
    with pytest.raises(SystemExit):
        SI.parse_args(["--gruppe", "x"])


def test_ohne_auswahl_ist_ein_fehler():
    """Der Job-Default (`scrape_incremental.py` ohne Args) scrapte seriell alle
    60 Kommunen, am Budget-Rand und neben den drei Gruppen doppelt. Ein Vollauf
    muss ausdrücklich `--alle` sagen."""
    with pytest.raises(SystemExit):
        SI.parse_args([])


def test_alle_ist_der_ausdrueckliche_vollauf():
    args = SI.parse_args(["--alle"])
    assert args.slugs == [] and args.gruppe is None
    with pytest.raises(SystemExit):
        SI.parse_args(["--alle", "--gruppe", "a"])
    with pytest.raises(SystemExit):
        SI.parse_args(["--alle", "--slug", "melle"])


def test_leere_gruppe_faellt_nicht_auf_alle_kommunen(monkeypatch):
    """Eine Familie ohne eingetragene Kommune bleibt als Gruppe stehen. Ihr
    Stundenlauf darf dann nichts anfragen; leere Slugs hießen sonst „alle"."""
    leer = type("Leer", (), {"CITIES": {}})
    monkeypatch.setitem(SI.GRUPPEN, "b", (leer,))
    angefasst = []
    monkeypatch.setattr(SI.s3util, "get_client", lambda: angefasst.append(1))
    assert SI.main(["--gruppe", "b"]) == 0
    assert angefasst == []


def test_lauf_plan_je_auswahl():
    """Gruppe und Vollauf sind Stundenläufe mit eigenem Wächter-Stand. Ein
    Teillauf mit `--slug` ist ein Backfill mit weitem Fenster und eigenem
    Timeout: gegen 3.000 s gemessen mailte der Laufzeit-Wächter ab 2.250 s, sein
    365-Tage-Listing schlösse eine offene Leerphase als „gefüllt", und der
    Ping-Wächter meldete die fehlenden HC_PING_* des Einmal-Jobs."""
    assert SI.lauf_plan(SI.parse_args(["--gruppe", "c"])) == {
        "lauf": "incremental-c", "stundenlauf": True}
    assert SI.lauf_plan(SI.parse_args(["--alle"])) == {
        "lauf": "incremental-alle", "stundenlauf": True}
    assert SI.lauf_plan(SI.parse_args(["--slug", "melle"])) == {
        "lauf": None, "stundenlauf": False}


def test_only_new_und_slug_lassen_sich_weiter_kombinieren():
    """Nur `--gruppe` schließt die anderen Auswahlen aus; `--only-new` plus
    `--slug` war schon vorher erlaubt (Backfill-Rezepte)."""
    args = SI.parse_args(["--only-new", "--slug", "melle"])
    assert args.slugs[0] == "melle" and len(args.slugs) > 1


def test_gruppe_und_only_new_schliessen_sich_aus():
    with pytest.raises(SystemExit):
        SI.parse_args(["--gruppe", "b", "--only-new"])


def test_jede_gruppe_hat_ihren_stand_in_den_waechtern():
    """Laufzeit- und Ping-Wächter führen ihre Läufe als eigene Liste (ein
    Import von scrape_incremental wäre zirkulär); eine neue Gruppe ohne
    Eintrag fehlte still im Statusdruck."""
    import laufzeit
    import pingwache
    for g in SI.GRUPPEN:
        assert f"incremental-{g}" in laufzeit.LAEUFE, g
        assert f"incremental-{g}" in pingwache.LAEUFE, g


def test_setup_gcp_plant_genau_die_gruppen_mit_kommunen_ein():
    """Ein Scheduler für eine leere Gruppe weckt nur den Leerlauf-Wächter, eine
    fehlende Gruppe lässt ihre Kommunen still liegen."""
    import re
    from pathlib import Path
    import scrape_incremental as S
    text = (Path(__file__).resolve().parent.parent / "scripts" / "setup_gcp.sh").read_text(encoding="utf-8")
    aktiv = set(re.search(r'^GRUPPEN_AKTIV="([^"]*)"', text, re.M).group(1).split())
    leer = set(re.search(r'^GRUPPEN_LEER="([^"]*)"', text, re.M).group(1).split())
    assert aktiv == {g for g in S.GRUPPEN if S.gruppen_slugs(g)}
    assert leer == set(S.GRUPPEN) - aktiv
