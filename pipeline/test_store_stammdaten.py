"""Tests fuer die additive Stammdaten-Schema-Migration + canonical_id-Persistenz."""
import store


def _fresh():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def test_personen_has_canonical_id_column():
    cols = {r[1] for r in _fresh().execute("PRAGMA table_info(personen)")}
    assert "canonical_id" in cols


def test_mitgliedschaften_has_date_columns():
    cols = {r[1] for r in _fresh().execute("PRAGMA table_info(mitgliedschaften)")}
    assert {"von", "bis", "wahlperiode", "stimmrecht"} <= cols


def test_person_canonical_map_table_exists():
    row = _fresh().execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='person_canonical_map'"
    ).fetchone()
    assert row is not None


def test_init_db_is_idempotent():
    conn = _fresh()
    store.init_db(conn)   # zweiter/dritter Aufruf darf nicht werfen
    store.init_db(conn)


def test_save_canonical_ids_writes_column_and_map():
    conn = _fresh()
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "2", "name": "Anna Weber"})
    conn.commit()
    store.save_canonical_ids(conn, {"melle:2": "p-abc123"})
    assert conn.execute("SELECT canonical_id FROM personen WHERE id='melle:2'").fetchone()[0] == "p-abc123"
    assert conn.execute("SELECT canonical_id FROM person_canonical_map WHERE person_id='melle:2'").fetchone()[0] == "p-abc123"


def test_personen_has_phase2_enrichment_columns():
    cols = {r[1] for r in _fresh().execute("PRAGMA table_info(personen)")}
    assert {"vorname", "titel", "gender", "status", "foto_url", "foto_key",
            "email", "telefon", "mobil", "anschrift", "geburtsdatum", "beruf",
            "oparl_id", "raw_json", "first_seen", "last_seen"} <= cols


def test_upsert_person_writes_enrichment_and_coalesces_on_rerun():
    conn = _fresh()
    # 1. Lauf: nur Stammdaten (wie der Gremien-Scrape)
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "9101032", "name": "Sabine Brehmer", "fraktion": "SPD"})
    # 2. Lauf: Anreicherung (Foto/Kontakt/gender), OHNE fraktion -> darf fraktion nicht loeschen
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "9101032", "name": "Sabine Brehmer",
                               "gender": "female", "foto_url": "https://x/im/pe1.jpg",
                               "email": "a@b.de", "oparl_id": "9101032"})
    row = conn.execute("SELECT fraktion, gender, foto_url, email, oparl_id "
                       "FROM personen WHERE id='oparla:9101032'").fetchone()
    assert row["fraktion"] == "SPD"          # aus Lauf 1 erhalten (COALESCE)
    assert row["gender"] == "female"
    assert row["foto_url"] == "https://x/im/pe1.jpg"
    assert row["email"] == "a@b.de"
    assert row["oparl_id"] == "9101032"


def _seed_membership(conn, **kw):
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "A"})
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "g1", "name": "Rat"})
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", **kw)
    conn.commit()


def test_upsert_mitgliedschaft_writes_dated_fields():
    conn = _fresh()
    _seed_membership(conn, von="1996-11-01", bis="2009-03-24",
                     wahlperiode="1996", stimmrecht=1, first_seen="2026-07-09", last_seen="2026-07-09")
    r = conn.execute("SELECT von, bis, wahlperiode, stimmrecht, first_seen, last_seen "
                     "FROM mitgliedschaften").fetchone()
    assert r["von"] == "1996-11-01" and r["bis"] == "2009-03-24"
    assert r["wahlperiode"] == "1996" and r["stimmrecht"] == 1
    assert r["first_seen"] == "2026-07-09" and r["last_seen"] == "2026-07-09"


def test_upsert_mitgliedschaft_backward_compatible_positional():
    # Alte Aufrufform (nur 4 Positional-Args) muss weiter funktionieren.
    conn = _fresh()
    _seed_membership(conn)
    r = conn.execute("SELECT von, bis, stimmrecht FROM mitgliedschaften").fetchone()
    assert r["von"] is None and r["bis"] is None and r["stimmrecht"] is None


def test_close_stale_membership_sets_bis_to_last_seen():
    conn = _fresh()
    # Lauf 1: Mitgliedschaft gesehen am 2026-07-01
    _seed_membership(conn, first_seen="2026-07-01", last_seen="2026-07-01")
    # Lauf 2 am 2026-07-08: Mitgliedschaft NICHT mehr gesehen (kein Upsert) ->
    # snapshot schliesst offene, nicht wiedergesehene Mitgliedschaften.
    store.close_stale_mitgliedschaften(conn, "oparla", "2026-07-08")
    conn.commit()
    r = conn.execute("SELECT bis, last_seen FROM mitgliedschaften").fetchone()
    assert r["bis"] == "2026-07-08"


