"""Die Räte der Mandatsträger-Seite (`data/raete.json`, `raete.py`).

Die Ratsansicht zeigt je Volksvertretung Sitze, Spitzenämter und
Fraktionsblöcke, und nach der Kommunalwahl umschaltbar den gewählten neuen Rat.
Gebaut wird aus derselben DB wie `gremien.json`, mit denselben Regeln für
„laufend" (`store.laufend_am`) und „künftig" (`store.kuenftig_am`).
"""
from datetime import date, timedelta

import pytest

import raete
import s3personen
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _gremium(conn, slug, sid, name, art, stadt="Melle", kommune=None):
    store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                "source_id": sid, "name": name, "art": art, "kommune": kommune})


def _person(conn, slug, sid, name, fraktion=None, stadt="Melle", **over):
    store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                               "source_id": sid, "name": name, "fraktion": fraktion, **over})


def _mit(conn, slug, psid, gsid, rolle, von=None, bis=None):
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:{psid}", f"{slug}:{gsid}", rolle,
                                von=von, bis=bis)


def _bauen(conn, slugs):
    res = s3personen.build_from_db(conn)
    store.save_canonical_ids(conn, res["registry"])
    conn.commit()
    return raete.baue(conn, slugs, res["profiles"]), res


@pytest.fixture
def melle():
    conn = _conn()
    _gremium(conn, "melle", "1", "Rat der Stadt Melle", "Rat")
    _gremium(conn, "melle", "2", "Bauausschuss", "Ausschuss")
    _person(conn, "melle", "a", "Andrea Rehaag", "parteilos", gender="female")
    _person(conn, "melle", "b", "Gerhard Boßmann", "CDU")
    _person(conn, "melle", "c", "Anja Probst", "CDU-Fraktion")
    _person(conn, "melle", "d", "Uwe Plass", "SPD")
    _person(conn, "melle", "e", "Petra Grün", "Bündnis 90/DIE GRÜNEN")
    _person(conn, "melle", "f", "Hans Alt", "SPD")
    _person(conn, "melle", "g", "Lena Neu", "Volt")
    _mit(conn, "melle", "a", "1", "Bürgermeisterin")
    _mit(conn, "melle", "b", "1", "Ratsmitglied")
    _mit(conn, "melle", "b", "1", "Ratsvorsitzender")
    _mit(conn, "melle", "c", "1", "Ratsmitglied")
    _mit(conn, "melle", "d", "1", "1. stellv. Bürgermeister")
    _mit(conn, "melle", "e", "1", "Ratsmitglied")
    _mit(conn, "melle", "f", "1", "Ratsmitglied", bis="2020-10-31")       # ausgeschieden
    _mit(conn, "melle", "d", "2", "Vorsitzender")
    conn.commit()
    return conn


def test_nur_raete_mit_laufender_besetzung(melle):
    r, _ = _bauen(melle, ["melle"])

    assert list(r) == ["melle:1"]
    rat = r["melle:1"]
    assert {k: rat[k] for k in ("slug", "stadt", "kommune", "gremium_id", "name", "sitze")} == {
        "slug": "melle", "stadt": "Melle", "kommune": None, "gremium_id": "melle:1",
        "name": "Rat der Stadt Melle", "sitze": 5}
    assert rat["kuenftig"] is None


def test_mitglieder_eine_zeile_je_person_mit_rollen_amt_und_fraktionsschluessel(melle):
    r, res = _bauen(melle, ["melle"])
    zeilen = {m["name"]: m for m in r["melle:1"]["mitglieder"]}

    assert zeilen["Gerhard Boßmann"]["rollen"] == ["Ratsmitglied", "Ratsvorsitzender"]
    assert zeilen["Gerhard Boßmann"]["amt"] == "Ratsvorsitzender"
    assert zeilen["Anja Probst"]["amt"] is None
    assert zeilen["Anja Probst"]["fraktion"] == "CDU-Fraktion"
    assert zeilen["Anja Probst"]["fraktion_key"] == "CDU"
    assert zeilen["Petra Grün"]["fraktion_key"] == "Grüne"
    assert "Hans Alt" not in zeilen
    ids = {p["name"]: p["canonical_id"] for p in res["profiles"]}
    assert zeilen["Anja Probst"]["person_ref"] == ids["Anja Probst"]


def test_fraktionsbloecke_zaehlen_personen_nach_schluessel(melle):
    r, _ = _bauen(melle, ["melle"])

    assert r["melle:1"]["fraktionen"] == [
        {"key": "CDU", "label": "CDU", "sitze": 2, "parteien": ["CDU"]},
        {"key": "Grüne", "label": "Grüne", "sitze": 1, "parteien": ["Grüne"]},
        {"key": "SPD", "label": "SPD", "sitze": 1, "parteien": ["SPD"]},
        {"key": "parteilos", "label": "parteilos", "sitze": 1, "parteien": []},
    ]


