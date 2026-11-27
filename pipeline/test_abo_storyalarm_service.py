"""Endpunkte des Storyalarm-Abos im Abo-Dienst (Flask-Testclient).

Ein Abo je Adresse, Besitzerin ist die angemeldete Adresse. Anlegen und
Ändern verlangen das Abo-Token; abbestellt wird über den Abmeldelink der Mail
(v2-Token mit Abo und Adresse), ohne Anmeldung.
"""
import time

import pytest

import abo_auth
import abo_mail
import abo_service
from test_abo_service import KANDIDATEN, SammelProtokoll

SECRET = "test-abo-secret"
TOKEN_SECRET = "abmelde-secret"
EMAIL = "l.test@redaktion.example"


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    monkeypatch.setattr(abo_mail, "TOKEN_SECRET", TOKEN_SECRET)
    buch = SammelProtokoll()
    app = abo_service.create_app(datei=tmp_path / "abos.json",
                                 korpus=lambda: list(KANDIDATEN), protokoll=buch,
                                 gremien_quelle=lambda: None)
    app.config["TESTING"] = True
    return {"client": app.test_client(), "buch": buch}


@pytest.fixture
def client(umgebung):
    return umgebung["client"]


def _kopf(email=EMAIL):
    return {"Authorization": f"Bearer {abo_auth.signiere(email, time.time() + 900, SECRET)}"}


def _lege_an(client, email=EMAIL, **nutzlast):
    daten = {"gebiete": ["osnabrueck"]}
    daten.update(nutzlast)
    return client.post("/abo-storyalarm", json=daten, headers=_kopf(email))


def _liste(client, email=EMAIL):
    return client.get("/abos", headers=_kopf(email)).get_json()["abos"]


def test_anlegen_braucht_eine_anmeldung(client):
    assert client.post("/abo-storyalarm", json={"gebiete": ["osnabrueck"]}).status_code == 401


def test_anlegen_mit_standardwerten_und_protokoll(umgebung):
    r = _lege_an(umgebung["client"], email=" L.Test@redaktion.example ",
                 email_feld="fremd@redaktion.example")
    assert r.status_code == 201, r.get_json()
    abo = r.get_json()["abo"]
    assert abo["typ"] == "storyalarm" and abo["email"] == "l.test@redaktion.example"
    assert abo["gebiete"] == ["osnabrueck"] and abo["takt"] == {"art": "sofort"}
    assert len(abo["kategorien"]) == 5 and abo["nur_stark"] is False
    (e,) = umgebung["buch"].nach_art("storyalarm_abo_angelegt")
    assert e["abo_id"] == abo["id"] and e["gebiete"] == ["osnabrueck"]
    assert e["takt"] == {"art": "sofort"} and e["email"] == "l.test@redaktion.example"


def test_ein_abo_je_adresse_409_mit_dem_bestehenden(client):
    erstes = _lege_an(client).get_json()["abo"]
    r = _lege_an(client, gebiete=["emsland"])
    assert r.status_code == 409
    assert r.get_json()["abo"]["id"] == erstes["id"]
    assert r.get_json()["abo"]["gebiete"] == ["osnabrueck"]
    assert len(_liste(client)) == 1
    # Eine andere Adresse hat ihr eigenes Abo.
    assert _lege_an(client, email="k.probe@redaktion.example").status_code == 201


def test_ein_pausiertes_abo_wird_mit_den_neuen_einstellungen_wieder_aktiv(client):
    """Abbestellt über den Mail-Link heißt pausiert. Wer danach wieder
    abonniert, bekommt dasselbe Abo zurück, samt der Liste des Gelieferten:
    sonst käme jeder alte Fund noch einmal."""
    erstes = _lege_an(client).get_json()["abo"]
    t = abo_mail.abbestell_token_v2([erstes["id"]], EMAIL, secret=TOKEN_SECRET)
    assert client.post("/abbestellen", data={"t": t}).status_code == 200
    r = _lege_an(client, gebiete=["osnabrueck", "emsland"], nur_stark=True)
    assert r.status_code == 200
    abo = r.get_json()["abo"]
    assert abo["id"] == erstes["id"] and abo["aktiv"] is True
    assert abo["gebiete"] == ["osnabrueck", "emsland"] and abo["nur_stark"] is True


@pytest.mark.parametrize("nutzlast", [
    {"gebiete": []}, {"gebiete": ["atlantis"]}, {"kategorien": []},
    {"takt": {"art": "woche", "wochentag": 1, "stunde": 22}},
])
def test_ungueltige_eingaben_sind_400_mit_lesbarer_meldung(client, nutzlast):
    r = _lege_an(client, **nutzlast)
    assert r.status_code == 400
    assert r.get_json()["fehler"] and "—" not in r.get_json()["fehler"]


