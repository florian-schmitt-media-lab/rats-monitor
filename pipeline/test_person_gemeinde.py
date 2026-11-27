"""Die Gemeinde eines Mandatstraegers steht am GREMIUM, nicht an der Person.

Ein Amtsportal (Amt Probeinsel, Amt Heidekamp, ...) traegt die Gremien
mehrerer Gemeinden. `personen.stadt` kennt deshalb nur den Portalnamen — wer
sein Gebiet auf eine einzelne Mitgliedsgemeinde eingrenzte, sah dort GAR keine
Mandatstraeger, ohne dass etwas kaputt aussah.

Die Angabe liegt laengst da: seit dem Kommunen-Feld an `gremien` traegt jedes
Gremium seine Gemeinde, byte-gleich mit der, die auch `sitzungen.json` fuehrt
(praktisch jeder Gemeindename trifft eine Facette des Gebiets-Umschalters). Der Weg ist Person -> Mitgliedschaft -> Gremium.

Das Feld ist ADDITIV (Muster `aemter`/`fraktion_je_kommune`): es steht neben
`kommunen`, nie an deren Stelle. Wer das ganze Amt gewaehlt hat, sieht damit
exakt dieselbe Liste wie vorher — der Filter kann nur MEHR treffen, nie weniger.
"""
import s3personen
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _person(conn, source_id, name, **over):
    row = {"slug": "sessiong", "stadt": "Amt Probeinsel", "quelle": "session",
           "source_id": source_id, "name": name}
    row.update(over)
    store.upsert_person(conn, row)
    return store.make_id(row["slug"], source_id)


def _gremium(conn, source_id, name, kommune=None, **over):
    row = {"slug": "sessiong", "stadt": "Amt Probeinsel", "quelle": "session",
           "source_id": source_id, "name": name, "kommune": kommune}
    row.update(over)
    store.upsert_gremium(conn, row)
    return store.make_id(row["slug"], source_id)


def _eintrag(res, name):
    return next(e for e in res["index"] if e["name"] == name)


def test_die_mitgliedschaft_traegt_die_gemeinde_ihres_gremiums():
    conn = _conn()
    pid = _person(conn, "1", "Jan Heidtmann")
    gid = _gremium(conn, "31", "Gemeindevertretung", kommune="Gemeinde Lindendorf")
    store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    mits = s3personen._load_memberships(conn)[pid]
    assert mits[0]["kommune"] == "Gemeinde Lindendorf"


def test_index_und_profil_tragen_die_gemeinde():
    conn = _conn()
    pid = _person(conn, "1", "Jan Heidtmann")
    gid = _gremium(conn, "31", "Gemeindevertretung", kommune="Gemeinde Lindendorf")
    store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert _eintrag(res, "Jan Heidtmann")["gemeinden"] == ["Gemeinde Lindendorf"]
    assert res["profiles"][0]["gemeinden"] == ["Gemeinde Lindendorf"]


def test_die_kommune_bleibt_daneben_stehen():
    """Additiv, nie ersetzend: `kommunen` traegt weiter das Portal. Sonst
    verloere die Zeile ihre Zuordnung zum Gebiets-Umschalter, dessen oberste
    Ebene das Amt ist."""
    conn = _conn()
    pid = _person(conn, "1", "Jan Heidtmann")
    gid = _gremium(conn, "31", "Gemeindevertretung", kommune="Gemeinde Lindendorf")
    store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Jan Heidtmann")
    assert e["kommunen"] == ["Amt Probeinsel"]


def test_amtsebene_ohne_gemeinde_bekommt_kein_feld():
    """Amtsausschuss, Schulverband, Zweckverband gehoeren dem Amt selbst. Drei
    der acht Portale lassen `kommune` dort leer — dann steht kein Feld da, und
    der Filter greift wie bisher auf die Kommune zu."""
    conn = _conn()
    pid = _person(conn, "1", "Ove Petersen")
    gid = _gremium(conn, "1", "Amtsausschuss")
    store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Ove Petersen")
    assert "gemeinden" not in e
    assert e["kommunen"] == ["Amt Probeinsel"]


def test_beendete_mitgliedschaft_traegt_ihre_gemeinde_bei():
    conn = _conn()
    pid = _person(conn, "1", "Geske Nahmens")
    gid = _gremium(conn, "31", "Gemeindevertretung", kommune="Gemeinde Lindendorf")
    store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied",
                                von="2018-01-01", bis="2023-06-13")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Geske Nahmens")
    assert e["gemeinden"] == ["Gemeinde Lindendorf"]
    assert e["aktuell"] is False


def test_mehrere_gemeinden_stehen_sortiert_nebeneinander():
    conn = _conn()
    pid = _person(conn, "1", "Antje Bruhns")
    for sid, name, kom in (("31", "Gemeindevertretung", "Gemeinde Westerhof"),
                           ("32", "Bauausschuss", "Gemeinde Lindendorf")):
        gid = _gremium(conn, sid, name, kommune=kom)
        store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Antje Bruhns")
    assert e["gemeinden"] == ["Gemeinde Lindendorf", "Gemeinde Westerhof"]


def test_dieselbe_gemeinde_steht_nur_einmal():
    conn = _conn()
    pid = _person(conn, "1", "Antje Bruhns")
    for sid, name in (("31", "Gemeindevertretung"), ("32", "Bauausschuss")):
        gid = _gremium(conn, sid, name, kommune="Gemeinde Lindendorf")
        store.upsert_mitgliedschaft(conn, "sessiong", pid, gid, "Mitglied")
    conn.commit()
    assert _eintrag(s3personen.build_from_db(conn),
                    "Antje Bruhns")["gemeinden"] == ["Gemeinde Lindendorf"]
