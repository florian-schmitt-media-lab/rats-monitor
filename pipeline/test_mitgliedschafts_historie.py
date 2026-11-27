"""Die Mitgliedschafts-Historie: was ein Lauf gesehen hat, bleibt gesehen.

**Warum es dieses Journal gibt.** Mitgliedschafts-Zeiträume liefern nur wenige
RIS-Familien: OParl und ALLRIS net, ALLRIS classic halb (`von` ja, `bis` nie).
SessionNet, regisafe und rubin liefern gar nichts. Für diese Kommunen kann keine
Ansicht sagen, wer wann in einem Gremium saß.

Die vorhandene Snapshot-Mechanik (`store.close_stale_mitgliedschaften`) hilft
dort nicht: der wöchentliche Cloud-Run-Job baut die SQLite-Datenbank in JEDEM
Lauf neu, in einem ephemeren Container. Ohne Vorlauf gibt es nichts zu
schließen, `first_seen` ist immer `run_ts` — ein ausgeschiedenes Mitglied
verschwindet spurlos.

**Warum jetzt.** Die niedersächsische Kommunalwahl war am 13.09.2026, die
Wahlperiode endet am 31.10.2026, die neuen Gremien treten im November zusammen.
Sobald die Ratsinformationssysteme umstellen, ist der Rat 2021–2026 in diesen
Kommunen weg. Das Journal ist die Spur, die bleibt.

Es hält deshalb BEOBACHTUNGEN fest, keine Behauptungen: `belegt` sagt „an diesen
Tagen stand die Zeile im Ratsinformationssystem", nicht „die Mitgliedschaft
begann an diesem Tag". Was die Quelle selbst datiert, steht daneben in
`von`/`bis` und hat Vorrang.
"""
import json

import mitgliedschafts_historie as mh
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _zeile(conn, nr, name, rolle="Ratsmitglied", gremium="g1", slug="melle",
           von=None, bis=None, run_ts="2026-09-16", fraktion=None):
    store.upsert_gremium(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                                "source_id": gremium, "name": "Rat der Stadt Melle",
                                "art": "Rat"})
    store.upsert_person(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                               "source_id": nr, "name": name,
                               "nachname": name.split()[-1], "fraktion": fraktion})
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:{nr}", f"{slug}:{gremium}", rolle,
                                von=von, bis=bis, first_seen=run_ts, last_seen=run_ts)
    conn.commit()


def _rollen(stand, slug="melle", gremium="melle:g1", person="melle:1", rolle="Ratsmitglied"):
    return stand["slugs"][slug]["mitgliedschaften"][gremium][person]["rollen"][rolle]


def test_der_erste_lauf_oeffnet_ein_intervall():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    assert _rollen(stand)["belegt"] == [{"ab": "2026-09-16", "bis": "2026-09-16"}]
    assert stand["slugs"]["melle"]["seit"] == "2026-09-16"
    assert stand["laeufe"] == ["2026-09-16"]


def test_wiedergesehen_verlaengert_dasselbe_intervall():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    # Der zweite Lauf sieht dieselbe Zeile wieder — und schreibt dabei ihr
    # `last_seen` fort, genau wie jeder Stammdaten-Scrape es tut.
    _zeile(conn, "1", "Anna Alt", run_ts="2026-09-23")
    stand = mh.merge(stand, mh.lauf_snapshot(conn, ["melle"], "2026-09-23"), "2026-09-23")
    assert _rollen(stand)["belegt"] == [{"ab": "2026-09-16", "bis": "2026-09-23"}]


