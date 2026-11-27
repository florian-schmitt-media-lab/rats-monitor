"""Endpunkte der Gremien- und Sitzungs-Abos im Abo-Dienst (Flask-Testclient).

Alle Schreibwege verlangen das Abo-Token (`abo_auth`): die Besitzerin ist die
angemeldete Adresse, nie ein Feld der Nutzlast. Zusatz-Empfänger kommen ohne
Bestätigung (Florians Entscheidung), deshalb hängen die Grenzen gegen
Missbrauch hier: Format, höchstens 10 je Abo, höchstens 30 neue je Tag und
Besitzerin, eine abgemeldete Adresse bleibt für dieses Abo gesperrt.
"""
import time

import pytest

import abo_auth
import abo_gremien_quelle
import abo_gremien_stand
import abo_mail
import abo_service
from test_abo_gremien import dok, sitzung, tag, vorlage
from test_abo_service import KANDIDATEN, SammelProtokoll

SECRET = "test-abo-secret"
TOKEN_SECRET = "abmelde-secret"
GREMIUM = {"slug": "melle", "stadt": "Melle", "id": "melle:gr-12",
           "name": "Bau- und Umweltausschuss", "kommune": None}
SITZUNG = {"id": "melle:4711", "sitzungsdatum": tag(10), "uhrzeit": "18:00",
           "ort": "Rathaus"}


def _quelle():
    return abo_gremien_quelle.Quelle(
        [sitzung(dokumente=[dok("einladung", "1")])], [vorlage()],
        {"melle": [dict(GREMIUM, mitglieder=[])]})


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    monkeypatch.setattr(abo_mail, "TOKEN_SECRET", TOKEN_SECRET)
    monkeypatch.delenv("ABO_EMPFAENGER_DOMAINS", raising=False)
    stand = abo_gremien_stand.LokalerStand(tmp_path / "gremien-stand")
    zustand = {"quelle": _quelle}
    app = abo_service.create_app(datei=tmp_path / "abos.json",
                                 korpus=lambda: list(KANDIDATEN),
                                 protokoll=SammelProtokoll(), gremien_stand=stand,
                                 gremien_quelle=lambda: zustand["quelle"]())
    app.config["TESTING"] = True
    return {"client": app.test_client(), "stand": stand, "zustand": zustand}


@pytest.fixture
def client(umgebung):
    return umgebung["client"]


def _kopf(email="t.beispiel@redaktion.example"):
    return {"Authorization": f"Bearer {abo_auth.signiere(email, time.time() + 900, SECRET)}"}


def _lege_an(client, email="t.beispiel@redaktion.example", **nutzlast):
    daten = {"typ": "gremium", "gremium": GREMIUM}
    daten.update(nutzlast)
    return client.post("/abo-gremium", json=daten, headers=_kopf(email))


# ---------------------------------------------------------------------------
# Anlegen
# ---------------------------------------------------------------------------
def test_anlegen_braucht_eine_anmeldung(client):
    r = client.post("/abo-gremium", json={"typ": "gremium", "gremium": GREMIUM})
    assert r.status_code == 401


def test_gremien_abo_mit_standardwerten_und_stillem_erststand(umgebung):
    r = _lege_an(umgebung["client"])

    assert r.status_code == 201, r.get_json()
    abo = r.get_json()["abo"]
    assert abo["typ"] == "gremium" and abo["email"] == "t.beispiel@redaktion.example"
    assert abo["takt"] == "taeglich" and abo["aktiv"] is True
    assert abo["ausloeser"] == {"sitzung": True, "vorlagen": True, "anlagen": False,
                                "tagesordnung": True, "protokoll": True}
    assert abo["empfaenger"] == [] and abo["sitzung"] is None
    stand = umgebung["stand"].lese(abo["id"])
    # Der Bestand beim Anlegen gilt als bekannt: die erste Mail bringt erst
    # das, was danach erscheint.
    assert stand["erststand"] and "melle:4711" in stand["sitzungen"]
    assert "melle:v1" in stand["vorlagen"]


def test_dasselbe_gremium_zweimal_ergibt_409_mit_dem_vorhandenen_abo(client):
    erst = _lege_an(client).get_json()["abo"]
    r = _lege_an(client, gremium=dict(GREMIUM, name="  bau- und umweltausschuss"))
    assert r.status_code == 409 and r.get_json()["abo"]["id"] == erst["id"]
    # Eine Kollegin darf dasselbe Gremium abonnieren.
    assert _lege_an(client, email="k.probe@redaktion.example").status_code == 201


def test_sitzungs_abo_meldet_sofort_und_nie_eine_neue_sitzung(client):
    r = _lege_an(client, typ="sitzung", sitzung=SITZUNG)
    assert r.status_code == 201, r.get_json()
    abo = r.get_json()["abo"]
    assert abo["takt"] == "sofort" and abo["ausloeser"]["sitzung"] is False
    assert abo["sitzung"]["id"] == "melle:4711"
    assert _lege_an(client, typ="sitzung", sitzung=SITZUNG).status_code == 409


