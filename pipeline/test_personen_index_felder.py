"""Der Personen-Index traegt, was die Mandatstraeger-Liste zeigen muss.

Zwei Befunde des Testers hingen daran, dass `personen-index.json` weniger weiss
als das Einzelprofil:

1. **Titel:** Das Dossier zeigte "Dr. h. c. Ilse Kranich", die Liste
   "Ilse Kranich" — dieselbe Person hiess an zwei Orten verschieden.
2. **Amtsstand:** Ein OParl-Portal liefert die Historie Jahrzehnte zurück; die
   meisten Einträge haben keine einzige laufende Mitgliedschaft.
   In der Liste standen sie ununterscheidbar neben den amtierenden.

Beide Felder sind ADDITIV und optional (Muster `fraktion_je_kommune`): ein alter
Index in GCS traegt sie nicht, das Frontend verhaelt sich dann wie bisher.
"""
import s3personen
import summary_prompt
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _person(conn, source_id, name, **over):
    row = {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
           "source_id": source_id, "name": name}
    row.update(over)
    store.upsert_person(conn, row)


def _eintrag(res, name):
    return next(e for e in res["index"] if e["name"] == name)


# --- Titel ----------------------------------------------------------------

def test_index_traegt_den_titel_der_person():
    conn = _conn()
    _person(conn, "1", "Dr. h. c. Ilse Kranich", titel="Dr. h. c.")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Ilse Kranich")
    assert e["titel"] == "Dr. h. c."


def test_titel_ohne_strukturierte_quelle_kommt_aus_dem_namen():
    """SG Fuerstenau fuehrt den Grad nur im Namensfeld ("Dipl.Ing. (FH)")."""
    conn = _conn()
    _person(conn, "2", "Dipl.Ing. (FH) Claudia Fuchs")
    conn.commit()
    res = s3personen.build_from_db(conn)
    prof = res["profiles"][0]
    assert prof["name"] == "Claudia Fuchs"
    assert prof["titel"] == "Dipl.Ing. (FH)"
    assert _eintrag(res, "Claudia Fuchs")["titel"] == "Dipl.Ing. (FH)"


def test_ohne_titel_steht_none_im_index():
    conn = _conn()
    _person(conn, "3", "Anna Weber")
    conn.commit()
    assert _eintrag(s3personen.build_from_db(conn), "Anna Weber")["titel"] is None


# --- Amtsstand ------------------------------------------------------------

def _gremium(conn, source_id, name):
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt",
                                "quelle": "oparl", "source_id": source_id, "name": name})


def test_laufende_mitgliedschaft_macht_amtierend():
    conn = _conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "1", "Anna Weber")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Anna Weber")
    assert e["aktuell"] is True
    assert e["gremien"] == 1


def test_nur_beendete_mitgliedschaften_heisst_ehemalig():
    conn = _conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "2", "Bernd Alt")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:2", "oparla:g1",
                                "Ratsmitglied", bis="2016-10-31")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Bernd Alt")
    assert e["aktuell"] is False
    assert e["gremien"] == 0


def test_ein_angekuendigtes_ende_heisst_amtierend():
    """Nach einer Kommunalwahl tragen manche RIS bei AMTIERENDEN Mandatsträgern
    das Ende der Wahlperiode ein, teils an jeder laufenden Zeile. `bis IS NULL`
    machte sie alle zu Ehemaligen; die Regel ist `store.laufend_am`, wie in
    `gremien.json`."""
    conn = _conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "4", "Clara Neu")
    heute = __import__("datetime").date.today()
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:4", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01",
                                bis=heute.replace(year=heute.year + 1).isoformat())
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Clara Neu")
    assert e["aktuell"] is True
    assert e["gremien"] == 1


def test_ohne_jede_mitgliedschaft_gilt_die_person_als_amtierend():
    """Kein Beleg fuer ein Ende ist kein Beleg fuers Ausscheiden.

    Ein Portal kann Personen ohne eine einzige Mitgliedschaft liefern
    (Datenlage des Portals, kein Ausscheiden). Wer sie als "ehemalig" fuehrt,
    versteckt amtierende Mandatstraeger wegen einer Luecke in der Quelle."""
    conn = _conn()
    _person(conn, "3", "Ohne Gremium")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Ohne Gremium")
    assert e["aktuell"] is True
    assert e["gremien"] == 0