def test_vorsitz_und_spitzenaemter(melle):
    r, _ = _bauen(melle, ["melle"])
    rat = r["melle:1"]

    assert rat["vorsitz"]["name"] == "Gerhard Boßmann"
    assert [(s["rang"], s["amt"], s["name"]) for s in rat["spitze"]] == [
        (1, "Bürgermeisterin", "Andrea Rehaag"),
        (2, "1. stellv. Bürgermeister", "Uwe Plass"),
        (3, "Ratsvorsitzender", "Gerhard Boßmann"),
    ]
    assert rat["spitze"][0]["fraktion"] == "parteilos"
    assert rat["spitze"][0]["person_ref"]


def test_kuenftiger_rat_steht_daneben(melle):
    ab = (date.today() + timedelta(days=30)).isoformat()
    _person(melle, "melle", "g", "Lena Neu", "Volt")
    _mit(melle, "melle", "g", "1", "Ratsmitglied", von=ab)
    _mit(melle, "melle", "c", "1", "Ratsmitglied neu", von=ab)
    melle.commit()

    r, _ = _bauen(melle, ["melle"])
    k = r["melle:1"]["kuenftig"]

    assert k["ab"] == ab
    assert sorted(m["name"] for m in k["mitglieder"]) == ["Anja Probst", "Lena Neu"]
    assert {f["key"]: f["sitze"] for f in k["fraktionen"]} == {"CDU": 1, "Volt": 1}
    # Die laufende Besetzung bleibt, wie sie ist.
    assert "Lena Neu" not in {m["name"] for m in r["melle:1"]["mitglieder"]}


def test_amtsportal_ordnet_buergermeister_der_eigenen_gemeinde_zu():
    conn = _conn()
    for sid, gem in (("10", "Gemeinde Lindendorf"), ("11", "Gemeinde Westerdorf")):
        _gremium(conn, "insel", sid, "Gemeindevertretung", "Rat",
                 stadt="Amt Probeinsel", kommune=gem)
    _person(conn, "insel", "x", "Kai Lehmann", "CDU", stadt="Amt Probeinsel")
    _person(conn, "insel", "y", "Ole Brandt", "SPD", stadt="Amt Probeinsel")
    _mit(conn, "insel", "x", "10", "Bürgermeister")
    _mit(conn, "insel", "y", "11", "Bürgermeister")
    conn.commit()

    r, _ = _bauen(conn, ["insel"])

    assert r["insel:10"]["kommune"] == "Gemeinde Lindendorf"
    assert [s["name"] for s in r["insel:10"]["spitze"]] == ["Kai Lehmann"]
    assert [s["name"] for s in r["insel:11"]["spitze"]] == ["Ole Brandt"]


def test_amt_mit_aufzaehlung_steht_ganz_an_der_spitze():
    """Dieselbe Rollenzerlegung wie im Dossier (`aemter.rollen`): am rohen
    Komma geschnitten hieße das Amt nur „… der Ortsteile Haxtum", fände sich
    im Profil nicht wieder, und die Person fiele still aus der Spitze."""
    conn = _conn()
    _gremium(conn, "aurich", "1", "Rat der Stadt Aurich", "Rat", stadt="Stadt Aurich")
    _person(conn, "aurich", "x", "Hanna Haxtum", "SPD", stadt="Stadt Aurich")
    _mit(conn, "aurich", "x", "1", "Mitglied, Bürgermeister der Ortsteile Haxtum, Rahe und Kirchdorf")
    conn.commit()

    r, _ = _bauen(conn, ["aurich"])

    assert [s["amt"] for s in r["aurich:1"]["spitze"]] == [
        "Bürgermeister der Ortsteile Haxtum, Rahe und Kirchdorf"]


def test_nur_die_uebergebenen_slugs(melle):
    _gremium(melle, "belm", "1", "Rat der Gemeinde Belm", "Rat", stadt="Belm")
    _person(melle, "belm", "z", "Zora Belmer", "CDU", stadt="Belm")
    _mit(melle, "belm", "z", "1", "Ratsmitglied")
    melle.commit()

    r, _ = _bauen(melle, ["belm"])

    assert list(r) == ["belm:1"]


def test_platzhalter_sind_keine_sitze(melle):
    _person(melle, "melle", "nn", "N.N.")
    _mit(melle, "melle", "nn", "1", "Ratsmitglied")
    melle.commit()

    r, _ = _bauen(melle, ["melle"])

    assert r["melle:1"]["sitze"] == 5


