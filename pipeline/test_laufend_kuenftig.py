"""Ein Mandat, das erst beginnt, läuft noch nicht.

Nach der Kommunalwahl vom 13.09.2026 beginnt die neue Wahlperiode am
01.11.2026. Trägt ein RIS die Gewählten vorab ein (OParl `startDate`
2026-11-01), zählte `store.laufend_am` sie sofort mit: es prüfte nur das Ende.
Der Musterstädter Rat stünde bis zum Amtsantritt mit rund 100 statt 51
Mitgliedern im Popover, die Neuen als amtierend im Dossier.
"""
import pytest

import s3gremien
import store

VORHER, LETZTER_TAG, AMTSANTRITT = "2026-10-02", "2026-10-31", "2026-11-01"


@pytest.mark.parametrize("von,bis,erwartet", [
    ("2026-11-01", None, (False, False, True)),           # neu gewählt
    ("2021-11-01", "2026-10-31", (True, True, False)),    # scheidet aus
    (None, None, (True, True, True)),                     # undatiert
    ("2021-11-01", None, (True, True, True)),             # läuft weiter
])
def test_laufend_am_kennt_beginn_und_ende(von, bis, erwartet):
    tage = (VORHER, LETZTER_TAG, AMTSANTRITT)
    assert tuple(store.laufend_am(bis, t, von=von) for t in tage) == erwartet


@pytest.mark.parametrize("von,bis", [
    ("2026-11-01", None), ("2021-11-01", "2026-10-31"), (None, None),
    ("2021-11-01", None), (None, "2026-10-31"), ("2026-11-01", "2031-10-31"),
])
def test_sql_laufend_sagt_dasselbe_wie_laufend_am(von, bis):
    conn = store.connect(":memory:")
    conn.execute("CREATE TABLE m (von TEXT, bis TEXT)")
    conn.execute("INSERT INTO m VALUES (?, ?)", (von, bis))
    for t in (VORHER, LETZTER_TAG, AMTSANTRITT):
        sql = conn.execute(f"SELECT COUNT(*) FROM m WHERE {store.sql_laufend()}", (t,)).fetchone()[0]
        assert bool(sql) == store.laufend_am(bis, t, von=von), (von, bis, t)


def test_laufend_am_verlangt_den_beginn():
    # Wer `von` weglässt, hätte die Regel stillschweigend halbiert.
    with pytest.raises(TypeError):
        store.laufend_am(None, VORHER)


def _rat():
    conn = store.connect(":memory:")
    store.init_db(conn)
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "g1", "name": "Rat der Stadt Musterstadt"})
    for sid, name in (("1", "Anna Alt"), ("2", "Bernd Bleibt"), ("3", "Clara Neu")):
        store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                   "source_id": sid, "name": name, "nachname": name.split()[1]})
    m = lambda sid, von, bis=None: store.upsert_mitgliedschaft(
        conn, "oparla", f"oparla:{sid}", "oparla:g1", "Ratsmitglied", von=von, bis=bis)
    m("1", "2021-11-01", "2026-10-31")
    m("2", "2016-11-01")
    m("3", "2026-11-01")
    conn.commit()
    return conn


def _namen(conn, stichtag):
    return [x["name"] for x in s3gremien.build_for_slug(conn, "oparla", stichtag=stichtag)[0]["mitglieder"]]


def test_rat_zeigt_die_neugewaehlte_erst_ab_amtsantritt():
    conn = _rat()
    assert sorted(_namen(conn, VORHER)) == ["Anna Alt", "Bernd Bleibt"]
    assert sorted(_namen(conn, AMTSANTRITT)) == ["Bernd Bleibt", "Clara Neu"]


def test_gremium_der_neuen_wahlperiode_ist_nicht_aufgeloest():
    # Eine Fraktion, die es erst ab dem 01.11. gibt, hat heute niemanden. Das
    # ist kein Beleg dafür, dass sie aufgelöst wurde.
    conn = _rat()
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": "f9", "name": "Fraktion Neu"})
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:3", "oparla:f9",
                                "Fraktionsmitglied", von=AMTSANTRITT)
    conn.commit()
    fraktion = next(g for g in s3gremien.build_for_slug(conn, "oparla", stichtag=VORHER)
                    if g["name"] == "Fraktion Neu")
    assert fraktion["mitglieder"] == []
    assert "aufgeloest" not in fraktion


# --- OParl: künftige Periode beim Falten --------------------------------------
import adapter_oparl as O  # noqa: E402

_ORG = "https://oparl-a.example.org/oparl/organizations/gr/1000001"


