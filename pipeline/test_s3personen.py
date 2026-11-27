"""Tests fuer s3personen.build_from_db — Aufbau der Personenprofile aus der DB."""
import store
import s3personen


def _seed():
    conn = store.connect(":memory:")
    store.init_db(conn)
    # zwei Gremien in zwei Kommunen + eine solo
    for gid, slug, stadt, name in [
        ("lkos:g1", "lkos", "Landkreis Osnabrück", "Kreistag"),
        ("melle:g2", "melle", "Melle", "Rat"),
    ]:
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "x",
                                    "source_id": gid.split(":")[1], "name": name})
    # gleiche Person (Name+Fraktion) in Kreistag und Gemeinde -> merge
    store.upsert_person(conn, {"slug": "lkos", "stadt": "Landkreis Osnabrück", "quelle": "allris",
                               "source_id": "1", "name": "Anna Weber", "fraktion": "CDU",
                               "detail_url": "http://os/1"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "2", "name": "Herr Anna Weber", "fraktion": "CDU",
                               "detail_url": "http://me/2"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "3", "name": "Solo Meier", "fraktion": "FDP"})
    store.upsert_mitgliedschaft(conn, "lkos", "lkos:1", "lkos:g1", "Vorsitz")
    store.upsert_mitgliedschaft(conn, "melle", "melle:2", "melle:g2", "Mitglied")
    store.upsert_mitgliedschaft(conn, "melle", "melle:3", "melle:g2", "Mitglied")
    conn.commit()
    return conn


def test_build_merges_and_produces_profiles():
    res = s3personen.build_from_db(_seed())
    profiles = {p["canonical_id"]: p for p in res["profiles"]}
    # 2 kanonische Personen (Anna Weber gemergt, Solo Meier allein)
    assert len(profiles) == 2
    anna = next(p for p in res["profiles"] if p["name"].endswith("Weber"))
    assert len(anna["quellen"]) == 2                      # beide Kommunen
    assert anna["merge"]["confidence"] == "medium"
    assert "CDU" in anna["merge"]["basis"]
    assert {m["stadt"] for m in anna["mitgliedschaften"]} == {"Landkreis Osnabrück", "Melle"}
    assert set(anna["kommunen"]) == {"Landkreis Osnabrück", "Melle"}


def test_index_and_registry_present_and_stable():
    conn = _seed()
    res1 = s3personen.build_from_db(conn)
    assert len(res1["index"]) == len(res1["profiles"])
    assert all("canonical_id" in e and "name" in e for e in res1["index"])
    # Registry stabil bei Re-Run mit vorheriger Registry
    res2 = s3personen.build_from_db(_seed(), existing_registry=res1["registry"])
    assert res2["registry"] == res1["registry"]


def test_strong_signal_email_activates_high_from_db():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Jens Klar", "fraktion": "CDU",
                               "email": "jens.klar@example.org"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "9", "name": "Jens Klar", "fraktion": "SPD",
                               "email": "Jens.Klar@example.org"})  # andere Fraktion, gleiche Mail
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert len(res["profiles"]) == 1
    assert res["profiles"][0]["merge"]["confidence"] == "high"
    assert "E-Mail" in res["profiles"][0]["merge"]["basis"]


def test_profile_surfaces_enrichment_fields():
    import s3util
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "2", "name": "Dr. Anna Weber", "fraktion": "CDU",
                               "vorname": "Anna", "titel": "Dr.", "gender": "female",
                               "status": "Politik", "beruf": "Lehrerin",
                               "geburtsdatum": "1970-01-01",
                               "foto_key": "personen/foto/melle__2.jpg",
                               "email": "a@b.de", "telefon": "0541-1", "mobil": "0170-2",
                               "anschrift": "49324 Melle"})
    store.upsert_mitgliedschaft(conn, "melle", "melle:2", "melle:g1", "Mitglied")
    conn.commit()
    p = s3personen.build_from_db(conn)["profiles"][0]
    assert p["foto"] == s3util.cdn_url("personen/foto/melle__2.jpg")
    assert p["vorname"] == "Anna" and p["titel"] == "Dr." and p["gender"] == "female"
    assert p["status"] == "Politik" and p["beruf"] == "Lehrerin"
    assert p["geburtsdatum"] == "1970-01-01"
    assert p["kontakt"] == {"email": "a@b.de", "telefon": "0541-1",
                            "mobil": "0170-2", "anschrift": "49324 Melle"}
    idx = s3personen.build_from_db(conn)["index"][0]
    assert idx["hat_foto"] is True
    # Die Liste im Frontend zeigt seit 2026-08 eine kleine Foto-Vorschau je Zeile
    # und braucht dafuer die URL. Sie steht deshalb auch im Index, nicht nur im
    # Einzelprofil — sonst brauchte die Liste 300 Einzel-Requests.
    assert idx["foto"] == s3util.cdn_url("personen/foto/melle__2.jpg")


