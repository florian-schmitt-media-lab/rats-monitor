"""Die Partei steht auch im Gremien-Popover, nicht nur in Liste und Dossier.

Ein fraktionsloses Ratsmitglied stand im Popover ohne jede Spur seiner
Partei, waehrend die Mandatstraeger-Liste "fraktionslos (Volt)" zeigte. Die Mitglieder in gremien.json trugen nur {name, fraktion, rolle,
person_ref}; die Spalte personen.partei kam nie mit.

Dieselbe Regel wie in s3personen._parteien: die Partei erscheint NUR, wenn die
Fraktionsangabe sie nicht ohnehin nennt ("CDU" neben "CDU-Fraktion" waere
Rauschen). Das Feld ist additiv und optional — ein alter gremien.json-Stand
ohne `partei` bleibt gueltig.
"""
import store
import s3gremien


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "g1", "name": "Rat der Stadt Musterstadt"})
    return conn


def _mitglied(conn, source_id, name, nachname, fraktion=None, partei=None):
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": source_id, "name": name, "nachname": nachname,
                               "fraktion": fraktion, "partei": partei})
    store.upsert_mitgliedschaft(conn, "oparla", f"oparla:{source_id}", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01")


def _by_name(g, name):
    return next(m for m in g["mitglieder"] if m["name"] == name)


def test_partei_steht_am_mitglied_wenn_die_fraktion_sie_verschweigt():
    conn = _conn()
    _mitglied(conn, "1", "Lena Sommerkamp", "Sommerkamp", "fraktionslos", "Volt")
    conn.commit()
    g = s3gremien.build_for_slug(conn, "oparla")[0]
    assert _by_name(g, "Lena Sommerkamp")["partei"] == "Volt"


def test_partei_faellt_weg_wenn_die_fraktion_sie_schon_nennt():
    conn = _conn()
    _mitglied(conn, "2", "Katharina Musterfrau", "Musterfrau", "CDU-Fraktion", "CDU")
    conn.commit()
    g = s3gremien.build_for_slug(conn, "oparla")[0]
    assert "partei" not in _by_name(g, "Katharina Musterfrau")
