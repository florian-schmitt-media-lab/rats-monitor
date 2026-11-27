"""SessionNet-Mitgliederzeilen OHNE Personenlink — und die Tabelle „Mitgliedschaft
beendet".

Ein guter Teil der Mitgliederzeilen trägt **keinen `pe0051`-Link**.
`parse_gremium_mitglieder` verlangte
diesen Link, um an die `kpenr` (= `source_id`) zu kommen — ohne ihn fiel die
Zeile komplett heraus, die Person fehlte also nicht nur mit ihrem Amt, sondern
stand in gar keiner Mandatsträgerliste. Darunter ein Bürgermeister: Bramsche
„BGM Heiner Pahlmann".

Beim Aufnehmen dieser Zeilen wird ein zweiter, älterer Fehler zum Problem: die
Seite kp0040 trägt ZWEI Tabellen, und der Parser las beide als amtierend. Viele
verlinkte Zeilen sind in Wahrheit beendete Mitgliedschaften (Melle, Fürstenau,
Bramsche, GMH …), und von den linklosen Zeilen ist mehr als die Hälfte beendet.
Ohne Trennung hätte der Fix ausgeschiedene Mitglieder als amtierend in die
Liste geschrieben.

Fixtures sind echtes RIS-HTML:
  session_kp0040_bramsche.html            — ris.stadt-bramsche.de/bi/?__kgrnr=996785
  session_kp0040_badessen.html            — badessenris.itebo.de/bi/?__kgrnr=1
  session_kp0040_melle.html               — session.melle.info/bi/?__kgrnr=1
"""
import os

import adapter_session as A
import aemter
import store
import scrape_stammdaten as SS
from scrape_stammdaten import clean_person_name

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BRAMSCHE = "https://ris.stadt-bramsche.de/bi/"
BADESSEN = "https://badessenris.itebo.de/bi/"
MELLE = "https://session.melle.info/bi/"


def _fix(name):
    return open(os.path.join(FIX, name), encoding="utf-8").read()


def _by_name(mitglieder):
    return {m["name"]: m for m in mitglieder}


def test_bramsches_buergermeister_steht_ohne_link_in_der_zeile():
    """Die einzige Quelle für Bramsches Bürgermeister ist eine Zeile ohne Link."""
    m = _by_name(A.parse_gremium_mitglieder(
        _fix("session_kp0040_bramsche.html"), BRAMSCHE, clean_name=clean_person_name))

    bgm = m["Heiner Pahlmann"]
    assert bgm["kpenr"] is None
    assert bgm["detail_url"] is None
    assert bgm["source_id"] == "Heiner_Pahlmann"
    assert aemter.amt(bgm["rolle"])["rang"] == aemter.RANG_SPITZE


