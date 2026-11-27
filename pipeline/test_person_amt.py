"""Das Amt gehört ins Profil UND in den Index.

Das Dossier könnte es sich aus `mitgliedschaften[].rolle` selbst ableiten — die
Mandatsträgerliste nicht, die kennt nur `personen-index.json`, und die
Zusammenfassungs-Links auch nicht. Also entsteht es an EINER Stelle in Python
(`aemter.py`) und wird in beide Artefakte geschrieben.

Beide Felder sind additiv und optional (Muster `titel`/`aktuell`): ein alter
Stand in GCS trägt sie nicht, das Frontend verhält sich dann wie bisher.
"""
import aemter
import s3personen
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _gremium(conn, source_id, name, art=None, slug="oparla", stadt="Musterstadt"):
    store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "oparl",
                                "source_id": source_id, "name": name, "art": art})


def _person(conn, source_id, name, slug="oparla", stadt="Musterstadt", **over):
    row = {"slug": slug, "stadt": stadt, "quelle": "oparl",
           "source_id": source_id, "name": name}
    row.update(over)
    store.upsert_person(conn, row)


def _mit(conn, person, gremium, rolle, slug="oparla", **kw):
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:{person}", f"{slug}:{gremium}",
                                rolle, **kw)


def _profil(res, name):
    return next(p for p in res["profiles"] if p["name"] == name)


def _eintrag(res, name):
    return next(e for e in res["index"] if e["name"] == name)


def test_das_amt_steht_im_profil():
    """Gesa Tiedemann ist Bürgermeisterin; ohne Amt zeigte das Dossier nur
    „ohne Fraktion" und „Musterstadt"."""
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt", "Rat")
    _gremium(conn, "g2", "Verwaltungsausschuss", "Verwaltungsausschuss")
    _person(conn, "1", "Gesa Tiedemann", gender="female")
    _mit(conn, "1", "g1", "Bürgermeisterin")
    _mit(conn, "1", "g2", "Ausschussvorsitzende")
    conn.commit()
    res = s3personen.build_from_db(conn)
    prof = _profil(res, "Gesa Tiedemann")
    assert [a["amt"] for a in prof["aemter"]] == ["Bürgermeisterin", "Ausschussvorsitzende"]
    assert prof["aemter"][0]["rang"] == aemter.RANG_SPITZE
    assert prof["aemter"][0]["gremium"] is None
    assert prof["aemter"][1]["gremium"] == "Verwaltungsausschuss"


def test_das_hoechste_amt_je_kommune_steht_im_index():
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt", "Rat")
    _gremium(conn, "g2", "Verwaltungsausschuss", "Verwaltungsausschuss")
    _person(conn, "1", "Gesa Tiedemann", gender="female")
    _mit(conn, "1", "g1", "Bürgermeisterin")
    _mit(conn, "1", "g2", "Ausschussvorsitzende")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Gesa Tiedemann")
    assert e["aemter_je_kommune"] == {
        "Musterstadt": {"amt": "Bürgermeisterin", "rang": aemter.RANG_SPITZE}}


def test_ohne_amt_bleiben_beide_felder_weg():
    """Additiv: die weitaus meisten Mandatsträger haben kein Amt, und ein
    leeres Feld je Person würde Profil und Index nur aufblähen."""
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt", "Rat")
    _person(conn, "1", "Anna Weber")
    _mit(conn, "1", "g1", "Ratsmitglied")
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert "aemter" not in _profil(res, "Anna Weber")
    assert "aemter_je_kommune" not in _eintrag(res, "Anna Weber")


def test_die_paarform_wird_mit_dem_geschlecht_der_person_aufgeloest():
    conn = _conn()
    _gremium(conn, "g1", "Gemeinderat", "Rat")
    _person(conn, "1", "Timo Neumann", gender="male")
    _mit(conn, "1", "g1", "Bürgermeister/in")
    conn.commit()
    assert _profil(s3personen.build_from_db(conn), "Timo Neumann")["aemter"][0]["amt"] \
        == "Bürgermeister"


def test_ein_beendetes_amt_steht_nicht_mehr_da():
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt", "Rat")
    _person(conn, "1", "Anna Weber")
    _mit(conn, "1", "g1", "Bürgermeisterin", von="2016-11-01", bis="2021-10-31")
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert "aemter" not in _profil(res, "Anna Weber")