def _oparl(*perioden):
    person = {"id": "https://oparl-a.example.org/oparl/persons/9108849",
              "web": "https://oparl-a.example.org/public/KP020?KPLFDNR=9108849",
              "name": "Anna Beispiel",
              "membership": [{"organization": _ORG, "role": "Ratsmitglied", "startDate": von,
                              **({"endDate": bis} if bis else {})} for von, bis in perioden]}
    return O.person_to_records(person, {_ORG: "Rat der Stadt Musterstadt"}, stichtag=VORHER)


def test_rueckkehrerin_sitzt_nicht_ueber_die_luecke_hinweg_im_rat():
    # 2016–2021 im Rat, ausgeschieden, 2026 wiedergewählt: gefaltet ergäbe das
    # „seit 2016, läuft", und sie stünde heute im Rat.
    mits = _oparl(("2016-11-01", "2021-10-31"), (AMTSANTRITT, None))["mitgliedschaften"]
    assert [(m["von"], m["bis"]) for m in mits] == [("2016-11-01", "2021-10-31")]


def test_erstgewaehlte_behaelt_ihr_kuenftiges_mandat():
    # Wer nur das neue Mandat hat, verliert es nicht: es ist die Quelle, und am
    # 01.11. muss es da sein, ohne dass jemand etwas nachholt.
    mits = _oparl((AMTSANTRITT, None))["mitgliedschaften"]
    assert [(m["von"], m["bis"]) for m in mits] == [(AMTSANTRITT, None)]


def test_wiedergewaehlter_bleibt_durchgehend_im_rat():
    mits = _oparl(("2021-11-01", LETZTER_TAG), (AMTSANTRITT, None))["mitgliedschaften"]
    assert len(mits) == 1 and store.laufend_am(mits[0]["bis"], VORHER, von=mits[0]["von"])


# --- Personen: gewählt, noch nicht im Amt -------------------------------------
import datetime  # noqa: E402

import s3personen  # noqa: E402
from test_personen_index_felder import _conn as _p_conn, _eintrag, _gremium, _person  # noqa: E402


def test_erstgewaehlte_ist_weder_amtierend_noch_ehemalig():
    # „ehemalig" wäre falsch, „amtierend" auch: sie sitzt ab dem Beginn im Rat.
    beginn = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    conn = _p_conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "5", "Dora Gewählt")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:5", "oparla:g1",
                                "Ratsmitglied", von=beginn)
    conn.commit()
    built = s3personen.build_from_db(conn)
    e = _eintrag(built, "Dora Gewählt")
    assert e["aktuell"] is False and e["ab"] == beginn and e["gremien"] == 0
    profil = next(p for p in built["profiles"] if p["canonical_id"] == e["canonical_id"])
    assert [(m["aktuell"], m.get("kuenftig")) for m in profil["mitgliedschaften"]] == [(False, True)]


def test_ehemalige_und_amtierende_tragen_kein_ab():
    conn = _p_conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "6", "Emil Alt")
    _person(conn, "7", "Frida Da")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:6", "oparla:g1",
                                "Ratsmitglied", von="2016-11-01", bis="2021-10-31")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:7", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01")
    conn.commit()
    built = s3personen.build_from_db(conn)
    assert "ab" not in _eintrag(built, "Emil Alt")
    assert "ab" not in _eintrag(built, "Frida Da")


# --- Journal: Vorab-Eintrag und Amtswechsel -----------------------------------
import mitgliedschafts_historie as mh  # noqa: E402
from test_mitgliedschafts_historie import _conn as _h_conn, _rollen, _zeile  # noqa: E402


def test_vorab_eingetragene_neue_bekommen_noch_kein_beobachtungsintervall():
    conn = _h_conn()
    _zeile(conn, "1", "Neu Gewählt", von=AMTSANTRITT, run_ts=VORHER)
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], VORHER), VORHER)
    assert "belegt" not in _rollen(stand)


def test_der_amtswechsel_loest_kein_leer_signal_aus():
    # 12 Alte mit Ende 31.10., davor schon 12 Neue mit Beginn 01.11. eingetragen.
    vorher = _h_conn()
    for i in range(12):
        _zeile(vorher, f"a{i}", f"Alt {i}", von="2021-11-01", bis=LETZTER_TAG, run_ts=VORHER)
        _zeile(vorher, f"n{i}", f"Neu {i}", von=AMTSANTRITT, run_ts=VORHER)
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(vorher, ["melle"], VORHER), VORHER)
    assert mh.pruefe_leerlauf(mh.leer(), mh.lauf_snapshot(vorher, ["melle"], VORHER)) == []

    danach = _h_conn()
    for i in range(12):
        _zeile(danach, f"a{i}", f"Alt {i}", von="2021-11-01", bis=LETZTER_TAG, run_ts="2026-11-02")
        _zeile(danach, f"n{i}", f"Neu {i}", von=AMTSANTRITT, run_ts="2026-11-02")
    snap = mh.lauf_snapshot(danach, ["melle"], "2026-11-02")
    assert mh.pruefe_leerlauf(alt, snap) == []
    neu = mh.merge(alt, snap, "2026-11-02")
    assert _rollen(neu, person="melle:n0")["belegt"] == [{"ab": "2026-11-02", "bis": "2026-11-02"}]


