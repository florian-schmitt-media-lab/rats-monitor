"""Der letzte gute Stand einer Kommune: Export nach GCS, Rehydrierung in die DB.

Der Personen-Lauf ist ein Voll-Rebuild. Fällt eine Kommune aus (etwa weil ihr
Portal jede Anfrage sperrt), fielen ihre Personen aus dem Live-Index. Deshalb
lädt der Lauf für die ausgefallene Kommune ihren letzten Schnappschuss in die
frische DB und baut alles andere neu („letzten Stand halten").
"""
import store
import stammdaten_stand as ST

RUN = "2026-09-28"


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _kommune(conn, slug="melle", run_ts=RUN, nr="1", name="Anna Alt"):
    store.upsert_gremium(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat", "art": "Rat",
                                "kommune": "Melle"})
    store.upsert_person(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                               "source_id": nr, "name": name, "nachname": name.split()[-1],
                               "fraktion": "CDU", "foto_key": f"personen/foto/{slug}__{nr}.jpg",
                               "raw_json": '{"geheim": 1}',
                               "first_seen": run_ts, "last_seen": run_ts})
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:{nr}", f"{slug}:g1", "Ratsmitglied",
                                von="2021-11-01", bis="2026-10-31", perioden=2,
                                first_seen=run_ts, last_seen=run_ts)
    conn.commit()


def _zeilen(conn, slug="melle"):
    out = {}
    for tabelle in ("gremien", "personen", "mitgliedschaften"):
        rows = conn.execute(f"SELECT * FROM {tabelle} WHERE slug=? ORDER BY 1", (slug,)).fetchall()
        out[tabelle] = [{k: r[k] for k in r.keys() if k not in ("id", "raw_json")} for r in rows]
    return out


def test_export_und_rehydrierung_ergeben_dieselben_zeilen():
    quelle = _conn()
    _kommune(quelle)
    doc = ST.exportiere(quelle, "melle", RUN)

    ziel = _conn()
    assert ST.rehydriere(ziel, doc) == 3
    assert _zeilen(ziel) == _zeilen(quelle)
    assert doc["slug"] == "melle" and doc["run_ts"] == RUN


def test_der_schnappschuss_traegt_kein_raw_json():
    """`raw_json` ist der einzige Wert, der mehr enthalten kann als die
    öffentlichen Profile, und macht den Schnappschuss um ein Vielfaches größer."""
    quelle = _conn()
    _kommune(quelle)
    doc = ST.exportiere(quelle, "melle", RUN)
    assert all("raw_json" not in p for p in doc["personen"])


def test_zeilen_aus_frueheren_laeufen_kommen_nicht_mit():
    # Lokal liegt ratsmonitor.db persistent; eine Zeile von Juli ist kein Stand von heute.
    quelle = _conn()
    _kommune(quelle, run_ts="2026-07-09", nr="9", name="Otto Alt")
    _kommune(quelle)
    doc = ST.exportiere(quelle, "melle", RUN)
    assert [p["name"] for p in doc["personen"]] == ["Anna Alt"]
    assert len(doc["mitgliedschaften"]) == 1


def test_rehydrierung_ersetzt_teilzeilen_und_laesst_andere_kommunen_stehen():
    """Ein abgebrochener Scrape hinterlässt Gremien und Personen ohne
    Mitgliedschaften; die mischten sich sonst mit dem Schnappschuss."""
    quelle = _conn()
    _kommune(quelle)
    doc = ST.exportiere(quelle, "melle", RUN)

    ziel = _conn()
    store.upsert_person(ziel, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                               "source_id": "77", "name": "Halb Gescrapt",
                               "first_seen": "2026-10-05", "last_seen": "2026-10-05"})
    _kommune(ziel, slug="bramsche", run_ts="2026-10-05")
    ST.rehydriere(ziel, doc)
    assert [p["name"] for p in _zeilen(ziel)["personen"]] == ["Anna Alt"]
    assert len(_zeilen(ziel, "bramsche")["personen"]) == 1


def test_ein_schnappschuss_aus_anderem_schema_laedt_ohne_wurf():
    quelle = _conn()
    _kommune(quelle)
    doc = ST.exportiere(quelle, "melle", RUN)
    doc["personen"][0]["spalte_aus_der_zukunft"] = "x"
    del doc["mitgliedschaften"][0]["perioden"]
    ziel = _conn()
    assert ST.rehydriere(ziel, doc) == 3


def test_frisch_heisst_hoechstens_acht_wochen_alt():
    assert ST.ist_frisch({"run_ts": "2026-08-04"}, "2026-09-28", 56)
    assert not ST.ist_frisch({"run_ts": "2026-08-02"}, "2026-09-28", 56)
    assert not ST.ist_frisch({}, "2026-09-28", 56)
    assert not ST.ist_frisch(None, "2026-09-28", 56)


def test_bestand_steht_in_gremien_json():
    assert ST.hat_bestand({"melle": [{"name": "Rat"}]}, "melle")
    assert not ST.hat_bestand({"melle": []}, "melle")
    assert not ST.hat_bestand({}, "allrisnetj")
    assert not ST.hat_bestand(None, "allrisnetj")