def test_ohne_quelle_entsteht_ein_offener_erststand(umgebung):
    def kaputt():
        raise RuntimeError("GCS weg")
    umgebung["zustand"]["quelle"] = kaputt

    r = _lege_an(umgebung["client"])
    assert r.status_code == 201
    stand = umgebung["stand"].lese(r.get_json()["abo"]["id"])
    # Den holt der Lauf beim ersten Sehen still nach.
    assert stand is not None and stand["erststand"] is None


@pytest.mark.parametrize("nutzlast", [
    {"gremium": dict(GREMIUM, name="")},
    {"gremium": dict(GREMIUM, slug="")},
    {"typ": "verein"},
    {"typ": "sitzung"},
    {"typ": "sitzung", "sitzung": {"id": "melle:1", "sitzungsdatum": "irgendwann"}},
    {"takt": "minuetlich"},
    {"ausloeser": {k: False for k in ("sitzung", "vorlagen", "anlagen",
                                      "tagesordnung", "protokoll")}},
    {"empfaenger": ["kein-adresse"]},
    {"empfaenger": [f"k{i}@redaktion.example" for i in range(11)]},
    {"ausloeser": ["protokoll"]},
    {"gremium": dict(GREMIUM, name="x" * 400)},
])
def test_validierung_mit_lesbarer_meldung_ohne_gedankenstrich(client, nutzlast):
    r = _lege_an(client, **nutzlast)
    assert r.status_code == 400
    fehler = r.get_json()["fehler"]
    assert fehler and "—" not in fehler and "–" not in fehler


def test_eigene_adresse_als_zusatz_wird_still_entfernt(client):
    r = _lege_an(client, empfaenger=["T.Beispiel@redaktion.example", "Mia Beispiel <m.beispiel@redaktion.example>"])
    assert r.status_code == 201
    assert [e["email"] for e in r.get_json()["abo"]["empfaenger"]] == ["m.beispiel@redaktion.example"]


def test_tageskontingent_fuer_neue_zusatzadressen(client):
    for i in range(3):
        r = _lege_an(client, gremium=dict(GREMIUM, id=f"melle:gr-{i}", name=f"G {i}"),
                     empfaenger=[f"k{i}-{j}@redaktion.example" for j in range(10)])
        assert r.status_code == 201
    r = _lege_an(client, gremium=dict(GREMIUM, id="melle:gr-x", name="G x"),
                 empfaenger=["noch.eine@redaktion.example"])
    assert r.status_code == 429


def test_empfaenger_domains_begrenzen_wenn_gesetzt(client, monkeypatch):
    monkeypatch.setenv("ABO_EMPFAENGER_DOMAINS", "redaktion.example")
    assert _lege_an(client, empfaenger=["x@gmail.com"]).status_code == 400
    assert _lege_an(client, empfaenger=["x@redaktion.example"]).status_code == 201


# ---------------------------------------------------------------------------
# Ändern, Quittieren, Löschen
# ---------------------------------------------------------------------------
def test_aendern_behaelt_bestehende_empfaenger_samt_seit(client):
    abo = _lege_an(client, empfaenger=["a@redaktion.example"]).get_json()["abo"]

    r = client.post(f"/abo/{abo['id']}/gremium", headers=_kopf(),
                    json={"takt": "2wochen", "empfaenger": ["a@redaktion.example", "b@redaktion.example"]})

    assert r.status_code == 200, r.get_json()
    neu = r.get_json()["abo"]
    assert neu["takt"] == "2wochen"
    assert neu["empfaenger"][0] == abo["empfaenger"][0]
    assert [(e["email"], e["status"]) for e in neu["empfaenger"]] == [
        ("a@redaktion.example", "aktiv"), ("b@redaktion.example", "aktiv")]
    assert neu["empfaenger"][1]["seit"]


def test_aendern_fremdes_abo_ist_verboten(client):
    abo = _lege_an(client).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/gremium", headers=_kopf("k.probe@redaktion.example"),
                    json={"takt": "sofort"})
    assert r.status_code == 403
    r = client.post(f"/abo/{abo['id']}/gremium", json={"takt": "sofort"})
    assert r.status_code == 401


def _abmelden(client, abo_ids, email):
    t = abo_mail.abbestell_token_v2(abo_ids, email, secret=TOKEN_SECRET)
    return client.post("/abbestellen", data={"t": t})


def test_der_link_aus_der_mail_fragt_erst_nach_und_aendert_nichts(client):
    """Link-Scanner (Microsoft Safe Links) öffnen jeden Link vorab per GET.
    Meldete schon das GET ab, wären Zusatz-Adressen still ausgetragen."""
    abo = _lege_an(client, empfaenger=["k.probe@redaktion.example"]).get_json()["abo"]
    t = abo_mail.abbestell_token_v2([abo["id"]], "k.probe@redaktion.example", secret=TOKEN_SECRET)
    r = client.get(f"/abbestellen?t={t}")
    seite = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'method="post"' in seite and t in seite
    assert "—" not in seite and "–" not in seite
    liste = client.get("/abos", headers=_kopf()).get_json()["abos"]
    assert liste[0]["empfaenger"][0]["status"] == "aktiv"

    assert _abmelden(client, [abo["id"]], "k.probe@redaktion.example").status_code == 200
    liste = client.get("/abos", headers=_kopf()).get_json()["abos"]
    assert liste[0]["empfaenger"][0]["status"] == "abgemeldet"


