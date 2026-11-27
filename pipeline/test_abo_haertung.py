"""Dienst-Härtung mit dem Abo-Token (Paket C3, Endpunkt-Ebene).

Der Rundlauf des Tokens selbst steckt in `test_abo_auth.py`. Hier geht es um
die Frage, die den Umbau ausgelöst hat: **Wer bekommt welche Abos zu sehen, und
wer darf sie ändern?**
"""
import time

import pytest

import abo_auth
import abo_service
import abo_store
import abo_thema
from test_abo_service import (KANDIDATEN, REGEL, SammelProtokoll)  # noqa: F401

SECRET = "test-abo-secret"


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


def _kopf(email, gueltig_sek=900, secret=SECRET):
    t = abo_auth.signiere(email, time.time() + gueltig_sek, secret)
    return {"Authorization": f"Bearer {t}"}


def _lege_an(client, email, titel="Freibad"):
    r = client.post("/abo", json={"regel": dict(REGEL, titel=titel),
                                  "email": email, "rhythmus": "sofort"},
                    headers=_kopf(email))
    assert r.status_code == 201, r.get_json()
    return r.get_json()["abo"]


# ---------------------------------------------------------------------------
# Lesen
# ---------------------------------------------------------------------------
def test_mit_token_kommt_die_eigene_liste_unmaskiert(client):
    _lege_an(client, "a.muster@redaktion.example")

    r = client.get("/abos", headers=_kopf("a.muster@redaktion.example"))

    abos = r.get_json()["abos"]
    assert [a["titel"] for a in abos] == ["Freibad"]
    # Die Maskierung war der Ersatz für die fehlende Zugriffskontrolle. Wo es
    # die jetzt gibt, zeigt die Oberfläche wieder die echte eigene Adresse.
    assert abos[0]["email"] == "a.muster@redaktion.example"


def test_token_schlaegt_den_email_parameter(client):
    """Sonst wäre die Härtung wirkungslos: mit dem eigenen Token plus einem
    fremden `?email=` käme man an jede Liste."""
    _lege_an(client, "chef@redaktion.example", titel="Chefsache")
    _lege_an(client, "a.muster@redaktion.example")

    r = client.get("/abos?email=chef@redaktion.example", headers=_kopf("a.muster@redaktion.example"))

    assert [a["titel"] for a in r.get_json()["abos"]] == ["Freibad"]


def test_abgelaufenes_token_faellt_auf_den_alten_weg_zurueck(client):
    """Ein ungültiges Token ist kein Fehler, sondern schlicht kein Nachweis —
    dann gilt wieder der Alt-Weg samt Maskierung."""
    _lege_an(client, "a.muster@redaktion.example")

    r = client.get("/abos?email=a.muster@redaktion.example",
                   headers=_kopf("a.muster@redaktion.example", gueltig_sek=-10))

    abos = r.get_json()["abos"]
    assert [a["titel"] for a in abos] == ["Freibad"]
    assert abos[0]["email"] == "a***@redaktion.example"


def test_ohne_alles_kommt_nichts(client):
    _lege_an(client, "a.muster@redaktion.example")

    assert client.get("/abos").get_json()["abos"] == []


