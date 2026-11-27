"""Die drei Artefakt-Bauer reichen den Resolver wirklich durch.

Die Kennzeichnung entsteht im Core, wirkt aber erst, wenn die Skripte sie beim
Bauen mitgeben. Deshalb prueft dieser Test nicht den Resolver (das tut
test_fraktionen_verdrahtung.py), sondern den fertigen Inhalt der Artefakte:

  data/gremien.json        <- build_gremien_index / scrape_stammdaten --s3
  data/personen/<id>.json  <- build_personen_index

Ein Lauf gegen eine Hilter-DB muss das Feld tragen. Faellt die Verdrahtung
irgendwann heraus, ist die Kennzeichnung sofort wieder unsichtbar und dieser
Test faellt — nicht erst der Blick in die Oberflaeche.
"""
import build_gremien_index
import build_personen_index
import scrape_stammdaten
import store


def _db_mit_hilter_und_melle():
    conn = store.connect(":memory:")
    store.init_db(conn)
    for slug, stadt, fraktion in (("hilter", "Hilter a.T.W.", None),
                                  ("melle", "Melle", "CDU-Fraktion")):
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                    "source_id": "g1", "name": "Rat"})
        store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                   "source_id": "1", "name": f"Anna {stadt}",
                                   "nachname": stadt, "fraktion": fraktion})
        store.upsert_mitgliedschaft(conn, slug, f"{slug}:1", f"{slug}:g1", "Ratsmitglied")
    conn.commit()
    return conn


def test_gremien_artefakt_kennzeichnet_hilter():
    conn = _db_mit_hilter_und_melle()
    data = build_gremien_index.baue(conn)
    assert data["hilter"][0]["fraktionen_im_ris"] is False
    assert "fraktionen_im_ris" not in data["melle"][0]


def test_gremien_refresh_einzelner_slugs_kennzeichnet_hilter():
    # Der zweite Weg in dieselbe Datei: scrape_stammdaten --s3 baut nur die
    # frisch gescrapten Slugs und merged sie. Er darf das Flag nicht verlieren.
    conn = _db_mit_hilter_und_melle()
    subset = scrape_stammdaten.baue_gremien_subset(conn, ["hilter", "melle"])
    assert subset["hilter"][0]["fraktionen_im_ris"] is False
    assert "fraktionen_im_ris" not in subset["melle"][0]


def test_personen_artefakt_nennt_die_kommune():
    conn = _db_mit_hilter_und_melle()
    res = build_personen_index.baue(conn)
    profile = {p["name"]: p for p in res["profiles"]}
    assert profile["Anna Hilter a.T.W."]["kommunen_ohne_fraktionen"] == ["Hilter a.T.W."]
    assert "kommunen_ohne_fraktionen" not in profile["Anna Melle"]


def test_wochenjob_kennzeichnet_hilter():
    # Der wichtigste Aufrufer, und der einzige, der wirklich woechentlich laeuft:
    # build_personen_all.run(). Er baute die Profile mit einem EIGENEN Aufruf von
    # s3personen.build_from_db, am Resolver vorbei — die Kennzeichnung war damit
    # gebaut, getestet und in Produktion unsichtbar (gemessen 2026-08-13: das
    # Gremien-Popover zeigte den Hinweis, das Dossier nicht). Genau die Falle,
    # gegen die die uebrigen Tests dieser Datei geschrieben sind; sie hatten den
    # vierten Aufrufer nur nicht gekannt.
    import build_personen_all
    conn = _db_mit_hilter_und_melle()
    res = build_personen_all.baue_profile(conn)
    profile = {p["name"]: p for p in res["profiles"]}
    assert profile["Anna Hilter a.T.W."]["kommunen_ohne_fraktionen"] == ["Hilter a.T.W."]
    assert "kommunen_ohne_fraktionen" not in profile["Anna Melle"]