def test_eine_beendete_mitgliedschaft_traegt_ihr_enddatum():
    """Melles Zofia Heitmann steht unter „Mitgliedschaft beendet: … bis 17.02.2023"
    und galt bis hierher als amtierendes Ratsmitglied — der Snapshot-Mechanismus
    (`close_stale_mitgliedschaften`) kann sie nicht schliessen, weil jeder Lauf sie
    wiedersieht."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))

    assert m["Zofia Heitmann"]["beendet"] is True
    assert m["Zofia Heitmann"]["bis"] == "2023-02-17"


def test_eine_laufende_mitgliedschaft_traegt_kein_ende():
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))

    assert m["Bürgermeisterin Jutta Dettmann"]["beendet"] is False
    assert m["Bürgermeisterin Jutta Dettmann"]["bis"] is None


def test_die_laufende_zeile_gewinnt_auch_wenn_sie_unten_steht():
    """Der Vorrang darf nicht an der Reihenfolge im HTML hängen. Heute rendert
    SessionNet „Mandatsträger" vor „Mitgliedschaft beendet"; ein Portal, das das
    umdreht, dürfte nicht plötzlich Amtierende als ausgeschieden führen."""
    zeile = ('<tr><td data-label="Name"><a href="pe0051.asp?__kpenr=7">Ute Meier</a></td>'
             '<td>CDU</td><td>x</td><td>Mitglied</td>{ende}</tr>')
    html = ("<table><tr><th>Name</th></tr>"
            + zeile.format(ende='<td class="mgedat">09.07.2024</td>')
            + zeile.format(ende="") + "</table>")

    treffer = A.parse_gremium_mitglieder(html, MELLE)
    assert len(treffer) == 1
    assert treffer[0]["beendet"] is False


# ---- Verdrahtung: was der Parser liefert, muss auch in der DB landen -------

def _patch_session(monkeypatch, db, members):
    orig = store.connect
    monkeypatch.setattr(store, "connect", lambda *a, **k: orig(db))
    monkeypatch.setattr(SS, "make_session", lambda: object())
    monkeypatch.setattr(SS, "session_list_gremien",
                        lambda s, b: [{"source_id": "5", "name": "Rat der Stadt",
                                       "detail_url": "http://x/g"}])
    monkeypatch.setattr(SS, "session_parse_mitglieder", lambda s, b, g, **kw: members)
    monkeypatch.setattr(SS.time, "sleep", lambda *_a, **_k: None)


def test_eine_person_ohne_link_landet_ohne_detailabruf_in_der_db(tmp_path, monkeypatch):
    """Ohne `kpenr` gibt es keine pe0051-Seite — ein Abruf liefe ins Leere bzw. auf
    eine fremde Person. Erfasst wird die Zeile trotzdem, mit sanitiertem Namen als
    `source_id` (dasselbe Schema wie bei regisafe)."""
    db = str(tmp_path / "t.db")
    gerufen = []
    _patch_session(monkeypatch, db, [
        {"kpenr": None, "source_id": "Heiner_Pahlmann", "name": "Heiner Pahlmann",
         "fraktion": None, "rolle": "Bürgermeister", "detail_url": None,
         "beendet": False, "bis": None}])
    monkeypatch.setattr(SS, "_session_enrich",
                        lambda *a, **k: (gerufen.append(a) or ({}, None)))

    SS.scrape_gremien_session(A.CITIES["bramsche"], run_ts="2026-08-24")

    conn = store.connect(db)
    r = conn.execute("SELECT source_id, name FROM personen WHERE slug='bramsche'").fetchone()
    assert (r["source_id"], r["name"]) == ("Heiner_Pahlmann", "Heiner Pahlmann")
    assert conn.execute("SELECT bis FROM mitgliedschaften").fetchone()["bis"] is None
    assert gerufen == []          # keine pe0051-Anfrage ohne kpenr
    conn.close()


def test_eine_beendete_mitgliedschaft_wird_mit_ihrem_datum_geschlossen(tmp_path, monkeypatch):
    """Der Cloud-Job baut die DB in jedem Lauf neu — `close_stale_mitgliedschaften`
    kann darin nichts schliessen, weil es keinen Vorlauf gibt. Wer als ehemalig
    erkennbar sein soll, muss sein `bis` aus der QUELLE mitbringen."""
    db = str(tmp_path / "t.db")
    _patch_session(monkeypatch, db, [
        {"kpenr": "1502", "source_id": "1502", "name": "Zofia Heitmann",
         "fraktion": "Bündnis 90/DIE GRÜNEN", "rolle": "Ratsmitglied",
         "detail_url": "http://x/p", "beendet": True, "bis": "2023-02-17"}])
    monkeypatch.setattr(SS, "_session_enrich", lambda *a, **k: ({}, None))

    SS.scrape_gremien_session(A.CITIES["melle"], run_ts="2026-08-24")

    conn = store.connect(db)
    assert conn.execute("SELECT bis FROM mitgliedschaften").fetchone()["bis"] == "2023-02-17"
    conn.close()


def test_ein_name_ohne_verwertbare_zeichen_bekommt_keine_ersatz_id():
    """`sanitize` wirft alles ausser `A-Za-z0-9._-` weg und liefert für einen Rest
    ohne solche Zeichen den Platzhalter „vorlage". Zwei solche Zeilen trügen
    dieselbe `source_id` und verschmölzen zu einer Person. Lieber keine Zeile."""
    zeile = ('<tr><td data-label="Name">{n}</td><td>CDU</td><td>x</td>'
             '<td>Mitglied</td></tr>')
    html = ("<table><tr><th>Name</th></tr>"
            + zeile.format(n="&#214;&#246;") + zeile.format(n="&#196;&#228;")
            + zeile.format(n="Ute Meier") + "</table>")

    treffer = A.parse_gremium_mitglieder(html, MELLE)
    assert [x["name"] for x in treffer] == ["Ute Meier"]
