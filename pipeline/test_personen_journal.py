"""Das Veränderungs-Journal der Mandatsträger-Seite (`data/personen-journal.json`).

`personen-aenderungen.json` hält nur den letzten Lauf und speist die
Personen-Abos. Die Kachel „Veränderungen" braucht 30 Tage im eigenen Gebiet:
das Journal schreibt die Ereignisse jedes gesunden Laufs fort (120 Tage),
dazu zwei Arten, die das Abo nicht kennt (`person_neu`) bzw. nicht sieht
(Umbenennung eines Gremiums, still gefaltet). Die Abo-Datei bleibt unberührt.
"""
import json
from datetime import datetime, timedelta, timezone

import abo_person
import person_changes as PC
from test_person_changes import FakeBucket, _json


def profil(pid, name, stadt="Melle", fraktion="CDU", gremien=(("melle:rat", "Rat der Stadt Melle", "Ratsmitglied", "Rat"),)):
    return {
        "canonical_id": pid, "name": name, "kommunen": [stadt],
        "mitgliedschaften": [
            {"gremium_id": gid, "gremium_name": gname, "rolle": rolle, "gremium_art": art,
             "stadt": stadt, "fraktion": fraktion, "bis": None, "aktuell": True}
            for gid, gname, rolle, art in gremien],
    }


SCHUL = ("melle:schul", "Schul- und Sportausschuss", "Mitglied", "Ausschuss")
SCHUL_VORSITZ = ("melle:schul", "Schul- und Sportausschuss", "Vorsitzender", "Ausschuss")
RAT = ("melle:rat", "Rat der Stadt Melle", "Ratsmitglied", "Rat")


def _stand(*profile):
    return PC.stand_aus_profilen(list(profile))


def test_vorsitz_wird_zum_journal_ereignis_mit_gremienart():
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    neu = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL_VORSITZ)))

    ev = PC.journal_ereignisse(alt, neu)

    assert ev == [{"typ": "vorsitz", "person_id": "p-1", "name": "Anja Probst",
                   "kommune": "Melle", "gremium": "Schul- und Sportausschuss",
                   "gremium_art": "Ausschuss", "alt": "Mitglied", "neu": "Vorsitz",
                   "text": "Vorsitz übernommen: Schul- und Sportausschuss"}]


def test_texte_sind_saetze_ohne_gedankenstriche():
    alt = _stand(profil("p-1", "Anja Probst", fraktion="CDU", gremien=(RAT, SCHUL)),
                 profil("p-2", "Gerd Hoffmann"))
    neu = _stand(profil("p-1", "Anja Probst", fraktion="SPD", gremien=(RAT,)))

    texte = {e["typ"]: e["text"] for e in PC.journal_ereignisse(alt, neu)}

    assert texte == {"fraktionswechsel": "Fraktion gewechselt von CDU zu SPD",
                     "gremium_beendet": "Nicht mehr im Gremium: Schul- und Sportausschuss",
                     "ausgeschieden": "Wird in Melle nicht mehr geführt"}
    assert not any(z in t for t in texte.values() for z in "–—")


def test_beendetes_gremium_nimmt_die_art_aus_dem_alten_stand():
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    neu = _stand(profil("p-1", "Anja Probst", gremien=(RAT,)))

    (e,) = PC.journal_ereignisse(alt, neu)

    assert (e["typ"], e["gremium_art"]) == ("gremium_beendet", "Ausschuss")


def test_alt_stand_ohne_art_ergibt_null():
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    for g in alt["p-1"]["gremien"].values():
        g.pop("art")
    neu = _stand(profil("p-1", "Anja Probst", gremien=(RAT,)))

    (e,) = PC.journal_ereignisse(alt, neu)

    assert e["gremium_art"] is None


# --- person_neu -------------------------------------------------------------

def test_neue_person_in_bekannter_kommune_ist_person_neu():
    alt = _stand(profil("p-1", "Anja Probst"))
    neu = _stand(profil("p-1", "Anja Probst"), profil("p-9", "Neele Neu"))

    (e,) = PC.journal_ereignisse(alt, neu)

    assert e == {"typ": "person_neu", "person_id": "p-9", "name": "Neele Neu",
                 "kommune": "Melle", "gremium": "Rat der Stadt Melle", "gremium_art": "Rat",
                 "alt": None, "neu": None, "text": "Neu in Melle: Rat der Stadt Melle"}


