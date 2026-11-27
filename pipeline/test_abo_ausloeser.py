"""Auslöser eines Personen-Abos nachträglich umstellen.

Angelegt wird ein Personen-Abo im Dossier („Person beobachten"), verwaltet auf
der Mandatsträger-Übersicht. Bis hierhin war ein einmal gesetzter Auslöser
endgültig: wer nur noch Stammdaten wollte, musste das Abo löschen und neu
anlegen — und verlor dabei Anlagedatum und die Liste des bereits Gemeldeten
(also käme jedes alte Dokument erneut als „neu").
"""
import time

import pytest

import abo_auth
import abo_service
from test_abo_service import (KANDIDATEN, REGEL, SammelProtokoll)  # noqa: F401

SECRET = "test-abo-secret"

PERSON = {"person_id": "p-123", "name": "Anne Probst", "nachname": "Probst",
          "kommunen": ["Melle"], "ausloeser": {"dokumente": True, "stammdaten": True}}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    a = abo_service.create_app(datei=tmp_path / "abos.json",
                               korpus=lambda: list(KANDIDATEN),
                               protokoll=SammelProtokoll())
    a.config["TESTING"] = True
    return a


@pytest.fixture
def client(app):
    return app.test_client()


def _kopf(email):
    return {"Authorization": f"Bearer {abo_auth.signiere(email, time.time() + 900, SECRET)}"}


def _person_abo(client, email="a.muster@redaktion.example", **extra):
    r = client.post("/abo-person",
                    json=dict(PERSON, email=email, rhythmus="taeglich", **extra),
                    headers=_kopf(email))
    assert r.status_code == 201, r.get_json()
    return r.get_json()["abo"]


def test_ausloeser_umstellen(client):
    """Der Kern: ein Auslöser aus, der andere bleibt an."""
    abo = _person_abo(client)

    r = client.post(f"/abo/{abo['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": False, "stammdaten": True}},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 200, r.get_json()
    assert r.get_json()["abo"]["ausloeser"] == {"dokumente": False, "stammdaten": True}


def test_beide_ausloeser_aus_wird_abgewiesen(client):
    """Ein Abo ohne Auslöser wäre stumm — es sähe aktiv aus und meldete nie
    etwas. Wer nichts mehr hören will, beendet die Beobachtung."""
    abo = _person_abo(client)

    r = client.post(f"/abo/{abo['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": False, "stammdaten": False}},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 400
    assert "Auslöser" in r.get_json()["fehler"]
    # Und der Bestand bleibt unangetastet, nicht halb umgestellt.
    abos = client.get("/abos", headers=_kopf("a.muster@redaktion.example")).get_json()["abos"]
    assert abos[0]["ausloeser"] == {"dokumente": True, "stammdaten": True}


def test_themen_abo_hat_keine_ausloeser(client):
    """Beide Abo-Sorten liegen in derselben Liste. Ein Themen-Abo hört auf
    seine Regel, nicht auf Auslöser — bekäme es das Feld trotzdem, stünde im
    Speicher eine Einstellung, die nie jemand liest."""
    r = client.post("/abo", json={"regel": dict(REGEL, titel="Freibad"),
                                  "email": "a.muster@redaktion.example", "rhythmus": "taeglich"},
                    headers=_kopf("a.muster@redaktion.example"))
    assert r.status_code == 201, r.get_json()
    thema = r.get_json()["abo"]

    r = client.post(f"/abo/{thema['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": True, "stammdaten": False}},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 400
    assert "ausloeser" not in client.get(
        "/abos", headers=_kopf("a.muster@redaktion.example")).get_json()["abos"][0]


def test_umstellen_behaelt_das_bereits_gemeldete(client):
    """Der eigentliche Grund für diesen Endpunkt. Löschen und neu anlegen
    verlöre die Liste des Gemeldeten — jedes alte Dokument käme danach als
    neu, und der Nutzer bekäme eine Mail über Monate alte Fundstellen."""
    abo = _person_abo(client)
    r = client.post(f"/abo/{abo['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": True, "stammdaten": False}},
                    headers=_kopf("a.muster@redaktion.example"))
    neu = r.get_json()["abo"]

    assert neu["erstellt"] == abo["erstellt"]
    assert neu["gemeldet"] == abo["gemeldet"]
    assert neu["person_id"] == abo["person_id"]


def test_fremdes_abo_laesst_sich_nicht_umstellen(client):
    abo = _person_abo(client, email="a.muster@redaktion.example")

    r = client.post(f"/abo/{abo['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": False, "stammdaten": True}},
                    headers=_kopf("wer.anders@redaktion.example"))

    assert r.status_code == 403


def test_ohne_anmeldung_geht_gar_nichts(client):
    abo = _person_abo(client)

    r = client.post(f"/abo/{abo['id']}/ausloeser",
                    json={"ausloeser": {"dokumente": False, "stammdaten": True}})

    assert r.status_code == 401
