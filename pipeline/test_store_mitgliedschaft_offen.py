"""Eine laufende Mitgliedschaft muss ein gespeichertes Ende-Datum aufheben koennen.

Hintergrund: `UNIQUE(person_id, gremium_id, rolle)` faltet mehrere Amtsperioden
derselben Rolle zu EINER Zeile. Mit `bis=COALESCE(excluded.bis, alt)` gewann dabei
immer das Ende-Datum, egal in welcher Reihenfolge die Perioden ankamen -> amtierende
Ratsmitglieder galten als historisch. Eine DATIERTE Quelle
(`von` gesetzt, `bis` leer) sagt "laeuft" und muss das Ende loeschen; eine Quelle
ohne Datumsangaben (etwa Session) darf weiterhin nichts leeren.
"""
import store


def _fresh():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "A"})
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "g1", "name": "Rat"})
    return conn


def _bis(conn):
    return conn.execute("SELECT bis FROM mitgliedschaften").fetchone()["bis"]


def test_datierte_offene_periode_hebt_das_ende_auf():
    conn = _fresh()
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2016-11-01", bis="2021-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01")
    conn.commit()
    assert _bis(conn) is None


def test_quelle_ohne_datum_leert_nichts():
    conn = _fresh()
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2016-11-01", bis="2021-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", last_seen="2026-08-12")
    conn.commit()
    assert _bis(conn) == "2021-10-31"


def test_mehrere_perioden_setzen_beginn_und_ende_aus_der_quelle():
    """Gefaltete Perioden (ALLRIS Lindenfeld) sind eine vollständige Aussage:
    kein einzelner Beginn, und offen, solange eine Periode läuft. Ein alter Lauf,
    der nur die erste Periode las, hinterließ Beginn und Ende dieser Periode."""
    conn = _fresh()
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2006-11-01", bis="2011-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", perioden=3)
    conn.commit()
    zeile = conn.execute("SELECT von, bis FROM mitgliedschaften").fetchone()
    assert (zeile["von"], zeile["bis"]) == (None, None)