# --- Fortschreiben ----------------------------------------------------------

def test_fortschreiben_ersetzt_nur_die_gescrapten_slugs():
    alt = {"v": 1, "stand": "2026-09-28T05:00:00Z", "raete": {
        "melle:1": {"slug": "melle", "name": "alt"},
        "belm:1": {"slug": "belm", "name": "bleibt"},
        "melle:9": {"slug": "melle", "name": "verschwunden"}}}
    neu = {"melle:1": {"slug": "melle", "name": "neu"}}

    doc = raete.fortschreiben(alt, neu, ["melle"], "2026-10-07T05:00:00Z")

    assert doc == {"v": 1, "stand": "2026-10-07T05:00:00Z", "raete": {
        "melle:1": {"slug": "melle", "name": "neu"},
        "belm:1": {"slug": "belm", "name": "bleibt"}}}


def test_fortschreiben_ohne_altstand():
    doc = raete.fortschreiben(None, {"melle:1": {"slug": "melle"}}, ["melle"], "t")
    assert doc["raete"] == {"melle:1": {"slug": "melle"}}


def test_kaputter_altstand_wird_nicht_ueberschrieben():
    with pytest.raises(ValueError):
        raete.fortschreiben(["kaputt"], {}, ["melle"], "t")


def test_ortsbuergermeister_gehoert_nicht_an_den_rat(melle):
    """Ortsbürgermeister und Ortsratsvorsitz sind Ämter des Ortsrats; an der
    Spitze des Rates stünden sonst in Melle acht Bürgermeister."""
    _gremium(melle, "melle", "3", "Ortsrat Buer", "Ortsrat")
    _person(melle, "melle", "o", "Otto Buer", "CDU")
    _mit(melle, "melle", "o", "3", "Ortsbürgermeister")
    _mit(melle, "melle", "o", "1", "Ratsmitglied")
    melle.commit()

    r, _ = _bauen(melle, ["melle"])

    assert "Otto Buer" not in [s["name"] for s in r["melle:1"]["spitze"]]


def test_schreibe_verliert_den_fremden_schreiber_nicht():
    """Ein zweiter Schreiber (Handlauf einer Kommune) genau in der Lücke
    zwischen Lesen und Schreiben: seine Kommune bleibt stehen (CAS)."""
    import fake_gcs
    bucket = fake_gcs.FakeBucket()
    bucket.setze(raete.RAETE_KEY, {"v": 1, "stand": "t0", "raete": {}})
    fremd = {"n": 0}

    def dazwischen():
        if not fremd["n"]:
            fremd["n"] += 1
            bucket.setze(raete.RAETE_KEY, {"v": 1, "stand": "t1",
                                           "raete": {"belm:1": {"slug": "belm"}}})
    bucket.vor_put = dazwischen

    raete.schreibe(bucket, {"melle:1": {"slug": "melle"}}, ["melle"], stand="t2")

    assert set(bucket.json(raete.RAETE_KEY)["raete"]) == {"belm:1", "melle:1"}


def test_verwaltung_und_gaeste_sind_keine_sitze(melle):
    """Ein Amtsportal führt den Amtsdirektor in allen Gemeindevertretungen, ein
    anderes die Rolle „Verwaltung": dieselbe Regel wie der Abdeckungs-Wächter."""
    _person(melle, "melle", "v", "Vera Verwaltung")
    _person(melle, "melle", "w", "Willi Direktor")
    _mit(melle, "melle", "v", "1", "Verwaltung")
    _mit(melle, "melle", "w", "1", "Amtsdirektor")
    melle.commit()

    r, _ = _bauen(melle, ["melle"])

    namen = {m["name"] for m in r["melle:1"]["mitglieder"]}
    assert r["melle:1"]["sitze"] == 5
    assert not namen & {"Vera Verwaltung", "Willi Direktor"}


