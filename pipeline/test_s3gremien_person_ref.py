"""Regression: gremien.json-Mitglieder tragen person_ref (canonical_id) -> Name klickbar."""
import store
import s3gremien


def test_mitglied_carries_person_ref():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "2", "name": "Anna Weber", "fraktion": "CDU"})
    store.save_canonical_ids(conn, {"melle:2": "p-xyz"})
    store.upsert_mitgliedschaft(conn, "melle", "melle:2", "melle:g1", "Vorsitz")
    conn.commit()
    gremien = s3gremien.build_for_slug(conn, "melle")
    m = gremien[0]["mitglieder"][0]
    assert m["person_ref"] == "p-xyz"
    assert m["name"] == "Anna Weber"
