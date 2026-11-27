"""Aufgeloeste Gremien sind als solche erkennbar — leere aber NICHT automatisch.

Nebenwirkung des `bis IS NULL`-Filters: viele Gremien stehen mit 0 Mitgliedern
im Index, fast alle aus OParl-Portalen. An der Quelle nachgesehen zerfaellt das
in zwei grundverschiedene Faelle:

- **aufgeloest**: das Gremium hatte Mitglieder, alle Mitgliedschaften sind
  beendet (Ausschuesse und Fraktionen frueherer Wahlperioden, in OParl mit
  `endDate`). Diese gehoeren nicht in Auswahllisten.
- **mitgliederlos**: das Gremium hat an der Quelle ueberhaupt keine
  Mitgliedschaften, etwa Fachbereiche/Referate/Fraktions-
  Geschaeftsstellen (`organizationType: Verwaltungsbereich`) und die AKTUELLEN
  Buergerforen. Die sind nicht aufgeloest, ueber sie ist nur nichts bekannt.

Deshalb wird nur der erste Fall markiert: "leer" allein ist kein Beleg fuer
"aufgeloest", und ein aktives Buergerforum still zu verstecken waere schlimmer
als eine Huelse zu zeigen. Das Feld ist additiv und optional.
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


def _person(conn, source_id, name, nachname):
    store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt", "quelle": "oparl",
                               "source_id": source_id, "name": name, "nachname": nachname})


def _by_name(gremien, name):
    return next(g for g in gremien if g["name"] == name)


def test_gremium_mit_nur_beendeten_mitgliedschaften_ist_aufgeloest():
    conn = _conn()
    _gremium(conn, "g1", "Ausschuss für Finanzen, Infrastruktur und Beteiligungssteuerung")
    _person(conn, "1", "Anna Alt", "Alt")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:1", "oparla:g1",
                                "Mitglied", von="2016-11-01", bis="2021-10-31")
    conn.commit()
    g = _by_name(s3gremien.build_for_slug(conn, "oparla"),
                 "Ausschuss für Finanzen, Infrastruktur und Beteiligungssteuerung")
    assert g["mitglieder"] == []
    assert g["aufgeloest"] is True


def test_gremium_ohne_jede_mitgliedschaft_gilt_nicht_als_aufgeloest():
    # Ein aktuelles Bürgerforum:
    # laeuft (kein endDate in OParl), fuehrt dort aber keine Mitglieder.
    conn = _conn()
    _gremium(conn, "g2", "Bürgerforum Nordstadt")
    conn.commit()
    g = _by_name(s3gremien.build_for_slug(conn, "oparla"),
                 "Bürgerforum Nordstadt")
    assert g["mitglieder"] == []
    assert "aufgeloest" not in g


def test_besetztes_gremium_traegt_die_markierung_nie():
    conn = _conn()
    _gremium(conn, "g3", "Rat der Stadt Musterstadt")
    _person(conn, "2", "Bernd Neu", "Neu")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:2", "oparla:g3",
                                "Ratsmitglied", von="2021-11-01")
    # Zusaetzlich eine beendete Mitgliedschaft derselben Wahlperiode-Historie.
    _person(conn, "3", "Anna Alt", "Alt")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:3", "oparla:g3",
                                "Ratsmitglied", von="2016-11-01", bis="2021-10-31")
    conn.commit()
    g = _by_name(s3gremien.build_for_slug(conn, "oparla"), "Rat der Stadt Musterstadt")
    assert [m["name"] for m in g["mitglieder"]] == ["Bernd Neu"]
    assert "aufgeloest" not in g


# ---------------------------------------------------------------------------
# Kommunalwahl 2026: ein Enddatum in der ZUKUNFT beendet nichts.
#
# Nach der Wahl tragen manche OParl-Portale an den meisten laufenden
# Mitgliedschaften ein `endDate` auf den 31.10.2026, das Ende der
# Wahlperiode. Die Betroffenen sind amtierend. `bis IS NULL` als
# Definition von „laufend" leerte damit den Rat und liess den Leerlauf-Waechter
# den ganzen Wochenlauf anhalten.
# ---------------------------------------------------------------------------
def test_ein_enddatum_in_der_zukunft_laesst_die_mitgliedschaft_laufen():
    conn = _conn()
    _gremium(conn, "g1", "Rat der Gemeinde")
    _person(conn, "p1", "Anna Amtierend", "Amtierend")
    _person(conn, "p2", "Bernd Beendet", "Beendet")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:p1", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01", bis="2026-10-31",
                                first_seen="2026-09-17", last_seen="2026-09-17")
    store.upsert_mitgliedschaft(conn, "oparla", "oparla:p2", "oparla:g1",
                                "Ratsmitglied", von="2021-11-01", bis="2023-04-01",
                                first_seen="2026-09-17", last_seen="2026-09-17")
    conn.commit()
    rat = _by_name(s3gremien.build_for_slug(conn, "oparla", stichtag="2026-09-17"),
                   "Rat der Gemeinde")
    assert [m["name"] for m in rat["mitglieder"]] == ["Anna Amtierend"]
    # Und ein Gremium mit einem amtierenden Mitglied ist nicht aufgeloest.
    assert rat.get("aufgeloest") is not True