def test_partei_je_mitglied_und_aus_der_gruppe_erschlossen():
    """Musterstadt: „Gruppe Grüne/Linke", mehrere Mitglieder mit Herkunft Grüne
    im RIS, eines ohne. Die Gruppe besteht nur aus den Parteien ihres Namens, also ist
    das eine fehlende Linke — erschlossen, und als erschlossen markiert."""
    conn = _conn()
    _gremium(conn, "os", "1", "Rat der Stadt Musterstadt", "Rat", stadt="Musterstadt")
    for sid, name, fraktion, partei in [
        ("a", "Anke Grün", "Gruppe Grüne/Linke", "Bündnis 90/Die Grünen"),
        ("b", "Bernd Grün", "Gruppe Grüne/Linke", "Bündnis 90/Die Grünen"),
        ("c", "Clara Links", "Gruppe Grüne/Linke", None),
        ("d", "Dora Gelb", "Gruppe FDP/Freie Wähler", None),
        ("e", "Egon Gelb", "Gruppe FDP/Freie Wähler", None),
        ("f", "Fritz Rot", "SPD-Fraktion", "SPD"),
        ("g", "Gina Ohne", "ohne Fraktion", "parteilos"),
    ]:
        _person(conn, "os", sid, name, fraktion, stadt="Musterstadt", partei=partei)
        _mit(conn, "os", sid, "1", "Ratsmitglied")
    conn.commit()

    rat = _bauen(conn, ["os"])[0]["os:1"]
    m = {x["name"]: x for x in rat["mitglieder"]}
    f = {x["key"]: x for x in rat["fraktionen"]}

    assert m["Anke Grün"]["partei"] == "Grüne" and "partei_erschlossen" not in m["Anke Grün"]
    assert m["Clara Links"]["partei"] == "Linke" and m["Clara Links"]["partei_erschlossen"] is True
    assert m["Fritz Rot"]["partei"] == "SPD"
    # Ohne jede Herkunft lässt sich in der FDP/Freie-Wähler-Gruppe nichts erschließen.
    assert "partei" not in m["Dora Gelb"]
    assert m["Gina Ohne"]["partei"] == "parteilos"
    assert f["Gruppe Grüne/Linke"]["parteien"] == ["Grüne", "Linke"]
    assert f["Gruppe FDP/Freie Wähler"]["parteien"] == ["FDP", "Freie Wähler"]
    assert f["SPD"]["parteien"] == ["SPD"]


def test_keine_erschliessung_wenn_die_gruppe_nicht_zu_ihrem_namen_passt():
    conn = _conn()
    _gremium(conn, "os", "1", "Rat", "Rat", stadt="Musterstadt")
    for sid, name, partei in [("a", "Anna Acker", "Bündnis 90/Die Grünen"), ("b", "Bert Berg", "CDU"),
                             ("c", "Carl Cord", None)]:
        _person(conn, "os", sid, name, "Gruppe Grüne/Linke", stadt="Musterstadt", partei=partei)
        _mit(conn, "os", sid, "1", "Ratsmitglied")
    conn.commit()

    m = {x["name"]: x for x in _bauen(conn, ["os"])[0]["os:1"]["mitglieder"]}
    assert "partei" not in m["Carl Cord"]


def test_parteilos_und_waehlerlisten_werden_nie_erschlossen():
    conn = _conn()
    _gremium(conn, "os", "1", "Rat", "Rat", stadt="Musterstadt")
    for sid, name, fraktion, partei in [
        ("a", "Anna Acker", "Gruppe Grüne/Linke", "Bündnis 90/Die Grünen"),
        ("b", "Bert Berg", "Gruppe Grüne/Linke", "parteilos"),
        ("c", "Carl Cord", "GRÜNE/FDP/BWG-Gruppe", "Bündnis 90/Die Grünen"),
        ("d", "Dora Dorn", "GRÜNE/FDP/BWG-Gruppe", None),
    ]:
        _person(conn, "os", sid, name, fraktion, stadt="Musterstadt", partei=partei)
        _mit(conn, "os", sid, "1", "Ratsmitglied")
    conn.commit()

    m = {x["name"]: x for x in _bauen(conn, ["os"])[0]["os:1"]["mitglieder"]}
    # Ausdrücklich parteilos ist eine Angabe, keine Lücke.
    assert m["Bert Berg"]["partei"] == "parteilos"
    assert "partei_erschlossen" not in m["Bert Berg"]
    assert "partei" not in m["Dora Dorn"]


def test_mehrere_ohne_angabe_werden_nicht_erschlossen():
    """Sind zwei ohne Herkunft, muss nur EINER die fehlende Partei sein; der
    andere kann zur bekannten gehören. Sicher ist der Schluss nur bei einem."""
    conn = _conn()
    _gremium(conn, "os", "1", "Rat", "Rat", stadt="Musterstadt")
    for sid, name, partei in [("a", "Anna Acker", "SPD"), ("b", "Bert Berg", None), ("c", "Carl Cord", None)]:
        _person(conn, "os", sid, name, "Gruppe SPD/Grüne", stadt="Musterstadt", partei=partei)
        _mit(conn, "os", sid, "1", "Ratsmitglied")
    conn.commit()

    m = {x["name"]: x for x in _bauen(conn, ["os"])[0]["os:1"]["mitglieder"]}
    assert "partei" not in m["Bert Berg"] and "partei" not in m["Carl Cord"]