def test_teilaenderung_laesst_den_rest_stehen(umgebung):
    client = umgebung["client"]
    abo = _lege_an(client, kategorien=["geld", "aufsicht"]).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/storyalarm", headers=_kopf(),
                    json={"takt": {"art": "woche", "wochentag": 1, "stunde": 8}})
    assert r.status_code == 200, r.get_json()
    neu = r.get_json()["abo"]
    assert neu["takt"] == {"art": "woche", "wochentag": 1, "stunde": 8}
    assert neu["kategorien"] == ["geld", "aufsicht"] and neu["gebiete"] == ["osnabrueck"]
    (e,) = umgebung["buch"].nach_art("storyalarm_abo_geaendert")
    assert e["abo_id"] == abo["id"] and e["felder"] == ["takt"]


def test_abo_beenden_und_rueckgaengig_ueber_aktiv(client):
    abo = _lege_an(client).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/storyalarm", headers=_kopf(), json={"aktiv": False})
    assert r.status_code == 200 and r.get_json()["abo"]["aktiv"] is False
    r = client.post(f"/abo/{abo['id']}/storyalarm", headers=_kopf(), json={"aktiv": True})
    assert r.get_json()["abo"]["aktiv"] is True
    r = client.post(f"/abo/{abo['id']}/storyalarm", headers=_kopf(), json={"aktiv": "nein"})
    assert r.status_code == 400


def test_aendern_fremdes_abo_und_ohne_anmeldung_ist_verboten(client):
    abo = _lege_an(client).get_json()["abo"]
    pfad = f"/abo/{abo['id']}/storyalarm"
    assert client.post(pfad, json={"nur_stark": True}).status_code == 401
    assert client.post(pfad, json={"nur_stark": True},
                       headers=_kopf("k.probe@redaktion.example")).status_code == 403


def test_aendern_mit_ungueltigem_wert_ist_400(client):
    abo = _lege_an(client).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/storyalarm", headers=_kopf(), json={"kategorien": []})
    assert r.status_code == 400 and "Kategorie" in r.get_json()["fehler"]


def test_storyalarm_weg_nur_fuer_storyalarm_abos(client):
    gremium = client.post("/abo-gremium", headers=_kopf(), json={
        "typ": "gremium", "gremium": {"slug": "melle", "name": "Rat", "id": "melle:gr-1"}})
    assert gremium.status_code == 201
    gid = gremium.get_json()["abo"]["id"]
    r = client.post(f"/abo/{gid}/storyalarm", headers=_kopf(), json={"nur_stark": True})
    assert r.status_code == 400


def test_themen_wege_lehnen_ein_storyalarm_abo_ab(client):
    abo = _lege_an(client).get_json()["abo"]
    for pfad in ("aendern", "rueckblick", "testmail"):
        r = client.post(f"/abo/{abo['id']}/{pfad}", headers=_kopf(), json={})
        assert r.status_code == 400, pfad


def test_liste_traegt_das_abo_ohne_die_liste_des_gelieferten(client):
    _lege_an(client)
    (abo,) = _liste(client)
    assert abo["typ"] == "storyalarm"
    assert abo["zustellung"] == {"letzte_zustellung": None, "geliefert_n": 0}


def test_token_loser_altweg_verraet_kein_storyalarm_abo(client):
    """`GET /abos?email=` ohne Token ist keine Zugriffskontrolle (Alt-Abos):
    Gebiete, Kategorien und Takt einer fremden Adresse gehen dort nie raus."""
    _lege_an(client)
    r = client.get("/abos", query_string={"email": EMAIL})
    assert r.status_code == 200
    assert r.get_json()["abos"] == []
    # Mit Token bleibt das Abo sichtbar.
    assert [a["typ"] for a in _liste(client)] == ["storyalarm"]


def test_abmeldelink_der_mail_pausiert_das_abo(client):
    abo = _lege_an(client).get_json()["abo"]
    t = abo_mail.abbestell_token_v2([abo["id"]], EMAIL, secret=TOKEN_SECRET)
    frage = client.get(f"/abbestellen?t={t}").get_data(as_text=True)
    assert "Storyalarm" in frage and "—" not in frage
    assert _liste(client)[0]["aktiv"] is True
    r = client.post("/abbestellen", data={"t": t})
    assert r.status_code == 200
    seite = r.get_data(as_text=True)
    assert "Storyalarm" in seite and "—" not in seite
    assert _liste(client)[0]["aktiv"] is False


def test_abmeldelink_mit_fremder_adresse_aendert_nichts(client):
    abo = _lege_an(client).get_json()["abo"]
    t = abo_mail.abbestell_token_v2([abo["id"]], "k.probe@redaktion.example", secret=TOKEN_SECRET)
    assert client.post("/abbestellen", data={"t": t}).status_code == 404
    assert _liste(client)[0]["aktiv"] is True


def test_loeschen_ohne_anmeldung_ist_verboten(client):
    """Die Abo-Id steht lesbar im Abmeldelink der Mail."""
    abo = _lege_an(client).get_json()["abo"]
    assert client.delete(f"/abo/{abo['id']}").status_code == 401
    assert client.delete(f"/abo/{abo['id']}", headers=_kopf()).status_code == 200
