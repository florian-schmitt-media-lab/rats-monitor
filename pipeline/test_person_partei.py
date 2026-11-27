"""Die Partei ueberlebt den Weg Kiosk-Seite -> DB -> Personen-Index."""
import person_merge
import s3personen
import scrape_stammdaten
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def test_partei_wird_gespeichert_und_nicht_durch_bare_laeufe_geleert():
    conn = _conn()
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Lena Sommerkamp",
                               "fraktion": "fraktionslos", "partei": "Volt"})
    # Bare-Lauf ohne Anreicherung darf die Partei nicht loeschen.
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Lena Sommerkamp"})
    conn.commit()
    assert conn.execute("SELECT partei FROM personen").fetchone()["partei"] == "Volt"


def test_anreicherung_reicht_die_partei_durch():
    prec = {"slug": "oparla", "name": "Lena Sommerkamp"}
    out = scrape_stammdaten.apply_enrichment(prec, {"partei": "Volt"})
    assert out["partei"] == "Volt"


def _gebaut(partei, fraktion):
    conn = _conn()
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Lena Sommerkamp",
                               "nachname": "Sommerkamp", "fraktion": fraktion, "partei": partei})
    conn.commit()
    return s3personen.build_from_db(conn)


def test_partei_steht_im_personen_index_und_im_profil():
    d = _gebaut("Volt", "fraktionslos")
    assert d["index"][0]["parteien"] == ["Volt"]
    assert d["profiles"][0]["parteien"] == ["Volt"]


def test_partei_die_schon_in_der_fraktion_steckt_wird_nicht_wiederholt():
    d = _gebaut("CDU", "CDU-Fraktion")
    assert d["index"][0]["parteien"] == []
    assert d["profiles"][0]["parteien"] == []


def test_display_name_bleibt_unberuehrt():
    assert person_merge.display_name("Lena Sommerkamp") == "Lena Sommerkamp"