# ---------------------------------------------------------------------------
# Schreiben
# ---------------------------------------------------------------------------
def test_anlegen_auf_fremde_adresse_wird_abgewiesen(client):
    r = client.post("/abo", json={"regel": REGEL, "email": "chef@redaktion.example",
                                  "rhythmus": "sofort"},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403


def test_fremdes_abo_laesst_sich_mit_token_nicht_loeschen(client):
    fremd = _lege_an(client, "chef@redaktion.example", titel="Chefsache")

    r = client.delete(f"/abo/{fremd['id']}", headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403
    assert len(client.get("/abos", headers=_kopf("chef@redaktion.example")).get_json()["abos"]) == 1


def test_eigenes_abo_laesst_sich_loeschen(client):
    meins = _lege_an(client, "a.muster@redaktion.example")

    r = client.delete(f"/abo/{meins['id']}", headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 200
    assert client.get("/abos", headers=_kopf("a.muster@redaktion.example")).get_json()["abos"] == []


def test_ohne_secret_am_dienst_zaehlt_kein_token(client, monkeypatch):
    """Fehlkonfiguration darf nicht zu falschem Vertrauen führen: ohne Secret
    ist jedes Token wertlos, also greift der Alt-Weg mit Maskierung."""
    _lege_an(client, "a.muster@redaktion.example")
    monkeypatch.delenv("ABO_AUTH_SECRET", raising=False)

    r = client.get("/abos?email=a.muster@redaktion.example",
                   headers=_kopf("a.muster@redaktion.example"))

    assert r.get_json()["abos"][0]["email"] == "a***@redaktion.example"


def test_alt_abo_ohne_token_bleibt_erreichbar(client, monkeypatch):
    """Alt-Abos aus der Zeit vor dem Login-Zwang laufen unverändert weiter —
    die Zuordnung geschieht über die Adresse, es gibt keine Migration."""
    monkeypatch.delenv("ABO_AUTH_SECRET", raising=False)
    r = client.post("/abo", json={"regel": REGEL, "email": "alt@redaktion.example",
                                  "rhythmus": "sofort"})
    assert r.status_code == 201

    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    abos = client.get("/abos", headers=_kopf("alt@redaktion.example")).get_json()["abos"]

    assert len(abos) == 1 and abos[0]["email"] == "alt@redaktion.example"


# ---------------------------------------------------------------------------
# Personen-Abos (Paket C2) liegen im selben Speicher und derselben Liste
# ---------------------------------------------------------------------------
PERSON = {"person_id": "p-123", "name": "Anne Probst", "nachname": "Probst",
          "kommunen": ["Melle"], "ausloeser": {"dokumente": True, "stammdaten": True}}


def test_person_abo_anlegen_und_wiederfinden(client):
    r = client.post("/abo-person", json=dict(PERSON, email="a.muster@redaktion.example",
                                             rhythmus="sofort"),
                    headers=_kopf("a.muster@redaktion.example"))
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["abo"]["typ"] == "person"

    abos = client.get("/abos", headers=_kopf("a.muster@redaktion.example")).get_json()["abos"]

    assert [a["titel"] for a in abos] == ["Anne Probst"]


def test_person_abo_ohne_ausloeser_wird_abgewiesen(client):
    r = client.post("/abo-person",
                    json=dict(PERSON, email="a.muster@redaktion.example", rhythmus="sofort",
                              ausloeser={"dokumente": False, "stammdaten": False}),
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 400
    assert "Auslöser" in r.get_json()["fehler"]


def test_person_abo_auf_fremde_adresse_wird_abgewiesen(client):
    r = client.post("/abo-person", json=dict(PERSON, email="chef@redaktion.example",
                                             rhythmus="sofort"),
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403


def test_preflight_erlaubt_den_authorization_header(client):
    """Ohne `Authorization` in Access-Control-Allow-Headers scheitert schon der
    Preflight — und zwar für JEDEN token-authentifizierten Aufruf aus dem
    Browser. Sichtbar wäre das nur als „Dienst nicht erreichbar"."""
    r = client.options("/abos", headers={
        "Origin": abo_service.CORS_ORIGINS[0],
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })

    erlaubt = r.headers.get("Access-Control-Allow-Headers", "").lower()
    assert "authorization" in erlaubt


# ---------------------------------------------------------------------------
# Bearbeiten (POST /abo/<id>/aendern)
# ---------------------------------------------------------------------------
#
# Bearbeiten ist die einzige Mutation, die anfassen kann, WAS ein Abo meldet.
# Deshalb hängt hier alles daran, dass sie genau die vier gewollten Felder
# schreibt und den Betriebszustand (bereits Gemeldetes, Gebiet, Sichtbarkeit)
# in Ruhe lässt.

NEUE_REGEL = dict(REGEL, titel="Freibad ohne Hallenbad", not_=None,
                  any_of=[["freibad", "freizeitbad"]],
                  satz="Was wird aus dem Freibad, ohne Hallenbad?")
NEUE_REGEL.pop("not_")


def test_bearbeiten_braucht_eine_anmeldung(client):
    meins = _lege_an(client, "a.muster@redaktion.example")

    r = client.post(f"/abo/{meins['id']}/aendern", json={"regel": NEUE_REGEL})

    assert r.status_code == 401


def test_fremdes_abo_laesst_sich_nicht_bearbeiten(client):
    fremd = _lege_an(client, "chef@redaktion.example", titel="Chefsache")

    r = client.post(f"/abo/{fremd['id']}/aendern", json={"regel": NEUE_REGEL},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403


def test_bearbeiten_eines_unbekannten_abos_gibt_404(client):
    r = client.post("/abo/gibtesnicht/aendern", json={"regel": NEUE_REGEL},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 404


def test_bearbeiten_ohne_begriffsgruppe_wird_abgewiesen(client):
    # Eine Regel ohne any_of meldet entweder nichts oder alles. Dieselbe
    # Schranke wie beim Anlegen (pruefe_regel).
    meins = _lege_an(client, "a.muster@redaktion.example")

    r = client.post(f"/abo/{meins['id']}/aendern",
                    json={"regel": dict(NEUE_REGEL, any_of=[])},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 400
    danach = client.get("/abos", headers=_kopf("a.muster@redaktion.example")).get_json()
    assert danach["abos"][0]["regel"]["any_of"] == REGEL["any_of"]


def test_bearbeiten_schreibt_regel_satz_titel_und_rhythmus(client):
    meins = _lege_an(client, "a.muster@redaktion.example")

    r = client.post(f"/abo/{meins['id']}/aendern",
                    json={"regel": NEUE_REGEL, "titel": "Freibad Fürstenau",
                          "rhythmus": "woechentlich"},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 200
    abo = r.get_json()["abo"]
    assert abo["titel"] == "Freibad Fürstenau"
    assert abo["rhythmus"] == "woechentlich"
    assert abo["satz"] == "Was wird aus dem Freibad, ohne Hallenbad?"
    # Der Satz steht an zwei Stellen und muss dort dasselbe sagen: das Urteil
    # liest `regel.satz`, die Anzeige `satz`.
    assert abo["regel"]["satz"] == abo["satz"]
    assert abo["regel"]["any_of"] == [["freibad", "freizeitbad"]]
    assert r.get_json()["regel_geaendert"] is True


def test_bearbeiten_laesst_den_betriebszustand_unangetastet(client, tmp_path):
    """Der wichtigste Test des Features.

    `zustellung.geliefert` ist die Liste des bereits Gemeldeten. Ginge sie beim
    Bearbeiten verloren, käme der halbe Altbestand am nächsten Morgen erneut
    per Mail - genau der Grund, warum "löschen und neu anlegen" keine
    Bearbeitung ist.
    """
    meins = _lege_an(client, "a.muster@redaktion.example")
    speicher = abo_store.LokalerStore(tmp_path / "abos.json")

    def vorbereiten(abo):
        abo["zustellung"] = {"geliefert": {"melle:7": "2026-08-01T06:30:00+00:00"},
                             "letzte_zustellung": "2026-08-01T06:30:00+00:00"}
        abo["gebiet"] = ["gemeinde:Stadt Melle"]
        abo["geteilt"] = True
        return abo

    speicher.abo_aendern(meins["id"], vorbereiten)
    vorher = speicher.lade_abos()[0]

    client.post(f"/abo/{meins['id']}/aendern", json={"regel": NEUE_REGEL},
                headers=_kopf("a.muster@redaktion.example"))

    nachher = speicher.lade_abos()[0]
    assert nachher["zustellung"] == vorher["zustellung"]
    assert nachher["gebiet"] == vorher["gebiet"]
    assert nachher["geteilt"] is True
    assert nachher["erstellt"] == vorher["erstellt"]
    assert nachher["email"] == vorher["email"]
    assert nachher["id"] == vorher["id"]


def test_geaenderte_regel_wirft_den_alten_rueckblick_weg(client, tmp_path):
    # Der gespeicherte Rückblick gehört zur alten Regel und ist bei geteilten
    # Themen auch für Kollegen sichtbar. Auf null gesetzt rechnet ihn
    # spätestens der nächste Tageslauf neu, ohne dass jemand etwas tun muss.
    meins = _lege_an(client, "a.muster@redaktion.example")
    speicher = abo_store.LokalerStore(tmp_path / "abos.json")
    speicher.abo_aendern(meins["id"], lambda a: {
        **a, "rueckblick": {"status": "fertig", "tage": 90, "treffer": [],
                            "stand": "2026-08-01T00:00:00+00:00"}})

    client.post(f"/abo/{meins['id']}/aendern", json={"regel": NEUE_REGEL},
                headers=_kopf("a.muster@redaktion.example"))

    assert speicher.lade_abos()[0]["rueckblick"] is None


def test_nur_titel_geaendert_behaelt_den_rueckblick(client, tmp_path):
    # Ein neuer Name ändert nicht, was das Thema findet. Den Rückblick dafür
    # wegzuwerfen kostete 5 Cent und anderthalb Minuten für nichts.
    meins = _lege_an(client, "a.muster@redaktion.example")
    speicher = abo_store.LokalerStore(tmp_path / "abos.json")
    rueckblick = {"status": "fertig", "tage": 90, "treffer": [],
                  "stand": "2026-08-01T00:00:00+00:00"}
    speicher.abo_aendern(meins["id"], lambda a: {**a, "rueckblick": rueckblick})

    r = client.post(f"/abo/{meins['id']}/aendern",
                    json={"titel": "Anderer Name"},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.get_json()["regel_geaendert"] is False
    danach = speicher.lade_abos()[0]
    assert danach["titel"] == "Anderer Name"
    assert danach["rueckblick"] == rueckblick


def test_bearbeiten_steht_mit_altem_und_neuem_stand_im_protokoll(tmp_path,
                                                                 monkeypatch):
    monkeypatch.setenv("ABO_AUTH_SECRET", SECRET)
    buch = SammelProtokoll()
    app = abo_service.create_app(datei=tmp_path / "abos.json",
                                 korpus=lambda: list(KANDIDATEN), protokoll=buch)
    app.config["TESTING"] = True
    c = app.test_client()
    meins = _lege_an(c, "a.muster@redaktion.example")

    c.post(f"/abo/{meins['id']}/aendern", json={"regel": NEUE_REGEL},
           headers=_kopf("a.muster@redaktion.example"))

    eintrag = buch.nach_art("abo_geaendert")[0]
    assert eintrag["satz_alt"] == REGEL["satz"]
    assert eintrag["satz"] == NEUE_REGEL["satz"]
    assert eintrag["regel_geaendert"] is True


def test_person_abo_hat_keine_regel_zum_bearbeiten(client):
    r = client.post("/abo-person", json=dict(PERSON, email="a.muster@redaktion.example",
                                             rhythmus="woechentlich"),
                    headers=_kopf("a.muster@redaktion.example"))
    assert r.status_code == 201, r.get_json()

    r2 = client.post(f"/abo/{r.get_json()['abo']['id']}/aendern",
                     json={"regel": NEUE_REGEL},
                     headers=_kopf("a.muster@redaktion.example"))

    assert r2.status_code == 400


def test_fremder_rueckblick_laesst_sich_nicht_neu_rechnen(client):
    """Der Rückblick kostet Modellgeld und schreibt ans Abo. Bis hierher war er
    nur durch die Abo-Id geschützt; wer ein Token vorlegt, muss der Besitzer
    sein."""
    fremd = _lege_an(client, "chef@redaktion.example", titel="Chefsache")

    r = client.post(f"/abo/{fremd['id']}/rueckblick",
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403


def test_bearbeiten_baendigt_die_eingereichte_regel(client, tmp_path):
    """Die Regel kommt normalerweise aus `/entwurf` und ist dort schon gebändigt.
    Ein selbstgebauter Aufruf ist aber nicht daran gebunden - und die Regel
    wandert danach in JEDEN naechtlichen Urteils-Prompt. Also laeuft sie hier
    durch dieselbe Baendigung wie beim Erzeugen."""
    meins = _lege_an(client, "a.muster@redaktion.example")

    client.post(f"/abo/{meins['id']}/aendern", json={"regel": {
        "titel": "T" * 200,
        "any_of": [["Freibad", "freibadneubau", "am", "Freibad"]],
        "not": [],
        "slugs": [], "orte": [],
        "satz": "S" * 900,
        "heimlich": "sollte nicht ankommen",
    }}, headers=_kopf("a.muster@redaktion.example"))

    abo = abo_store.LokalerStore(tmp_path / "abos.json").lade_abos()[0]
    # Zu kurz raus, Dublette raus, laengerer vom kuerzeren Stamm abgedeckt raus.
    assert abo["regel"]["any_of"] == [["freibad"]]
    assert len(abo["regel"]["titel"]) <= 80
    # Der Satz wandert in jeden Urteils-Prompt und ist deshalb gedeckelt.
    assert len(abo["satz"]) == abo_thema.SATZ_MAX
    assert abo["regel"]["satz"] == abo["satz"]
    # Unbekannte Schluessel ueberleben die Baendigung nicht.
    assert "heimlich" not in abo["regel"]