def test_close_stale_membership_keeps_reseen_open():
    conn = _fresh()
    _seed_membership(conn, first_seen="2026-07-01", last_seen="2026-07-01")
    # Lauf 2: wieder gesehen -> last_seen aktualisiert
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied", last_seen="2026-07-08")
    store.close_stale_mitgliedschaften(conn, "oparla", "2026-07-08")
    conn.commit()
    r = conn.execute("SELECT bis FROM mitgliedschaften").fetchone()
    assert r["bis"] is None       # noch aktiv -> nicht geschlossen


def test_vorlage_urheber_table_and_replace():
    conn = _fresh()
    store.replace_vorlage_urheber(conn, "oparla:9150796", "oparla", [
        {"urheber_typ": "fraktion", "organization_id": "gr/9102457",
         "person_id": None, "quelle": "underDirectionOf", "roh_text": "SPD-Fraktion"},
        {"urheber_typ": "person", "organization_id": None, "person_id": "oparla:1",
         "quelle": "titel", "roh_text": "Antrag des Ratsherrn A"},
    ])
    conn.commit()
    rows = conn.execute("SELECT urheber_typ, quelle FROM vorlage_urheber "
                        "WHERE vorlage_id='oparla:9150796' ORDER BY urheber_typ").fetchall()
    assert [dict(r) for r in rows] == [
        {"urheber_typ": "fraktion", "quelle": "underDirectionOf"},
        {"urheber_typ": "person", "quelle": "titel"}]
    # idempotent: erneutes replace verdoppelt nicht
    store.replace_vorlage_urheber(conn, "oparla:9150796", "oparla", [])
    assert conn.execute("SELECT COUNT(*) FROM vorlage_urheber").fetchone()[0] == 0


def test_migration_adds_column_to_legacy_personen_table():
    # Simuliert eine Alt-DB ohne canonical_id
    conn = store.connect(":memory:")
    conn.execute("CREATE TABLE personen (id TEXT PRIMARY KEY, slug TEXT, stadt TEXT, "
                 "quelle TEXT, source_id TEXT, name TEXT, nachname TEXT, fraktion TEXT, detail_url TEXT)")
    conn.execute("INSERT INTO personen (id, slug, name) VALUES ('melle:9','melle','X')")
    conn.commit()
    store.init_db(conn)   # migriert additiv
    cols = {r[1] for r in conn.execute("PRAGMA table_info(personen)")}
    assert "canonical_id" in cols
    assert conn.execute("SELECT name FROM personen WHERE id='melle:9'").fetchone()[0] == "X"


# --- Fraktion aus den Rollen der Mitglieder (seit 2026-09-29) ----------------
# Manche Portale führen eine Fraktion nur unter dem Parteinamen („CDU
# Distelkamp", „SPD", „Bündnis 90 / Die Grünen") als Gremium; der Name sagt nicht „Fraktion", also

# stand dort „Sonstige". Die Rollen sagen es: „Fraktionsmitglied",
# „Fraktionsvorsitzende/r". Wilhelmshaven führt daneben die PARTEI „CDU" mit
# „Parteimitglied": die bleibt, was sie ist.

def _gremium_mit(conn, gid, name, rollen, art="Sonstige"):
    store.upsert_gremium(conn, {"slug": "allrisc", "stadt": "Amt Eichenwalde", "quelle": "x",
                                "source_id": gid, "name": name, "art": art})
    for i, rolle in enumerate(rollen):
        pid = store.upsert_person(conn, {"slug": "allrisc", "stadt": "Amt Eichenwalde",
                                         "quelle": "x", "source_id": f"{gid}-{i}",
                                         "name": f"Person {gid} {i}"})
        store.upsert_mitgliedschaft(conn, "allrisc", pid, f"allrisc:{gid}", rolle)


def test_rollen_machen_die_fraktion():
    conn = store.connect(":memory:")
    store.init_db(conn)
    _gremium_mit(conn, "1", "CDU Distelkamp", ["Fraktionsmitglied", "Fraktionsvorsitzende/r"])
    _gremium_mit(conn, "2", "CDU", ["Mitglied, Parteimitglied", "Mitglied, Parteimitglied"])
    _gremium_mit(conn, "3", "Aufsichtsrat Stadtwerke", ["Mitglied, Fraktionsvorsitzender", "Mitglied"])
    _gremium_mit(conn, "4", "Rat", ["Ratsmitglied, Fraktionsvorsitzender der CDU"], art="Rat")
    _gremium_mit(conn, "5", "Leer", [])
    conn.commit()
    assert store.fraktionen_aus_rollen(conn, "allrisc") == 1
    art = dict(conn.execute("SELECT source_id, art FROM gremien").fetchall())
    assert art == {"1": "Fraktion/Gruppe", "2": "Sonstige", "3": "Sonstige",
                   "4": "Rat", "5": "Sonstige"}