def test_nicht_mehr_gesehen_schliesst_bei_der_letzten_sichtung():
    # Das Ende ist die letzte POSITIVE Sichtung, nicht der Lauf, der die Zeile
    # vermisst: wann genau jemand ausschied, weiss das Journal nicht, und der
    # spätere Tag wäre eine Behauptung.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    _zeile(conn, "1", "Anna Alt", run_ts="2026-09-23")
    stand = mh.merge(stand, mh.lauf_snapshot(conn, ["melle"], "2026-09-23"), "2026-09-23")
    leer_conn = _conn()
    store.upsert_gremium(leer_conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                     "source_id": "g1", "name": "Rat der Stadt Melle"})
    leer_conn.commit()
    stand = mh.merge(stand, mh.lauf_snapshot(leer_conn, ["melle"], "2026-11-02"), "2026-11-02")
    assert _rollen(stand)["belegt"] == [{"ab": "2026-09-16", "bis": "2026-09-23"}]
    assert _rollen(stand)["fehlt_seit"] == "2026-11-02"


def _leerer_lauf(slug="melle", gremium="g1"):
    conn = _conn()
    store.upsert_gremium(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                                "source_id": gremium, "name": "Rat der Stadt Melle"})
    conn.commit()
    return conn


def test_rueckkehr_oeffnet_ein_zweites_intervall():
    # Eine Unterbrechung ist ein Fakt, kein Rauschen: das alte Intervall bleibt
    # stehen, das neue kommt daneben. Die Luecke dazwischen ist die Aussage.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    stand = mh.merge(stand, mh.lauf_snapshot(_leerer_lauf(), ["melle"], "2026-09-23"), "2026-09-23")
    _zeile(conn, "1", "Anna Alt", run_ts="2026-09-30")
    stand = mh.merge(stand, mh.lauf_snapshot(conn, ["melle"], "2026-09-30"), "2026-09-30")
    assert _rollen(stand)["belegt"] == [
        {"ab": "2026-09-16", "bis": "2026-09-16"},
        {"ab": "2026-09-30", "bis": "2026-09-30"},
    ]
    assert "fehlt_seit" not in _rollen(stand)


def test_ein_datiertes_ende_aus_der_quelle_bekommt_kein_beobachtungs_intervall():
    # SessionNets Tabelle „Mitgliedschaft beendet" nennt den Tag. Der ist
    # genauer, als wir ihn je beobachten koennten.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2016-11-01", bis="2021-10-31")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    rolle = _rollen(stand)
    assert (rolle["von"], rolle["bis"]) == ("2016-11-01", "2021-10-31")
    assert "belegt" not in rolle


def test_close_stale_datierung_zaehlt_nicht_als_quelle():
    # `close_stale_mitgliedschaften` setzt bis = last_seen = run_ts bei leerem
    # `von`. Das ist geraten, nicht gemeldet — das Journal darf es nicht als
    # Quellangabe uebernehmen.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    store.close_stale_mitgliedschaften(conn, "melle", "2026-09-23")
    conn.commit()
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-23"), "2026-09-23")
    rolle = _rollen(stand)
    assert rolle.get("bis") is None
    assert rolle["belegt"] == [{"ab": "2026-09-23", "bis": "2026-09-23"}]


def test_ein_slug_ausserhalb_des_laufs_bleibt_unangetastet():
    # Geschlossen wird nur, was ein Lauf, der den Slug wirklich gescrapt hat,
    # nicht mehr findet. Sonst machte ein Ein-Kommunen-Lauf alle anderen
    # Kommunen zu Ehemaligen.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    vorher = json.dumps(stand["slugs"]["melle"], sort_keys=True)
    stand = mh.merge(stand, mh.lauf_snapshot(_conn(), ["bohmte"], "2026-09-23"), "2026-09-23")
    assert json.dumps(stand["slugs"]["melle"], sort_keys=True) == vorher


def test_derselbe_lauf_zweimal_gemergt_aendert_nichts():
    # Pflicht, weil s3util.cas_update den Mutator bei einem Konflikt erneut
    # laufen laesst.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    snap = mh.lauf_snapshot(conn, ["melle"], "2026-09-16")
    einmal = mh.merge(mh.leer(), snap, "2026-09-16")
    zweimal = mh.merge(einmal, snap, "2026-09-16")
    assert json.dumps(zweimal, sort_keys=True) == json.dumps(einmal, sort_keys=True)