def test_erstsichtung_einer_neuen_kommune_ist_kein_person_neu():
    alt = _stand(profil("p-1", "Anja Probst"))
    neu = _stand(profil("p-1", "Anja Probst"),
                 profil("p-9", "Neele Neu", stadt="Mustersiel auf Probeinsel",
                        gremien=(("insel:sv", "Stadtvertretung", "Mitglied", "Rat"),)))

    assert PC.journal_ereignisse(alt, neu) == []


def test_gewaehlt_noch_nicht_im_amt_nennt_den_beginn():
    alt = _stand(profil("p-1", "Anja Probst"))
    gewaehlt = profil("p-9", "Neele Neu")
    gewaehlt["mitgliedschaften"] = [{**gewaehlt["mitgliedschaften"][0], "aktuell": False,
                                     "kuenftig": True, "von": "2026-11-01"}]
    neu = _stand(profil("p-1", "Anja Probst"), gewaehlt)

    (e,) = PC.journal_ereignisse(alt, neu)

    assert e["typ"] == "person_neu"
    assert e["text"] == "Gewählt in Melle, im Amt ab 01.11.2026"


def test_person_neu_nur_wenn_gemeldet_wird():
    alt = _stand(profil("p-1", "Anja Probst"))
    neu = _stand(profil("p-1", "Anja Probst"), profil("p-9", "Neele Neu"))

    assert PC.journal_ereignisse(alt, neu, melden=False) == []


def test_neue_id_derselben_person_ist_kein_wechsel():
    """Ein geänderter Merge vergibt eine neue canonical_id: „ausgeschieden" und
    „neu" am selben Namen in derselben Kommune sind ein Artefakt, keine Nachricht."""
    alt = _stand(profil("p-1", "Anja Probst"), profil("p-2", "Gerd Hoffmann"))
    neu = _stand(profil("p-1", "Anja Probst"), profil("p-3", "Gerd Hoffmann"))

    assert PC.journal_ereignisse(alt, neu) == []


# --- Umbenennung ------------------------------------------------------------

def _rat(pid, name, gid, gname):
    return profil(pid, name, gremien=((gid, gname, "Mitglied", "Ausschuss"),))


def test_umbenanntes_gremium_ist_still():
    namen = [f"Person {i}" for i in range(10)]
    alt = _stand(*[_rat(f"p-{i}", n, "melle:alt", "Bauausschuss") for i, n in enumerate(namen)])
    # Neun der zehn sitzen im neu benannten Gremium, eine ist raus.
    neu = _stand(*[_rat(f"p-{i}", n, "melle:neu", "Ausschuss für Bauen und Umwelt")
                   for i, n in enumerate(namen[:9])],
                 profil("p-9", namen[9], gremien=(RAT,)))

    ev = PC.journal_ereignisse(alt, neu)

    assert [(e["typ"], e["person_id"]) for e in ev] == [("gremium_beendet", "p-9"),
                                                        ("gremium_neu", "p-9")]


def test_zu_wenig_gemeinsame_mitglieder_ist_keine_umbenennung():
    alt = _stand(*[_rat(f"p-{i}", f"Person {i}", "melle:alt", "Bauausschuss") for i in range(5)])
    neu = _stand(*[_rat(f"p-{i}", f"Person {i}", "melle:neu", "Umweltausschuss") for i in range(3)],
                 *[profil(f"p-{i}", f"Person {i}", gremien=(RAT,)) for i in range(3, 5)])

    ev = PC.journal_ereignisse(alt, neu)

    assert sum(1 for e in ev if e["gremium"] == "Umweltausschuss") == 3


def test_das_abo_sieht_die_faltung_nicht():
    """Das Journal faltet, `diff` (Abo) bleibt wie vorher."""
    alt = _stand(*[_rat(f"p-{i}", f"Person {i}", "melle:alt", "Bauausschuss") for i in range(5)])
    neu = _stand(*[_rat(f"p-{i}", f"Person {i}", "melle:neu", "Bauausschuss neu") for i in range(5)])

    assert PC.journal_ereignisse(alt, neu) == []
    assert len(PC.diff(alt, neu)) == 10