def test_gremien_zaehlt_jedes_gremium_einmal():
    """Die Tabelle haelt je ROLLE eine Zeile — zwei Rollen sind ein Gremium."""
    conn = _conn()
    _gremium(conn, "g1", "Rat")
    _gremium(conn, "g2", "Bauausschuss")
    _person(conn, "4", "Vielrolle Meyer")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:4", "oparla:g1",
                                "Ratsmitglied")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:4", "oparla:g1",
                                "Ratsvorsitzender")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:4", "oparla:g2",
                                "Mitglied", bis="2020-01-01")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Vielrolle Meyer")
    assert e["gremien"] == 1


def test_buergermeisterin_mit_verbandsposten_ist_ein_profil(monkeypatch):
    """Eine Bürgermeisterin steht zusätzlich als Verbandsvertreterin in zwei
    Nachbarportalen und darf trotzdem nur ein Profil sein. Die
    CDU-Namensvetterin in Melle liegt im anderen Gebiet und bleibt getrennt."""
    # Die drei Testportale stehen in keiner Registry; der Merge braucht nur
    # ihre Gebietszuordnung.
    for s in ("allrisc", "moorwiesen", "allrisnete"):
        monkeypatch.setitem(summary_prompt.GEBIETE, s, summary_prompt.GEBIETE["uetersen"])
    conn = _conn()
    for slug, stadt, frak, gremium in (
            ("allrisc", "Amt Eichenwalde", "CDU-Fraktion", "Gemeindevertretung Distelkamp"),

            ("moorwiesen", "Amt Moorwiesen", "CDU",
             "Verbandsversammlung des Zweckverbandes Breitband Moorwiesen"),
            ("allrisnete", "VG Tulpenau-Nelkenfeld", None,
             "Verbandsversammlung des Wegeunterhaltungsverbandes Musterkreis"),
            ("melle", "Melle", "CDU", "Rat der Stadt Melle")):
        store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "x",
                                   "source_id": "1", "name": "Gerda Hollmann", "fraktion": frak})
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "x",
                                    "source_id": "g1", "name": gremium, "art": "Sonstige"})
        store.upsert_mitgliedschaft(conn, slug, f"{slug}:1", f"{slug}:g1", "Mitglied")
    conn.commit()
    eintraege = [e for e in s3personen.build_from_db(conn)["index"] if e["name"] == "Gerda Hollmann"]
    assert sorted(len(e["kommunen"]) for e in eintraege) == [1, 3]


# --- Mandatsträger-Seite: normalisierte Fraktion und Kontakt (2026-10-07) ---

def test_index_traegt_die_normalisierte_fraktion():
    """Der Fraktionsfilter braucht EINEN Schlüssel je Partei; die Rohwerte
    bleiben daneben stehen (additiv)."""
    conn = _conn()
    _gremium(conn, "g1", "Rat")
    _person(conn, "1", "Anna Weber", fraktion="CDU-Fraktion")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Ratsmitglied")
    conn.commit()
    e = _eintrag(s3personen.build_from_db(conn), "Anna Weber")
    assert e["fraktionen"] == ["CDU-Fraktion"]
    assert e["fraktionen_norm"] == ["CDU"]
    assert e["fraktion_je_kommune"] == {"Musterstadt": "CDU-Fraktion"}
    assert e["fraktion_norm_je_kommune"] == {"Musterstadt": "CDU"}


def test_index_traegt_kontakt_aus_dem_profil():
    conn = _conn()
    _person(conn, "1", "Anna Weber", email="anna@example.org", mobil="0170 1")
    _person(conn, "2", "Bernd Alt")
    conn.commit()
    res = s3personen.build_from_db(conn)
    a, b = _eintrag(res, "Anna Weber"), _eintrag(res, "Bernd Alt")
    assert (a["hat_email"], a["hat_telefon"]) == (True, True)
    assert (a["email"], a["telefon"]) == ("anna@example.org", "0170 1")
    assert (b["hat_email"], b["hat_telefon"], b["email"], b["telefon"]) == (False, False, None, None)
    assert b["fraktionen_norm"] == [] and b["fraktion_norm_je_kommune"] == {}


def test_telefon_schlaegt_mobil():
    conn = _conn()
    _person(conn, "1", "Anna Weber", telefon="0541 1", mobil="0170 1")
    conn.commit()
    assert _eintrag(s3personen.build_from_db(conn), "Anna Weber")["telefon"] == "0541 1"