def test_ein_gremium_ohne_mitglieder_behaelt_seinen_namen():
    conn = _leerer_lauf()
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    assert stand["slugs"]["melle"]["gremien"]["melle:g1"]["name"] == "Rat der Stadt Melle"


def test_eine_leerlieferung_meldet_sich_statt_eine_massenabwahl_zu_schreiben():
    conn = _conn()
    for i in range(12):
        _zeile(conn, str(i), f"Person {i}")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    leer_snap = mh.lauf_snapshot(_leerer_lauf(), ["melle"], "2026-09-23")
    assert mh.pruefe_leerlauf(stand, leer_snap) == ["melle"]


def test_kleine_gremien_loesen_kein_leer_signal_aus():
    # Bei drei Zeilen ist „eine weniger" der Normalfall, kein Ausfall.
    conn = _conn()
    for i in range(3):
        _zeile(conn, str(i), f"Person {i}")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    leer_snap = mh.lauf_snapshot(_leerer_lauf(), ["melle"], "2026-09-23")
    assert mh.pruefe_leerlauf(stand, leer_snap) == []


def test_eine_zeile_aus_einem_frueheren_lauf_gilt_nicht_als_gesehen():
    # Der Cloud-Job baut die Datenbank je Lauf neu, ein LOKALER Lauf nicht:
    # `ROOT/ratsmonitor.db` haelt Zeilen aus Juli neben denen von heute
    # (gemessen 2026-09-16: 3.536 undatierte Mitgliedschaften mit einem
    # `last_seen` aus Juli/August). Ohne den Filter meldete ein lokaler Lauf
    # mit GCS-Write sie alle als laufend — und das Journal nimmt nichts zurueck.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", run_ts="2026-07-10")
    _zeile(conn, "2", "Berta Heute", run_ts="2026-09-16")
    snap = mh.lauf_snapshot(conn, ["melle"], "2026-09-16")
    assert [z["name"] for z in snap["slugs"]["melle"]["zeilen"]] == ["Berta Heute"]


def test_ein_spaeteres_last_seen_zaehlt_mit():
    # Der Lauf setzt sein `run_ts` VOR den Scrapes; laeuft er ueber Mitternacht,
    # traegt die Zeile den Folgetag. Sie ist trotzdem gerade gesehen worden.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", run_ts="2026-09-17")
    snap = mh.lauf_snapshot(conn, ["melle"], "2026-09-16")
    assert len(snap["slugs"]["melle"]["zeilen"]) == 1


def test_eine_datierte_quelle_meldet_die_mitgliedschaft_wieder_als_laufend():
    # Zwilling der `bis`-Ausnahme in `store.upsert_mitgliedschaft`: wer im
    # November fuer dieselbe Rolle wiedergewaehlt wird, darf nicht dauerhaft mit
    # `bis = 2026-10-31` im Journal stehen.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2021-11-01", bis="2026-10-31")
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    assert _rollen(stand)["bis"] == "2026-10-31"
    conn2 = _conn()
    _zeile(conn2, "1", "Anna Alt", von="2026-11-01", run_ts="2026-11-09")
    stand = mh.merge(stand, mh.lauf_snapshot(conn2, ["melle"], "2026-11-09"), "2026-11-09")
    assert _rollen(stand).get("bis") is None
    assert _rollen(stand)["von"] == "2021-11-01"


