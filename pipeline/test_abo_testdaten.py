"""Lokale Testdaten für „Meine Themen" (nur localhost).

Geprüft wird über die Routen, die die Seite wirklich ruft: was die Testdaten
anlegen, muss dort in allen drei Reitern ankommen.
"""
import json
import time

import pytest

import abo_auth
import abo_service
import abo_testdaten
from test_abo_service import KANDIDATEN, SammelProtokoll

SECRET = "test-abo-secret"
ICH = "redakteur@redaktion.example"


def _kopf(email):
    return {"Authorization": f"Bearer {abo_auth.signiere(email, time.time() + 900, SECRET)}"}


@pytest.fixture
def datei(tmp_path):
    return tmp_path / "abos.json"


@pytest.fixture
def client(datei, monkeypatch):
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    a = abo_service.create_app(datei=datei, korpus=lambda: list(KANDIDATEN),
                               protokoll=SammelProtokoll())
    a.config["TESTING"] = True
    return a.test_client()


def _schreibe(datei, abos):
    datei.write_text(json.dumps(abos, ensure_ascii=False), encoding="utf-8")


def _lese(datei):
    return json.loads(datei.read_text(encoding="utf-8"))


def test_alle_drei_reiter_sind_gefuellt(datei, client):
    _schreibe(datei, abo_testdaten.ergaenze([], [ICH], KANDIDATEN))

    abos = client.get("/abos", headers=_kopf(ICH)).get_json()["abos"]
    eigene = [a for a in abos if not a.get("beispiel")]
    beispiele = [a for a in abos if a.get("beispiel")]
    geteilt = client.get("/themen-geteilt", headers=_kopf(ICH)).get_json()["themen"]
    fremde = [t for t in geteilt if t["id"] not in {a["id"] for a in eigene}]

    assert len(eigene) >= 2
    assert len(beispiele) >= 1
    assert len(fremde) >= 1


def test_zweiter_lauf_ergaenzt_nur_und_ueberschreibt_nichts():
    fremd = {"id": "echt-1", "titel": "Mein echtes Thema", "email": ICH}
    erster = abo_testdaten.ergaenze([fremd], [ICH], KANDIDATEN)
    bearbeitet = [dict(a, titel="lokal umbenannt") if a["id"] != "echt-1" else a
                  for a in erster]

    zweiter = abo_testdaten.ergaenze(bearbeitet, [ICH], KANDIDATEN)

    assert zweiter == bearbeitet
    assert zweiter[0] == fremd


def test_treffer_sind_echte_dokumente_aus_dem_bestand():
    korpus = [dict(KANDIDATEN[0], id="glane:9", betreff="Windpark Glane, Bebauungsplan",
                   pdf_view_url="https://example.invalid/windpark.pdf")]

    abos = abo_testdaten.ergaenze([], [ICH], korpus)

    wind = next(a for a in abos if "Windpark" in a["titel"])
    assert [t["id"] for t in wind["rueckblick"]["treffer"]] == ["glane:9"]
    assert wind["rueckblick"]["treffer"][0]["pdf_view_url"] == "https://example.invalid/windpark.pdf"


# ---------------------------------------------------------------------------
# Gremien- und Sitzungs-Abos (je Testkonto eins, samt Zustand)
# ---------------------------------------------------------------------------
def _gremien_quelle():
    import abo_gremien_quelle
    from test_abo_gremien import sitzung, tag
    os_gremium = {"id": "oparla:gr_9101023",
                  "name": "Ausschuss für Stadtentwicklung und Umwelt",
                  "kommune": None, "mitglieder": []}
    kommend = sitzung("oparla:9136735", datum=tag(20), stadt="Musterstadt",
                      kommune="Musterstadt", uhrzeit="17:00",
                      gremium="Sitzung des Ausschusses für Stadtentwicklung und "
                              "Umwelt (bei Bedarf)")
    vergangen = sitzung("oparla:9135209", datum=tag(-40), stadt="Musterstadt",
                        kommune="Musterstadt", gremium="Ausschuss für Stadtentwicklung "
                                                     "und Umwelt")
    return abo_gremien_quelle.Quelle([kommend, vergangen], [],
                                     {"oparla": [os_gremium]})


def test_je_testkonto_ein_gremien_und_ein_sitzungs_abo_mit_zustand(datei, tmp_path,
                                                                     monkeypatch):
    import abo_gremien_stand
    quelle = _gremien_quelle()
    abos = abo_testdaten.ergaenze([], [ICH], KANDIDATEN, gremien_quelle=quelle)
    eigene = [a for a in abos if a.get("typ") in ("gremium", "sitzung")]

    assert sorted(a["typ"] for a in eigene) == ["gremium", "sitzung"]
    sitzungs_abo = next(a for a in eigene if a["typ"] == "sitzung")
    assert sitzungs_abo["sitzung"]["id"] == "oparla:9136735"
    assert all(a["gremium"]["id"] == "oparla:gr_9101023" for a in eigene)

    stand = abo_gremien_stand.LokalerStand(tmp_path / "gremien-stand")
    abo_testdaten.gremien_staende(stand, eigene, quelle)
    _schreibe(datei, abos)
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    app = abo_service.create_app(datei=datei, korpus=lambda: list(KANDIDATEN),
                                 protokoll=SammelProtokoll(), gremien_stand=stand,
                                 gremien_quelle=lambda: quelle)
    liste = app.test_client().get("/abos", headers=_kopf(ICH)).get_json()["abos"]
    gezeigt = [a for a in liste if a.get("typ") == "sitzung"][0]
    assert gezeigt["stand"]["naechste_sitzung"]["id"] == "oparla:9136735"
    assert gezeigt["stand"]["letzte_meldung"]

    # Additiv: ein zweiter Lauf ergänzt nichts doppelt.
    assert abo_testdaten.ergaenze(abos, [ICH], KANDIDATEN, gremien_quelle=quelle) == abos