# --- Fortschreiben ----------------------------------------------------------

def _jetzt():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


EV = {"typ": "vorsitz", "person_id": "p-1", "name": "Anja Probst", "kommune": "Melle",
      "gremium": "Schul- und Sportausschuss", "gremium_art": "Ausschuss",
      "alt": "Mitglied", "neu": "Vorsitz", "text": "Vorsitz übernommen: Schul- und Sportausschuss"}


def test_fortschreiben_legt_lauf_und_ereignis_mit_id_an():
    jetzt = _jetzt()
    j = PC.journal_fortschreiben(None, [EV], _iso(jetzt), jetzt=jetzt)

    assert j["v"] == 1
    assert j["laeufe"] == [{"run_ts": _iso(jetzt), "anzahl": 1}]
    assert j["ereignisse"] == [{"id": abo_person.ereignis_id(EV), "erkannt": _iso(jetzt), **EV}]


def test_fortschreiben_dedupliziert_und_behaelt_die_erste_erkennung():
    jetzt = _jetzt()
    vorige = _iso(jetzt - timedelta(days=7))
    j = PC.journal_fortschreiben(None, [EV], vorige, jetzt=jetzt)
    j = PC.journal_fortschreiben(j, [EV], _iso(jetzt), jetzt=jetzt)

    assert [e["erkannt"] for e in j["ereignisse"]] == [vorige]
    assert j["laeufe"][-1] == {"run_ts": _iso(jetzt), "anzahl": 0}


def test_fortschreiben_verwirft_was_aelter_als_120_tage_ist():
    jetzt = _jetzt()
    alt = {"v": 1,
           "laeufe": [{"run_ts": _iso(jetzt - timedelta(days=121)), "anzahl": 1},
                      {"run_ts": _iso(jetzt - timedelta(days=119)), "anzahl": 1}],
           "ereignisse": [{**EV, "id": "ev:alt", "erkannt": _iso(jetzt - timedelta(days=121))},
                          {**EV, "id": "ev:jung", "erkannt": _iso(jetzt - timedelta(days=119))}]}

    j = PC.journal_fortschreiben(alt, [], _iso(jetzt), jetzt=jetzt)

    assert [e["id"] for e in j["ereignisse"]] == ["ev:jung"]
    assert len(j["laeufe"]) == 2


def test_fortschreiben_ist_wiederholbar():
    """Der CAS-mutator läuft bei einem Konflikt zweimal auf demselben Stand."""
    jetzt = _jetzt()
    j = PC.journal_fortschreiben(None, [EV], _iso(jetzt), jetzt=jetzt)
    j2 = PC.journal_fortschreiben(json.loads(json.dumps(j)), [EV], _iso(jetzt), jetzt=jetzt)

    assert j2 == j


def test_neueste_ereignisse_zuerst():
    jetzt = _jetzt()
    ev2 = {**EV, "person_id": "p-2", "name": "Gerd Hoffmann"}
    j = PC.journal_fortschreiben(None, [EV], _iso(jetzt - timedelta(days=7)), jetzt=jetzt)
    j = PC.journal_fortschreiben(j, [ev2], _iso(jetzt), jetzt=jetzt)

    assert [e["person_id"] for e in j["ereignisse"]] == ["p-2", "p-1"]


# --- publiziere -------------------------------------------------------------

def test_publiziere_schreibt_das_journal_und_laesst_die_abo_datei_unberuehrt(monkeypatch):
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    PC.publiziere([profil("p-1", "Anja Probst", gremien=(RAT, SCHUL_VORSITZ)),
                   profil("p-9", "Neele Neu")])

    abo = _json(bucket, PC.AENDERUNGEN_KEY)["aenderungen"]
    assert [e["typ"] for e in abo] == ["vorsitz"]
    assert set(abo[0]) == {"typ", "person_id", "name", "kommune", "gremium", "alt", "neu", "text"}
    j = _json(bucket, PC.JOURNAL_KEY)
    assert sorted(e["typ"] for e in j["ereignisse"]) == ["person_neu", "vorsitz"]
    assert j["laeufe"][0]["anzahl"] == 2
    # Die Kennung trifft die des Abos: dieselbe Änderung, derselbe Schlüssel.
    assert abo_person.ereignis_id(abo[0]) in {e["id"] for e in j["ereignisse"]}