def test_close_stale_datierung_zaehlt_auch_mit_eintrittsdatum_nicht_als_quelle():
    # `close_stale_mitgliedschaften` filtert NICHT auf leeres `von` (store.py:
    # `WHERE bis IS NULL AND last_seen < ?`). Eine Zeile mit Eintritts-, aber
    # ohne Austrittsdatum (das Muster mancher Portale, etwa lkos)
    # bekommt dort also ebenfalls ein geratenes `bis`. Uebernaehme das Journal
    # es als Quellangabe, stuende ein erfundenes Austrittsdatum dauerhaft in
    # einem oeffentlichen Artefakt, und die Liste gaebe sich als vollstaendig
    # aus. Zurueckzunehmen ist das nicht: die Zeile kommt nie wieder.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2016-11-01")
    store.close_stale_mitgliedschaften(conn, "melle", "2026-09-23")
    conn.commit()
    stand = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-23"), "2026-09-23")
    rolle = _rollen(stand)
    assert rolle["von"] == "2016-11-01"
    assert rolle.get("bis") is None
    assert rolle["belegt"] == [{"ab": "2026-09-23", "bis": "2026-09-23"}]


def test_ein_enddatum_in_der_zukunft_laeuft_noch():
    # Manche Quellen datieren laufende Mitgliedschaften auf den 31.10.2026,
    # das Ende der Wahlperiode. Die Leute sind amtierend.
    conn = _conn()
    _zeile(conn, "1", "Anna Amtierend", von="2021-11-01", bis="2026-10-31")
    snap = mh.lauf_snapshot(conn, ["melle"], "2026-09-16")
    z = snap["slugs"]["melle"]["zeilen"][0]
    # Das Quelldatum bleibt stehen, es ist echt — nur beendet ist es noch nicht.
    assert (z["von"], z["bis"], z["laufend"]) == ("2021-11-01", "2026-10-31", True)


def test_ein_angekuendigtes_periodenende_loest_kein_leer_signal_aus():
    # Der teuerste Fall: der Waechter haelt den GANZEN Wochenlauf an, wenn ein
    # Slug um mehr als die Haelfte schrumpft. Bekommen die meisten amtierenden
    # Zeilen eines Slugs ueber Nacht ein angekuendigtes Enddatum, waere aus
    # seiner Sicht dem Grossteil der Kommune das Mandat entzogen, und keine
    # Kommune wuerde geschrieben.
    conn = _conn()
    for i in range(12):
        _zeile(conn, str(i), f"Person {i}", von="2021-11-01")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")

    spaeter = _conn()
    for i in range(12):
        _zeile(spaeter, str(i), f"Person {i}", von="2021-11-01", bis="2026-10-31",
               run_ts="2026-09-17")
    snap = mh.lauf_snapshot(spaeter, ["melle"], "2026-09-17")
    assert mh.pruefe_leerlauf(alt, snap) == []


def test_eine_beendete_aber_gesehene_zeile_gilt_nicht_als_vermisst():
    # `fehlt_seit` heisst „ab hier stand die Zeile nicht mehr im RIS". Eine
    # Zeile, deren angekuendigtes Ende inzwischen eingetreten ist, steht aber
    # weiter da — sie ist beendet, nicht verschwunden. Seit „laufend" das
    # Periodenende beruecksichtigt, erhalten solche Zeilen ein
    # Beobachtungs-Intervall und geraten beim Stichtagswechsel in die
    # Vermissten-Schleife. Das Journal nimmt nichts zurueck, ein falsches
    # `fehlt_seit` bliebe also fuer immer stehen.
    conn = _conn()
    _zeile(conn, "1", "Anna Amtierend", von="2021-11-01", bis="2026-10-31")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")
    assert _rollen(alt)["belegt"] == [{"ab": "2026-09-16", "bis": "2026-09-16"}]

    # Derselbe Bestand, nach dem 31.10.: die Quelle meldet die Zeile weiterhin.
    spaeter = _conn()
    _zeile(spaeter, "1", "Anna Amtierend", von="2021-11-01", bis="2026-10-31",
           run_ts="2026-11-02")
    neu = mh.merge(alt, mh.lauf_snapshot(spaeter, ["melle"], "2026-11-02"), "2026-11-02")
    assert "fehlt_seit" not in _rollen(neu)


