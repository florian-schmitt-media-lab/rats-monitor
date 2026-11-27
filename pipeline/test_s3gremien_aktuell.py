"""gremien.json zeigt den AKTUELLEN Stand eines Gremiums, nicht seine Historie.

Hintergrund: OParl liefert die Mitgliedschafts-Historie Jahrzehnte zurueck. Der
Index uebernahm bisher jede Zeile der Tabelle `mitgliedschaften` -> im Popover
"Rat der Stadt Musterstadt" standen ein Vielfaches der Mitglieder, Personen
mehrfach (einmal je Rolle) und als Vorsitz eine laengst abgeloeste Ratsvorsitzende.
"""
import store
import s3gremien


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "g1", "name": "Rat der Stadt Musterstadt"})
    return conn


def _person(conn, source_id, name, nachname, fraktion=None):
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": source_id, "name": name, "nachname": nachname,
                               "fraktion": fraktion})


def test_beendete_mitgliedschaft_faellt_raus():
    conn = _conn()
    _person(conn, "1", "Anna Alt", "Alt", "CDU-Fraktion")
    _person(conn, "2", "Bernd Neu", "Neu", "CDU-Fraktion")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2016-11-01", bis="2021-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:2", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01")
    conn.commit()
    g = s3gremien.build_for_slug(conn, "oparla")[0]
    assert [m["name"] for m in g["mitglieder"]] == ["Bernd Neu"]


def test_person_steht_einmal_in_der_liste_mit_allen_rollen():
    conn = _conn()
    _person(conn, "1", "Thomas Brunner", "Brunner", "SPD-Fraktion")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsvorsitzender", von="2021-11-02")
    conn.commit()
    g = s3gremien.build_for_slug(conn, "oparla")[0]
    assert len(g["mitglieder"]) == 1
    assert g["mitglieder"][0]["rolle"] == "Ratsmitglied, Ratsvorsitzender"


def test_vorsitz_ist_der_amtierende_nicht_der_alphabetisch_erste():
    conn = _conn()
    # Alphabetisch vorn (CDU < SPD), aber 2021 abgeloest.
    _person(conn, "1", "Ingrid Lohmann", "Lohmann", "CDU-Fraktion")
    _person(conn, "2", "Thomas Brunner", "Brunner", "SPD-Fraktion")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsvorsitzende", von="2019-04-30", bis="2021-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:2", "oparla:g1",
                                "Ratsvorsitzender", von="2021-11-02")
    conn.commit()
    g = s3gremien.build_for_slug(conn, "oparla")[0]
    assert g["vorsitz"] == "Thomas Brunner"