def test_abgemeldete_adresse_bleibt_gesperrt_und_laesst_sich_quittieren(client):
    abo = _lege_an(client, empfaenger=["k.probe@redaktion.example"]).get_json()["abo"]
    r = _abmelden(client, [abo["id"]], "k.probe@redaktion.example")
    assert r.status_code == 200 and "—" not in r.get_data(as_text=True)

    r = client.post(f"/abo/{abo['id']}/gremium", headers=_kopf(),
                    json={"empfaenger": ["k.probe@redaktion.example"]})
    eintrag = r.get_json()["abo"]["empfaenger"][0]
    assert eintrag["status"] == "abgemeldet" and eintrag["quittiert"] is False
    assert r.get_json()["gesperrt"] == ["k.probe@redaktion.example"]

    r = client.post(f"/abo/{abo['id']}/quittieren", headers=_kopf(),
                    json={"email": "k.probe@redaktion.example"})
    assert r.status_code == 200
    assert r.get_json()["abo"]["empfaenger"][0]["quittiert"] is True


def test_abmeldelink_der_besitzerin_pausiert_ihre_abos(client):
    abo = _lege_an(client, empfaenger=["k@redaktion.example"]).get_json()["abo"]
    assert _abmelden(client, [abo["id"]], "t.beispiel@redaktion.example").status_code == 200
    liste = client.get("/abos", headers=_kopf()).get_json()["abos"]
    assert liste[0]["aktiv"] is False
    assert liste[0]["empfaenger"][0]["status"] == "aktiv"


def test_v1_abmeldelink_gilt_weiter(client):
    abo = _lege_an(client).get_json()["abo"]
    t = abo_mail.unsubscribe_token(abo["id"], secret=TOKEN_SECRET)
    assert client.post("/abbestellen", data={"t": t}).status_code == 200


def test_loeschen_raeumt_den_zustand_ab(umgebung):
    client = umgebung["client"]
    abo = _lege_an(client).get_json()["abo"]
    assert umgebung["stand"].lese(abo["id"]) is not None
    assert client.delete(f"/abo/{abo['id']}", headers=_kopf()).status_code == 200
    assert umgebung["stand"].lese(abo["id"]) is None


def test_loeschen_ohne_anmeldung_ist_verboten(umgebung):
    """Die Abo-Id steht im Abmeldelink jeder Zusatz-Adresse. Ohne Token darf
    sie deshalb nicht genügen, um das Abo der Besitzerin zu löschen."""
    client = umgebung["client"]
    abo = _lege_an(client).get_json()["abo"]
    assert client.delete(f"/abo/{abo['id']}").status_code == 401
    assert umgebung["stand"].lese(abo["id"]) is not None


def test_aendern_mit_falschen_typen_ist_400_statt_500(client):
    abo = _lege_an(client).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/gremium", json={"ausloeser": ["protokoll"]},
                    headers=_kopf())
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Liste mit schlankem Zustand
# ---------------------------------------------------------------------------
def test_liste_traegt_den_schlanken_zustand(client):
    abo = _lege_an(client, typ="sitzung", sitzung=SITZUNG).get_json()["abo"]
    liste = client.get("/abos", headers=_kopf()).get_json()["abos"]
    stand = next(a for a in liste if a["id"] == abo["id"])["stand"]

    assert set(stand) >= {"erststand", "letzte_zustellung", "letzte_meldung",
                          "mails_7_tage", "sitzungen_n", "naechste_sitzung",
                          "protokoll_da", "tagesordnung_da"}
    assert stand["naechste_sitzung"] == {"id": "melle:4711", "sitzungsdatum": tag(10)}
    assert stand["tagesordnung_da"] is True and stand["protokoll_da"] is False
    assert stand["mails_7_tage"] == 0 and stand["sitzungen_n"] == 1
    # Die Dokument-Kennungen bleiben im Dienst.
    assert "sitzungen" not in stand and "gemeldet" not in stand


def test_ohne_zustand_ist_stand_null(umgebung):
    abo = _lege_an(umgebung["client"]).get_json()["abo"]
    umgebung["stand"].loesche(abo["id"])
    liste = umgebung["client"].get("/abos", headers=_kopf()).get_json()["abos"]
    assert liste[0]["stand"] is None


def test_ohne_token_bleiben_zusatzadressen_verborgen(client):
    _lege_an(client, empfaenger=["k@redaktion.example"])
    liste = client.get("/abos?email=t.beispiel@redaktion.example").get_json()["abos"]
    assert "k@redaktion.example" not in str(liste)