def test_eine_wirklich_verschwundene_zeile_bekommt_weiterhin_fehlt_seit():
    # Gegenprobe zur Sichtungs-Regel: `gesehen_jetzt` darf nur enthalten, was
    # dieser Lauf wirklich in der Datenbank gefunden hat. Sonst verstummte das
    # Journal genau dort, wo es sprechen soll — bei einem echten Austritt aus
    # einer Quelle, die selbst nichts datiert.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")

    leer_conn = _conn()
    store.upsert_gremium(leer_conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                     "source_id": "g1", "name": "Rat der Stadt Melle"})
    leer_conn.commit()
    neu = mh.merge(alt, mh.lauf_snapshot(leer_conn, ["melle"], "2026-09-23"), "2026-09-23")
    assert _rollen(neu)["fehlt_seit"] == "2026-09-23"


def test_der_waechter_schlaegt_nicht_an_wenn_die_wahlperiode_regulaer_endet():
    # Die Falle, die sich der Waechter selbst stellt: eine Zeile, die der Lauf
    # SIEHT, bekommt kein `fehlt_seit` — sie bliebe also fuer immer in `bekannt`,
    # waehrend sie nach ihrem Enddatum nie wieder in `jetzt` zaehlt. Ab dem
    # 01.11.2026 traefe das auf alle vorab datierten Zeilen zu, und der
    # Waechter hielte JEDEN Wochenlauf an, obwohl nichts kaputt ist.
    conn = _conn()
    for i in range(12):
        _zeile(conn, str(i), f"Person {i}", von="2021-11-01", bis="2026-10-31")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")

    # Nach dem Periodenende: die Quelle meldet dieselben Zeilen unveraendert.
    danach = _conn()
    for i in range(12):
        _zeile(danach, str(i), f"Person {i}", von="2021-11-01", bis="2026-10-31",
               run_ts="2026-11-02")
    snap = mh.lauf_snapshot(danach, ["melle"], "2026-11-02")
    assert mh.pruefe_leerlauf(alt, snap) == []


def test_eine_quelle_die_ihr_ende_nachtraegt_loest_kein_leer_signal_aus():
    # Ein Parser las an einer Spanne „von - bis" nur den Beginn, das Journal
    # kennt daher 12 laufende Zeilen. Nach dem Fix

    # meldet die Quelle dieselben Zeilen MIT ihrem Ende. Das ist keine
    # Leerlieferung (die Zeilen sind da, datiert), der Wächter hielte sonst den
    # ganzen Wochenlauf an, und zwar genau den, der den Fehler behebt.
    conn = _conn()
    for i in range(12):
        _zeile(conn, str(i), f"Person {i}", von="2011-11-01")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")

    danach = _conn()
    for i in range(12):
        _zeile(danach, str(i), f"Person {i}", von="2011-11-01", bis="2016-10-31",
               run_ts="2026-09-30")
    snap = mh.lauf_snapshot(danach, ["melle"], "2026-09-30")
    assert mh.pruefe_leerlauf(alt, snap) == []


def test_verschwundene_zeilen_neben_nachgetragenen_enden_melden_sich_weiter():
    # Die Ausnahme gilt nur für die Zeilen, die die Quelle datiert beendet —
    # fehlen die übrigen, ist das weiterhin eine Leerlieferung.
    conn = _conn()
    for i in range(24):
        _zeile(conn, str(i), f"Person {i}", von="2011-11-01")
    alt = mh.merge(mh.leer(), mh.lauf_snapshot(conn, ["melle"], "2026-09-16"), "2026-09-16")

    danach = _conn()
    for i in range(12):
        _zeile(danach, str(i), f"Person {i}", von="2011-11-01", bis="2016-10-31",
               run_ts="2026-09-30")
    snap = mh.lauf_snapshot(danach, ["melle"], "2026-09-30")
    assert mh.pruefe_leerlauf(alt, snap) == ["melle"]
