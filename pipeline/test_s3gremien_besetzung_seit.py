"""Seit wann die HEUTIGE Besetzung eines Gremiums besteht.

`gremien.json` führt den Amtsstand (`bis IS NULL`), also die Besetzung von
heute. Solange der Bestand zwölf Monate zurückreicht, ist das unstrittig: in
diesem Fenster hat keine Kommunalwahl stattgefunden. Mit dem Musterstädter
Archiv ab 2021-06-01 liegt die niedersächsische Kommunalwahl vom 12.09.2021
IM Bestand — und damit Sitzungen und Beratungen eines Rates, den es in dieser
Zusammensetzung nicht mehr gibt. Ohne eine Datumsangabe am Gremium kann keine
Ansicht das erkennen; sie stellt dann die heutige Besetzung neben eine Sitzung
von 2021 und behauptet damit etwas Falsches.

Gemessen an der Quelle (alle 51 Mitglieder des Rates der Stadt Musterstadt, ihre
Personenprofile am 2026-08-27 abgerufen): Musterstadts OParl setzt `von` NICHT
je Wahlperiode zurück — die Werte streuen von 1996-11 bis 2024-09, 17 der 51
tragen 2021-11. Der früheste Wert (1996) taugt deshalb nicht, der spaeteste
auch nicht. Der MEDIAN trifft mit 2021-11-01 genau die konstituierende Sitzung
nach der Wahl.

Der Median traegt zudem eine Aussage, die sich ohne Umschweife hinschreiben
laesst: liegt ein Datum davor, gehörte MINDESTENS DIE HAELFTE der heute
aufgeführten Mitglieder dem Gremium damals noch nicht an. Genau das sagt die
Oberfläche dann auch (`frontend/lib/gremien.besetzungHinweis`).
"""
import store
import s3gremien


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _gremium(conn, source_id, name):
    store.upsert_gremium(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                                "source_id": source_id, "name": name})


def _mitglied(conn, nr, name, von=None, bis=None, rolle="Ratsmitglied", gremium="g1"):
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": nr, "name": name,
                               "nachname": name.split()[-1]})
    store.upsert_mitgliedschaft(conn, "oparla", f"oparla:{nr}",
                                f"oparla:{gremium}", rolle, von=von, bis=bis)


def _rat(conn):
    return next(g for g in s3gremien.build_for_slug(conn, "oparla")
                if g["name"] == "Rat der Stadt Musterstadt")


def test_der_median_der_eintritte_steht_am_gremium():
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"


def test_eine_beendete_mitgliedschaft_zaehlt_nicht_mit():
    # Sonst zöge die Vorgaenger-Wahlperiode den Wert zurück und das Gremium
    # saehe aelter besetzt aus, als es ist.
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    _mitglied(conn, "4", "Dora Weg", von="1996-11-01", bis="2021-10-31")
    _mitglied(conn, "5", "Emil Fort", von="1996-11-01", bis="2021-10-31")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"


def test_mehrere_rollen_derselben_person_zaehlen_einmal():
    # Die Tabelle hält je (Person, Gremium, Rolle) eine Zeile. Ohne
    # Entdopplung würde ein Vorsitzender mit drei Rollen den Median an sein
    # eigenes Eintrittsdatum ziehen.
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01", rolle="Ratsvorsitzende")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01", rolle="Bürgermeisterin")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"


def test_die_frueheste_rolle_einer_person_zaehlt():
    # Wer 2021 einzog und 2024 den Vorsitz übernahm, gehört dem Gremium seit
    # 2021 an — nicht seit 2024.
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2021-11-01")
    _mitglied(conn, "1", "Anna Alt", von="2024-06-01", rolle="Ratsvorsitzende")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"


def test_bei_gerader_anzahl_gewinnt_der_spaetere_der_beiden_mittleren():
    # Die Aussage der Ansicht lautet "mindestens die Hälfte gehörte dem
    # Gremium damals noch nicht an". Bei vier Mitgliedern trifft das für ein
    # Datum vor dem DRITTEN Wert zu, nicht vor dem zweiten.
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von="2016-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2021-11-01")
    _mitglied(conn, "4", "Dora Weg", von="2021-11-01")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"


def test_ohne_genug_datierte_mitgliedschaften_bleibt_das_feld_weg():
    # Manche Portale liefern zu einer Mitgliedschaft oft gar kein Datum.
    # Aus zwei Werten einen Median zu ziehen, wäre eine Zahl ohne Aussage —
    # und additiv heisst: im Zweifel schweigen, nicht raten.
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von=None)
    _mitglied(conn, "3", "Carla Jung", von=None)
    conn.commit()
    assert "besetzung_seit" not in _rat(conn)


def test_ein_gremium_ohne_mitglieder_traegt_nichts():
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    conn.commit()
    assert "besetzung_seit" not in _rat(conn)


def test_ein_teil_datiert_reicht_nicht():
    """Der Satz redet von den AUFGEFUEHRTEN, der Median kennt nur die DATIERTEN.

    Bei drei datierten von dreissig Mitgliedern laegen hinter dem Median zwei
    Personen — „mindestens die Hälfte der hier aufgeführten Mitglieder" wäre
    dann eine falsche Behauptung. Ein gemischt datiertes Gremium schweigt.
    """
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    for i in range(4, 12):
        _mitglied(conn, str(i), f"Person Nr{i}", von=None)
    conn.commit()
    assert "besetzung_seit" not in _rat(conn)


def test_eine_beendete_mitgliedschaft_macht_das_gremium_nicht_stumm():
    """Gezaehlt wird nur, wer HEUTE aufgeführt ist.

    Ein ausgeschiedenes Mitglied steht nicht in der Liste — sein fehlendes
    Datum darf die Angabe deshalb auch nicht verhindern.
    """
    conn = _conn()
    _gremium(conn, "g1", "Rat der Stadt Musterstadt")
    _mitglied(conn, "1", "Anna Alt", von="2011-11-01")
    _mitglied(conn, "2", "Bernd Neu", von="2021-11-01")
    _mitglied(conn, "3", "Carla Jung", von="2024-06-01")
    _mitglied(conn, "4", "Dora Weg", von="1996-11-01", bis="2021-10-31")
    conn.commit()
    assert _rat(conn)["besetzung_seit"] == "2021-11"