def test_index_ohne_foto_traegt_none():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_person(conn, {"slug": "melle", "source_id": "3", "name": "Bert Ohne"})
    conn.commit()
    idx = s3personen.build_from_db(conn)["index"][0]
    assert idx["hat_foto"] is False
    assert idx["foto"] is None


def test_eingebracht_and_behandelt_populated():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "gr_9102457", "name": "SPD-Fraktion"})
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "gr_1", "name": "Rat der Stadt Musterstadt"})
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Anna Weber", "fraktion": "SPD"})
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:gr_9102457",
                                "Mitglied", von="2021-11-01")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:gr_1",
                                "Ratsmitglied", von="2021-11-01")
    store.upsert_meta(conn, [{"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
        "source_id": "4711", "vorlagennummer": "VO/1", "betreff": "Jugendtreff",
        "vorlagenart": "Antrag", "freigabedatum": "2026-06-30", "kommune": "Musterstadt"}])
    store.replace_vorlage_urheber(conn, "oparla:4711", "oparla", [
        {"urheber_typ": "fraktion", "organization_id": "gr_9102457", "person_id": None,
         "quelle": "underDirectionOf", "roh_text": "SPD-Fraktion"}])
    store.replace_beratungen(conn, "oparla:4711", "oparla", [
        {"gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-07-01",
         "status": "Entscheidung"}])
    conn.commit()

    p = s3personen.build_from_db(conn)["profiles"][0]
    # eingebracht: Vorlage der SPD-Fraktion waehrend Annas Mitgliedschaft (zeitlich passend)
    assert len(p["eingebracht"]) == 1
    e = p["eingebracht"][0]
    assert e["vorlage_id"] == "oparla:4711" and e["urheber_typ"] == "fraktion"
    assert e["basis"] == "underDirectionOf" and e["titel"] == "Jugendtreff"
    assert e["datum"] == "2026-06-30"
    # behandelt: im Rat behandelt (Anna sitzt im Rat)
    b = next(x for x in p["behandelt"] if x["vorlage_id"] == "oparla:4711")
    assert b["gremium_name"] == "Rat der Stadt Musterstadt"
    assert b["rolle_im_gremium"] == "Ratsmitglied"


def test_eingebracht_excludes_vorlage_outside_membership_window():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "gr_x", "name": "CDU-Fraktion"})
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": "1", "name": "Alt Weg", "fraktion": "CDU"})
    # Mitgliedschaft ENDETE 2009 -> eine Vorlage von 2026 ist NICHT "eingebracht"
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:gr_x",
                                "Mitglied", von="1996-11-01", bis="2009-03-24")
    store.upsert_meta(conn, [{"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
        "source_id": "77", "betreff": "Neu", "vorlagenart": "Antrag",
        "freigabedatum": "2026-06-30", "kommune": "Musterstadt"}])
    store.replace_vorlage_urheber(conn, "oparla:77", "oparla", [
        {"urheber_typ": "fraktion", "organization_id": "gr_x", "quelle": "underDirectionOf",
         "roh_text": "CDU-Fraktion"}])
    conn.commit()
    p = s3personen.build_from_db(conn)["profiles"][0]
    assert p["eingebracht"] == []


def test_behandelt_is_capped_for_archive_scale():
    # Ein Rats-Mitglied "behandelt" ueber das 12-Jahres-Archiv evtl. tausende
    # Vorlagen -> das pro-Person-JSON muss klein bleiben (kompakt, letzte N).
    mits = [{"gremium_id": "o:g", "gremium_name": "Rat", "rolle": "Mitglied",
             "von": None, "bis": None}]
    idx = {"rat": [{"vorlage_id": f"o:{i}", "titel": f"V{i}",
                    "datum": f"2026-{i//28 + 1:02d}-{i % 28 + 1:02d}", "slug": "o",
                    "gremium_name": "Rat"} for i in range(s3personen.BEHANDELT_CAP + 20)]}
    out = s3personen._build_behandelt(mits, idx)
    assert len(out) == s3personen.BEHANDELT_CAP
    assert out[0]["datum"] >= out[-1]["datum"]   # neueste zuerst