def test_publiziere_ohne_meldung_vermerkt_den_lauf_ohne_ereignisse(monkeypatch):
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    PC.publiziere([profil("p-1", "Anja Probst", gremien=(RAT,))], melden=False)

    j = _json(bucket, PC.JOURNAL_KEY)
    assert j["ereignisse"] == [] and j["laeufe"][0]["anzahl"] == 0


def test_kaputtes_journal_wird_nicht_ueberschrieben(monkeypatch):
    """Ein unlesbarer Stand ist kein leerer: 120 Tage Verlauf still zu ersetzen
    wäre genau der stille Ausfall, den niemand bemerkt."""
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8"),
                         PC.JOURNAL_KEY: b'["kein journal"]'})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    PC.publiziere([profil("p-1", "Anja Probst", gremien=(RAT,))])

    assert bucket.objekte[PC.JOURNAL_KEY] == b'["kein journal"]'
    assert PC.LETZTER_JOURNAL_FEHLER


def test_scheitert_das_journal_bleibt_der_vergleichsstand_stehen(monkeypatch):
    """Sonst verglich der nächste Lauf neu gegen neu, und die Ereignisse dieses
    Laufs fehlten im Journal für immer. Das Abo verträgt die Wiederholung: es
    dedupliziert über die Ereignis-Kennung."""
    alt = _stand(profil("p-1", "Anja Probst", gremien=(RAT, SCHUL)))
    roh_alt = json.dumps(alt).encode("utf-8")
    bucket = FakeBucket({PC.STAND_KEY: roh_alt, PC.JOURNAL_KEY: b'["kein journal"]'})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    PC.publiziere([profil("p-1", "Anja Probst", gremien=(RAT, SCHUL_VORSITZ))])

    assert PC.LETZTER_JOURNAL_FEHLER
    assert bucket.objekte[PC.STAND_KEY] == roh_alt
    assert [e["typ"] for e in _json(bucket, PC.AENDERUNGEN_KEY)["aenderungen"]] == ["vorsitz"]


def test_journal_verliert_den_fremden_schreiber_nicht():
    import fake_gcs
    bucket = fake_gcs.FakeBucket()
    jetzt = _jetzt()
    fremd_ev = {**EV, "person_id": "p-2", "name": "Gerd Hoffmann"}
    fremd = {"n": 0}

    def dazwischen():
        if not fremd["n"]:
            fremd["n"] += 1
            bucket.setze(PC.JOURNAL_KEY, PC.journal_fortschreiben(
                None, [fremd_ev], _iso(jetzt - timedelta(days=1)), jetzt=jetzt))
    bucket.vor_put = dazwischen

    PC.schreibe_journal(bucket, [EV], _iso(jetzt))

    assert {e["person_id"] for e in bucket.json(PC.JOURNAL_KEY)["ereignisse"]} == {"p-1", "p-2"}


def test_zusammengefuehrte_person_ist_nicht_ausgeschieden():
    """Ein Merge behält nur eine der alten Kennungen: die andere verschwindet,
    die Person steht aber weiter in derselben Kommune."""
    alt = _stand(profil("p-1", "Anja Probst"), profil("p-2", "Anja Probst"),
                 profil("p-3", "Gerd Hoffmann"))
    neu = _stand(profil("p-1", "Anja Probst"), profil("p-3", "Gerd Hoffmann"))

    assert PC.journal_ereignisse(alt, neu) == []


def test_aufgeteilte_person_ist_nicht_neu():
    alt = _stand(profil("p-1", "Anja Probst"))
    neu = _stand(profil("p-1", "Anja Probst"), profil("p-7", "Anja Probst"))

    assert PC.journal_ereignisse(alt, neu) == []


def test_unlesbarer_beginn_ergibt_keinen_absturz():
    alt = _stand(profil("p-1", "Anja Probst"))
    gewaehlt = profil("p-9", "Neele Neu")
    gewaehlt["mitgliedschaften"] = [{**gewaehlt["mitgliedschaften"][0], "aktuell": False,
                                     "kuenftig": True, "von": "ab November"}]
    (e,) = PC.journal_ereignisse(alt, _stand(profil("p-1", "Anja Probst"), gewaehlt))

    assert e["text"] == "Gewählt in Melle"