# --- Datierte Besetzung: angekündigt, aber nie angetreten ---------------------
import gremien_besetzung as gb  # noqa: E402
from test_gremien_besetzung import _conn as _b_conn, _gefaltet, _stand, _zeile as _b_zeile  # noqa: E402
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)


def test_ein_zurueckgezogener_vorab_eintrag_bleibt_kein_phantom_im_gremium():
    # Vorab eingetragen, vor dem 01.11. wieder gelöscht (Mandat abgelehnt,
    # Nachrücker). Das Journal nimmt nichts zurück; ohne Beobachtung darf die
    # Zeile deshalb keinem Stichtag zugeordnet werden.
    conn = _b_conn()
    for i in range(3):
        _b_zeile(conn, f"a{i}", f"Alt {i}", von="2021-11-01", run_ts=VORHER)
    _b_zeile(conn, "x", "Phantom Weg", von=AMTSANTRITT, run_ts=VORHER)
    alt = _stand(conn, VORHER)

    ohne = _b_conn()
    for i in range(3):
        _b_zeile(ohne, f"a{i}", f"Alt {i}", von="2021-11-01", run_ts="2026-10-09")
    stand = _stand(ohne, "2026-10-09", alt=alt)
    namen = [z["name"] for z in gb.am_stichtag(gb.baue_slug(stand, "melle")["melle:g1"], "2026-11-15")]
    assert "Phantom Weg" not in namen


def test_wiedergewaehlte_mit_mehreren_perioden_behaelt_kein_altes_ende_im_journal():
    # ALLRIS vor dem 01.11.: die künftige Periode fällt weg, übrig bleibt
    # 2021–31.10.2026. Danach faltet der Adapter beide Perioden (von/bis leer,
    # perioden=2). Das alte Ende darf im Journal nicht stehen bleiben, sonst
    # fehlt sie in der datierten Besetzung, während gremien.json sie zeigt.
    conn = _b_conn()
    _b_zeile(conn, "1", "Anna Bleibt", von="2021-11-01", bis=LETZTER_TAG, run_ts=VORHER)
    alt = _stand(conn, VORHER)

    danach = _b_conn()
    _gefaltet(danach, "1", "Anna Bleibt", run_ts="2026-11-02")
    stand = _stand(danach, "2026-11-02", alt=alt)
    rolle = stand["slugs"]["melle"]["mitgliedschaften"]["melle:g1"]["melle:1"]["rollen"]["Ratsmitglied"]
    assert "bis" not in rolle


# --- Zurückgezogen vor Beginn: weder künftig noch laufend ---------------------
def test_ein_vor_beginn_geschlossenes_mandat_ist_nicht_kuenftig():
    # `close_stale_mitgliedschaften` schliesst eine Zeile, die das RIS nicht
    # mehr führt, auf den Lauftag. Liegt der vor dem angekündigten Beginn, hat
    # das Mandat nie begonnen und beginnt auch nicht mehr.
    assert not store.kuenftig_am(AMTSANTRITT, VORHER, bis="2026-10-09")
    assert store.kuenftig_am(AMTSANTRITT, VORHER, bis=None)
    assert store.kuenftig_am(AMTSANTRITT, VORHER, bis="2031-10-31")


def test_zurueckgezogenes_vorab_mandat_steht_nicht_als_gewaehlt_in_der_liste():
    beginn = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    conn = _p_conn()
    _gremium(conn, "g1", "Rat")
    _gremium(conn, "f1", "Fraktion Neu")
    _person(conn, "8", "Gustav Zurück")
    for gid in ("g1", "f1"):
        store.upsert_mitgliedschaft(conn, "oparla", "oparla:8", f"oparla:{gid}",
                                    "Mitglied", von=beginn)
    conn.commit()
    store.close_stale_mitgliedschaften(conn, "oparla", datetime.date.today().isoformat())
    conn.commit()
    built = s3personen.build_from_db(conn)
    e = _eintrag(built, "Gustav Zurück")
    assert "ab" not in e
    profil = next(p for p in built["profiles"] if p["canonical_id"] == e["canonical_id"])
    assert not any(m.get("kuenftig") for m in profil["mitgliedschaften"])
    fraktion = next(g for g in s3gremien.build_for_slug(conn, "oparla")
                    if g["name"] == "Fraktion Neu")
    assert fraktion.get("aufgeloest") is True