def test_membership_aktuell_flag_from_bis():
    conn = _seed()
    conn.execute("UPDATE mitgliedschaften SET bis='2020-01-01' WHERE person_id='melle:3'")
    conn.commit()
    res = s3personen.build_from_db(conn)
    solo = next(p for p in res["profiles"] if p["name"].endswith("Meier"))
    assert solo["mitgliedschaften"][0]["aktuell"] is False


# --- _fraktion_je_kommune: pro Kommune die "beste" Fraktion ------------------

def test_fraktion_je_kommune_single_membership():
    mits = [{"stadt": "Melle", "fraktion": "CDU", "aktuell": True, "von": "2021-11-01"}]
    assert s3personen._fraktion_je_kommune(mits) == {"Melle": "CDU"}


def test_fraktion_je_kommune_aktuell_beats_historisch():
    # Historische (beendete) Fraktion vor laufender -> laufende gewinnt, egal
    # welche das jüngere von-Datum hat.
    mits = [
        {"stadt": "Melle", "fraktion": "SPD", "aktuell": False, "von": "2016-11-01"},
        {"stadt": "Melle", "fraktion": "CDU", "aktuell": True, "von": "2011-11-01"},
    ]
    assert s3personen._fraktion_je_kommune(mits) == {"Melle": "CDU"}


def test_fraktion_je_kommune_latest_von_when_no_aktuell():
    # Keine laufende Mitgliedschaft -> jüngstes von-Datum gewinnt.
    mits = [
        {"stadt": "Melle", "fraktion": "SPD", "aktuell": False, "von": "2011-11-01"},
        {"stadt": "Melle", "fraktion": "CDU", "aktuell": False, "von": "2016-11-01"},
    ]
    assert s3personen._fraktion_je_kommune(mits) == {"Melle": "CDU"}


def test_fraktion_je_kommune_two_kommunen():
    mits = [
        {"stadt": "Melle", "fraktion": "CDU", "aktuell": True, "von": "2021-11-01"},
        {"stadt": "Musterstadt", "fraktion": "SPD", "aktuell": True, "von": "2021-11-01"},
    ]
    assert s3personen._fraktion_je_kommune(mits) == {"Melle": "CDU", "Musterstadt": "SPD"}


def test_fraktion_je_kommune_skips_missing_fraktion_or_stadt():
    mits = [
        {"stadt": "Melle", "fraktion": None, "aktuell": True, "von": "2021-11-01"},
        {"stadt": None, "fraktion": "CDU", "aktuell": True, "von": "2021-11-01"},
        {"stadt": "Melle", "fraktion": "CDU", "aktuell": True, "von": "2021-11-01"},
    ]
    assert s3personen._fraktion_je_kommune(mits) == {"Melle": "CDU"}


def test_fraktion_je_kommune_deterministic_tiebreak():
    # Gleicher Rang (beide aktuell, gleiches von) -> deterministisch die
    # alphabetisch kleinere Fraktion, unabhängig von der Eingabereihenfolge.
    a = [
        {"stadt": "Melle", "fraktion": "SPD", "aktuell": True, "von": "2021-11-01"},
        {"stadt": "Melle", "fraktion": "CDU", "aktuell": True, "von": "2021-11-01"},
    ]
    b = list(reversed(a))
    assert s3personen._fraktion_je_kommune(a) == {"Melle": "CDU"}
    assert s3personen._fraktion_je_kommune(b) == {"Melle": "CDU"}


def test_index_entry_has_fraktion_je_kommune():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "2", "name": "Anna Weber", "fraktion": "CDU"})
    store.upsert_mitgliedschaft(conn, "melle", "melle:2", "melle:g1", "Mitglied")
    conn.commit()
    idx = s3personen.build_from_db(conn)["index"][0]
    assert idx["fraktion_je_kommune"] == {"Melle": "CDU"}
