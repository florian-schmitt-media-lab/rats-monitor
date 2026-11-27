"""Der Prototyp-Service — geprüft wird alles außer LLM und Netz.

Die teuren Teile (Regelerzeugung, Urteil, Volltext-Download, Korpus) sind im
Service bewusst als austauschbare Modul-Funktionen angelegt, damit genau diese
Tests ohne einen einzigen Netzaufruf laufen. Getestet wird das, was am
Prototyp kaputtgehen kann und niemandem auffällt: Routing, Persistenz,
Fehlerpfade und die Frage, ob ein nicht passendes Urteil wirklich aus der
Vorschau verschwindet.
"""

import json
import pathlib

import pytest

import abo_service
import abo_store


KANDIDATEN = [
    {"id": "fuerstenau:1", "typ": "vorlage", "doktyp": "vorlage",
     "slug": "fuerstenau", "kommune": "Stadt Fürstenau", "stadt": "Fürstenau",
     "betreff": "Sanierung Freibad Fürstenau", "datum": "2026-05-01",
     "pdf_view_url": "https://example.invalid/a.pdf", "beratungen": [],
     "text_keys": ["fuerstenau/text/a.txt"]},
    {"id": "melle:2", "typ": "vorlage", "doktyp": "vorlage", "slug": "melle",
     "kommune": "Stadt Melle", "stadt": "Melle",
     "betreff": "Freibad Melle, Eintrittspreise", "datum": "2026-04-01",
     "pdf_view_url": "https://example.invalid/b.pdf", "beratungen": [],
     "text_keys": ["melle/text/b.txt"]},
]

REGEL = {"titel": "Freibad Fürstenau", "slugs": ["fuerstenau"],
         "orte": ["fürstenau"], "any_of": [["freibad"]], "not": [],
         "begruendung": "Freibad und Amtsbegriffe", "rueckfrage": "",
         "satz": "Was wird aus dem Freibad in Fürstenau?"}


@pytest.fixture
def app(tmp_path, monkeypatch, protokoll):
    """Service mit gefälschtem Korpus, Volltext, Regel- und Urteilsbau."""
    monkeypatch.setattr(abo_service, "_katalog",
                        lambda index: [{"slug": "fuerstenau",
                                        "orte": ["Stadt Fürstenau"]}])
    monkeypatch.setattr(abo_service, "_regel_bauen",
                        lambda satz, katalog, bisher, hinweis: dict(REGEL, satz=satz))
    monkeypatch.setattr(abo_service, "_volltexte",
                        lambda keys: {k: "Freibad Fürstenau wird saniert." for k in keys})
    monkeypatch.setattr(
        abo_service, "_urteil",
        lambda kand, themen, text: [{"passt": kand["slug"] == "fuerstenau",
                                     "konfidenz": 0.9,
                                     "begruendung": "behandelt das Freibad",
                                     "fundstelle": "Sanierung des Freibads"}])
    monkeypatch.setattr(abo_service, "_kandidaten",
                        lambda regel, alle: list(alle))
    a = abo_service.create_app(datei=tmp_path / "abos.json",
                               korpus=lambda: list(KANDIDATEN),
                               protokoll=protokoll)
    a.config["TESTING"] = True
    return a


class SammelProtokoll:
    """Nimmt statt GCS entgegen, was der Dienst protokollieren will."""

    def __init__(self):
        self.eintraege = []

    def sicher_schreibe(self, art, **felder):
        self.eintraege.append(dict(felder, art=art))

    def nach_art(self, art):
        return [e for e in self.eintraege if e["art"] == art]


@pytest.fixture
def protokoll():
    return SammelProtokoll()


@pytest.fixture
def client(app):
    return app.test_client()


# --- Grundgerüst ----------------------------------------------------------

def test_health(client):
    assert client.get("/health").get_json()["ok"] is True


def test_oberflaeche_hat_die_bedienelemente(client):
    """Die IDs sind der Vertrag mit dem Browser-Test. Fällt eine weg, ist die
    Seite für agent-browser stumm, ohne dass irgendetwas 'kaputt' wirkt."""
    html = client.get("/").get_data(as_text=True)
    for eid in ("satz", "senden", "hinweis", "verfeinern", "vorschau",
                "email", "rhythmus", "abonnieren", "abos", "fehler", "laden"):
        assert f'id="{eid}"' in html, eid


def test_keine_em_dashes_in_der_oberflaeche(client):
    assert "—" not in client.get("/").get_data(as_text=True)


# --- Entwurf --------------------------------------------------------------

def test_entwurf_ohne_satz_ist_ein_klarer_fehler(client):
    r = client.post("/entwurf", json={"satz": "   "})
    assert r.status_code == 400
    assert "fehler" in r.get_json()


def test_entwurf_liefert_regel_und_nur_passende_treffer(client):
    r = client.post("/entwurf", json={"satz": "Was wird aus dem Freibad?"})
    daten = r.get_json()
    assert r.status_code == 200
    assert daten["regel"]["any_of"] == [["freibad"]]
    # Beide Dokumente sind Kandidaten, das Melle-Urteil sagt aber "passt nicht".
    assert daten["kandidaten"] == 2
    assert [t["id"] for t in daten["vorschau"]] == ["fuerstenau:1"]
    treffer = daten["vorschau"][0]
    assert treffer["kommune"] == "Stadt Fürstenau"
    assert treffer["pdf_view_url"].endswith("a.pdf")
    assert treffer["begruendung"]
    assert treffer["fundstelle"]
    assert 0 <= treffer["konfidenz"] <= 1
    assert daten["dauer_ms"] >= 0


def test_vorschau_treffer_traegt_die_anzeige_felder(client, monkeypatch):
    """Mail, Trefferkarte und Startseite lesen Titel, Dokumentart und Zitat aus
    denselben Feldern; sie entstehen hier an der Quelle (abo_treffer)."""
    monkeypatch.setattr(
        abo_service, "_urteil",
        lambda kand, themen, text: [{"passt": True, "konfidenz": 0.9,
                                     "begruendung": "behandelt das Freibad",
                                     "fundstelle": "„„Sanierung des Freibads““"}])

    treffer = client.post("/entwurf", json={"satz": "Freibad?"}).get_json()["vorschau"][0]

    assert treffer["doktyp_label"] == "Vorlage"
    assert treffer["titel"] == "Sanierung Freibad Fürstenau"
    assert treffer["fundstelle"] == "Sanierung des Freibads"


def test_entwurf_protokolliert_eingabe_regel_und_ergebnis(client, protokoll):
    """Der Grund, warum es das Protokoll gibt: nachvollziehen, was jemand
    gesucht und was er dabei bekommen hat, OHNE die (teure, LLM-variable)
    Vorschau erneut zu fahren."""
    client.post("/entwurf", json={"satz": "Was wird aus dem Freibad?",
                                  "email": "r.redakteur@redaktion.example"})

    (eintrag,) = protokoll.nach_art("vorschau")
    assert eintrag["satz"] == "Was wird aus dem Freibad?"
    # Die Adresse wird erst im Eintrags-Bau zum Pseudonym
    # (`abo_protokoll.eintrag`); hier kommt an, was der Dienst durchreicht.
    assert eintrag["email"] == "r.redakteur@redaktion.example"
    assert eintrag["regel"]["any_of"] == [["freibad"]]
    assert [t["id"] for t in eintrag["treffer"]] == ["fuerstenau:1"]
    assert eintrag["treffer"][0]["begruendung"]
    assert eintrag["kandidaten"] == 2
    assert eintrag["dauer_ms"] >= 0


def test_gescheiterte_vorschau_wird_ebenfalls_protokolliert(client, protokoll,
                                                            monkeypatch):
    """„Leute geben etwas ein und bekommen nichts" ist die wichtigste
    Produkt-Beobachtung — und wäre ohne diesen Eintrag nirgends sichtbar."""
    def kracht(*a, **kw):
        raise RuntimeError("LLM-Timeout")

    monkeypatch.setattr(abo_service, "_regel_bauen", kracht)
    client.post("/entwurf", json={"satz": "Windräder"})

    (eintrag,) = protokoll.nach_art("vorschau_fehler")
    assert eintrag["satz"] == "Windräder"
    assert "LLM-Timeout" in eintrag["meldung"]


def test_abo_anlegen_und_loeschen_stehen_im_protokoll(client, protokoll):
    r = client.post("/abo", json={"regel": REGEL, "email": "r@redaktion.example",
                                  "rhythmus": "taeglich"})
    abo_id = r.get_json()["abo"]["id"]
    client.delete(f"/abo/{abo_id}")

    (angelegt,) = protokoll.nach_art("abo_angelegt")
    assert angelegt["email"] == "r@redaktion.example"
    assert angelegt["titel"] == REGEL["titel"]
    assert angelegt["rhythmus"] == "taeglich"
    # Verkettet wird das angelegte Abo mit der Vorschau, aus der es hervorging,
    # über das Pseudonym: beide Schritte laufen seit dem Login-Zwang angemeldet
    # und tragen dieselbe Adresse. Die frühere Besucher-Kennung aus dem Browser
    # ist damit ersatzlos entfallen (SPEC §6.3).
    assert protokoll.nach_art("abo_geloescht")[0]["abo_id"] == abo_id


def test_rueckblick_steht_mit_seinen_treffern_im_protokoll(client, protokoll,
                                                           monkeypatch):
    # Alles im 90-Tage-Fenster, damit der Zeitfilter den Test nicht datiert.
    monkeypatch.setattr(abo_service, "_im_fenster", lambda kand, tage: True)
    r = client.post("/abo", json={"regel": REGEL, "email": "r@redaktion.example",
                                  "rhythmus": "taeglich"})
    abo_id = r.get_json()["abo"]["id"]
    client.post(f"/abo/{abo_id}/rueckblick")

    (eintrag,) = protokoll.nach_art("rueckblick")
    assert eintrag["abo_id"] == abo_id
    assert [t["id"] for t in eintrag["treffer"]] == ["fuerstenau:1"]


def test_entwurf_reicht_den_bisherigen_entwurf_zum_nachschaerfen_durch(client, monkeypatch):
    gesehen = {}

    def merke(satz, katalog, bisher, hinweis):
        gesehen.update(satz=satz, bisher=bisher, hinweis=hinweis)
        return dict(REGEL, satz=satz)

    monkeypatch.setattr(abo_service, "_regel_bauen", merke)
    client.post("/entwurf", json={"satz": "Freibad", "entwurf": REGEL,
                                  "hinweis": "nur Fürstenau"})
    assert gesehen["bisher"] == REGEL
    assert gesehen["hinweis"] == "nur Fürstenau"


def test_entwurf_faengt_llm_fehler_als_json(client, monkeypatch):
    """Ein Stacktrace in der Oberfläche ist für einen Redakteur wertlos."""
    def kaputt(*a, **kw):
        raise RuntimeError("CLI-Timeout")

    monkeypatch.setattr(abo_service, "_regel_bauen", kaputt)
    r = client.post("/entwurf", json={"satz": "Freibad"})
    assert r.status_code == 502
    assert "CLI-Timeout" in r.get_json()["fehler"]


def test_entwurf_zeigt_die_knapp_verworfenen(client):
    """Ein verworfenes Dokument mit Begründung ist die einzige Chance des
    Redakteurs zu sehen, WARUM sein Filter etwas aussortiert hat."""
    daten = client.post("/entwurf", json={"satz": "Freibad"}).get_json()
    assert [t["id"] for t in daten["knapp_daneben"]] == ["melle:2"]
    assert daten["knapp_daneben"][0]["begruendung"]


# --- CORS (die Next.js-Seite ruft direkt aus dem Browser) -----------------

def test_preflight_fuer_erlaubte_origin(client, monkeypatch):
    monkeypatch.setattr(abo_service, "CORS_ORIGINS", ("http://localhost:3106",))
    r = client.options("/abo", headers={
        "Origin": "http://localhost:3106",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert r.status_code in (200, 204)
    assert r.headers["Access-Control-Allow-Origin"] == "http://localhost:3106"
    assert "POST" in r.headers["Access-Control-Allow-Methods"]
    assert "DELETE" in r.headers["Access-Control-Allow-Methods"]
    assert "Content-Type" in r.headers["Access-Control-Allow-Headers"]


def test_fremde_origin_bekommt_keine_freigabe(client, monkeypatch):
    """Der Dienst legt Abos an und löscht sie. Eine beliebige Seite darf das
    im Browser des Redakteurs nicht auslösen können, deshalb Allowlist statt
    Sternchen."""
    monkeypatch.setattr(abo_service, "CORS_ORIGINS", ("http://localhost:3106",))
    r = client.get("/abos", headers={"Origin": "https://boese.example"})
    assert "Access-Control-Allow-Origin" not in r.headers


def test_alle_produktions_domains_sind_freigegeben():
    """Die App läuft unter ratsmonitor.example.org. Fehlt sie in der
    Allowlist, blockt der Browser dort jeden Abo-Aufruf, und die Seitenspalte
    meldet „Dienst nicht erreichbar", obwohl er läuft."""
    assert "https://ratsmonitor.example.org" in abo_service.CORS_ORIGINS


# --- Wer sieht welche Abos (offen erreichbarer Dienst, kein Login) --------

def test_abos_ohne_adresse_sind_leer(client):
    """Der Endpunkt gab alle Abos samt Klartext-Adressen an jeden heraus, der
    die URL kannte. Ein Aufruf ohne Parameter ist genau der erste, den jemand
    macht, der die URL findet — der muss ins Leere laufen."""
    client.post("/abo", json={"regel": REGEL, "email": "eine@redaktion.example",
                              "rhythmus": "taeglich"})
    r = client.get("/abos")
    assert r.status_code == 200
    assert r.get_json()["abos"] == []
    assert "eine@redaktion.example" not in r.get_data(as_text=True)


def test_abos_zeigt_nur_die_eigenen(client):
    client.post("/abo", json={"regel": REGEL, "email": "eine@redaktion.example",
                              "rhythmus": "taeglich"})
    client.post("/abo", json={"regel": REGEL, "email": "andere@redaktion.example",
                              "rhythmus": "taeglich"})
    roh = client.get("/abos?email=eine@redaktion.example")
    liste = roh.get_json()["abos"]
    assert len(liste) == 1
    # Auch nicht als Rohtext: die fremde Adresse darf nirgends im Body stehen.
    assert "andere@redaktion.example" not in roh.get_data(as_text=True)


def test_adressvergleich_ist_unempfindlich_gegen_schreibweise(client):
    """Ein Redakteur tippt seine Adresse zweimal, nicht zwingend gleich."""
    client.post("/abo", json={"regel": REGEL, "email": "Red@redaktion.example",
                              "rhythmus": "taeglich"})
    assert len(client.get("/abos?email=  red@redaktion.example ").get_json()["abos"]) == 1


def test_antworten_geben_die_adresse_nur_maskiert_zurueck(client, monkeypatch):
    class FakeMail:
        @staticmethod
        def render(nachrichten, *, empfaenger, unsubscribe_link):
            return "B", "<p>h</p>", "t"

        @staticmethod
        def sende(*a):
            return True

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    angelegt = client.post("/abo", json={"regel": REGEL,
                                         "email": "schmitt@redaktion.example",
                                         "rhythmus": "taeglich"})
    assert angelegt.get_json()["abo"]["email"] == "s***@redaktion.example"
    assert "schmitt@redaktion.example" not in angelegt.get_data(as_text=True)

    aid = angelegt.get_json()["abo"]["id"]
    liste = client.get("/abos?email=schmitt@redaktion.example")
    assert liste.get_json()["abos"][0]["email"] == "s***@redaktion.example"

    mail = client.post(f"/abo/{aid}/testmail")
    assert mail.get_json()["empfaenger"] == "s***@redaktion.example"
    assert "schmitt@redaktion.example" not in mail.get_data(as_text=True)


@pytest.mark.parametrize("roh,erwartet", [
    ("schmitt@redaktion.example", "s***@redaktion.example"),
    ("a@b.de", "a***@b.de"),
    ("@redaktion.example", "***@redaktion.example"),
    ("kaputt", "***"),
    ("", ""),
    (None, ""),
])
def test_maskierung(roh, erwartet):
    assert abo_service.maskiere_email(roh) == erwartet


def test_filter_ist_eine_reine_funktion():
    abos = [{"email": "a@b.de", "id": "1"}, {"email": "c@d.de", "id": "2"},
            {"id": "3"}]
    assert [a["id"] for a in abo_service.abos_fuer(abos, "a@b.de")] == ["1"]
    # Ohne Adresse nichts, und ein Abo ohne Adresse taucht nie auf.
    assert abo_service.abos_fuer(abos, "") == []
    assert abo_service.abos_fuer(abos, "   ") == []
    assert abo_service.abos_fuer(abos, None) == []


def test_der_speicher_behaelt_die_echte_adresse(client, tmp_path):
    """Maskiert wird nur, was den Dienst verlässt. Der Mailversand braucht die
    echte Adresse, sonst geht die Zustellung an `s***@redaktion.example`."""
    client.post("/abo", json={"regel": REGEL, "email": "schmitt@redaktion.example",
                              "rhythmus": "taeglich"})
    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert auf_platte[0]["email"] == "schmitt@redaktion.example"


# --- Kostendeckel (der Dienst steht öffentlich vor einem bezahlten Modell) -

def test_tageskontingent_gibt_429_mit_klartext(app, tmp_path, monkeypatch):
    """Ohne Deckel ist ein fremdes Skript eine unbegrenzte OpenAI-Rechnung.
    Der Deckel muss deshalb greifen, BEVOR das Modell gerufen wird."""
    monkeypatch.setattr(abo_store, "MAX_VORSCHAU_PRO_TAG", 1)
    aufrufe = []
    monkeypatch.setattr(abo_service, "_regel_bauen",
                        lambda *a: aufrufe.append(1) or dict(REGEL))
    c = app.test_client()
    assert c.post("/entwurf", json={"satz": "Freibad"}).status_code == 200
    r = c.post("/entwurf", json={"satz": "Freibad"})
    assert r.status_code == 429
    assert r.get_json()["fehler"] == abo_store.MELDUNG_TAG
    assert "—" not in r.get_json()["fehler"]
    assert len(aufrufe) == 1, "das Modell wurde trotz Deckel gerufen"


def test_deckel_je_ip_trennt_die_aufrufer(app, monkeypatch):
    monkeypatch.setattr(abo_store, "MAX_VORSCHAU_PRO_IP_STUNDE", 1)
    c = app.test_client()
    kopf = {"X-Forwarded-For": "1.2.3.4, 10.0.0.1"}
    assert c.post("/entwurf", json={"satz": "x"}, headers=kopf).status_code == 200
    assert c.post("/entwurf", json={"satz": "x"}, headers=kopf).status_code == 429
    # Eine andere IP hinter demselben Load-Balancer darf weiterarbeiten.
    r = c.post("/entwurf", json={"satz": "x"},
               headers={"X-Forwarded-For": "5.6.7.8"})
    assert r.status_code == 200


def test_unerreichbarer_speicher_laesst_keine_vorschau_laufen(app, monkeypatch):
    """Fail closed: ohne Zähler ist der Deckel wirkungslos, und ein Dienst ohne
    Deckel steht offen im Netz vor einem kostenpflichtigen Modell."""
    def kaputt(*a, **kw):
        raise RuntimeError("GCS weg")

    monkeypatch.setattr(abo_store.LokalerStore, "verbrauche_vorschau", kaputt)
    r = app.test_client().post("/entwurf", json={"satz": "Freibad"})
    assert r.status_code == 503
    assert "Speicher" in r.get_json()["fehler"]


def test_health_fasst_weder_korpus_noch_speicher_an(tmp_path, monkeypatch):
    """Startprobe von Cloud Run: ein Korpus-Download oder ein GCS-Roundtrip
    hier würde den Container töten, bevor er den ersten Request sieht."""
    def nie(*a, **kw):
        raise AssertionError("health hat den Speicher angefasst")

    monkeypatch.setattr(abo_store.LokalerStore, "lade_abos", nie)
    a = abo_service.create_app(datei=tmp_path / "abos.json",
                               korpus=lambda: 1 / 0)
    daten = a.test_client().get("/health").get_json()
    assert daten["ok"] is True and daten["korpus_geladen"] is False


def test_abbestell_link_zeigt_nicht_auf_localhost(monkeypatch):
    """Eine Mail aus der Cloud mit einem localhost-Link ist ein Abo, das
    niemand abbestellen kann."""
    monkeypatch.setenv("ABO_BASE_URL", "https://abo.example/")

    class Modul:
        @staticmethod
        def unsubscribe_token(abo_id):
            return f"tok-{abo_id}"

    assert abo_service._abbestell_link(Modul, "a1") == \
        "https://abo.example/abbestellen?t=tok-a1"


# --- Abos speichern -------------------------------------------------------

def test_abo_anlegen_listen_und_loeschen(client, tmp_path):
    r = client.post("/abo", json={"regel": REGEL, "email": "red@example.org",
                                  "rhythmus": "taeglich"})
    assert r.status_code == 201
    abo = r.get_json()["abo"]
    assert abo["titel"] == "Freibad Fürstenau"
    assert abo["aktiv"] is True and abo["erstellt"]

    liste = client.get("/abos?email=red@example.org").get_json()["abos"]
    assert [a["id"] for a in liste] == [abo["id"]]

    # Persistiert wird sofort, nicht erst beim Herunterfahren — und zwar im
    # KLARTEXT (der Mailversand braucht die echte Adresse; maskiert wird nur,
    # was den Dienst über HTTP verlässt).
    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert auf_platte[0]["email"] == "red@example.org"

    assert client.delete(f"/abo/{abo['id']}").status_code == 200
    assert client.get("/abos").get_json()["abos"] == []
    assert json.loads((tmp_path / "abos.json").read_text(encoding="utf-8")) == []


def test_abo_braucht_email_und_regel(client):
    r = client.post("/abo", json={"regel": REGEL, "email": "keine-adresse",
                                  "rhythmus": "taeglich"})
    assert r.status_code == 400 and "fehler" in r.get_json()
    r = client.post("/abo", json={"regel": {}, "email": "a@b.de",
                                  "rhythmus": "taeglich"})
    assert r.status_code == 400


def test_unbekannter_rhythmus_wird_taeglich_statt_abgelehnt(client):
    # Seit „sofort" weg ist, darf ein alter Client kein 400 kassieren — sein
    # Abo läuft dann eben täglich.
    r = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                  "rhythmus": "sofort"})
    assert r.status_code == 201
    assert r.get_json()["abo"]["rhythmus"] == "taeglich"


def test_unbekanntes_abo_gibt_404(client):
    assert client.delete("/abo/gibtsnicht").status_code == 404
    assert client.post("/abo/gibtsnicht/rueckblick").status_code == 404
    assert client.post("/abo/gibtsnicht/testmail").status_code == 404


# --- Rückblick ------------------------------------------------------------

def test_rueckblick_wird_am_abo_gespeichert(client, tmp_path, monkeypatch):
    # Alles im 90-Tage-Fenster, damit der Zeitfilter den Test nicht datiert.
    monkeypatch.setattr(abo_service, "_im_fenster", lambda kand, tage: True)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/rueckblick")
    assert r.status_code == 200
    rb = r.get_json()["rueckblick"]
    assert rb["status"] == "fertig"
    assert rb["geprueft"] == 2
    assert [t["id"] for t in rb["treffer"]] == ["fuerstenau:1"]

    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert auf_platte[0]["rueckblick"]["treffer"][0]["id"] == "fuerstenau:1"


def test_neuer_rueckblick_behaelt_die_bezahlten_inhaltsauszuege(client, tmp_path,
                                                               monkeypatch):
    """Den Inhaltsauszug schreibt nur der Zustell-Lauf, je Dokument einmal.
    Ein Klick auf „Rückblick" darf ihn nicht wegwerfen (Additiv, nie ersetzend)."""
    monkeypatch.setattr(abo_service, "_im_fenster", lambda kand, tage: True)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    auszug = {"version": 1, "stellen": [{"top": "", "zusammenfassung": "x", "zitat": "y"}]}
    abos = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    abos[0]["rueckblick"] = {"status": "fertig", "treffer": [
        {"id": "fuerstenau:1", "inhalt": auszug}, {"id": "weg:9", "inhalt": auszug}]}
    (tmp_path / "abos.json").write_text(json.dumps(abos), encoding="utf-8")

    rb = client.post(f"/abo/{abo['id']}/rueckblick").get_json()["rueckblick"]

    assert [t["id"] for t in rb["treffer"]] == ["fuerstenau:1"]
    assert rb["treffer"][0]["inhalt"] == auszug
    assert rb["treffer"][0]["begruendung"] == "behandelt das Freibad"


def test_rueckblick_deckelt_die_urteile(client, monkeypatch):
    monkeypatch.setattr(abo_service, "_im_fenster", lambda kand, tage: True)
    monkeypatch.setattr(abo_service, "RUECKBLICK_DECKEL", 1)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    rb = client.post(f"/abo/{abo['id']}/rueckblick").get_json()["rueckblick"]
    assert rb["geprueft"] == 1


# --- Testmail -------------------------------------------------------------

def test_testmail_ohne_modul_erklaert_sich(client, monkeypatch):
    """abo_mail entsteht parallel. Fehlt es, muss die Oberfläche das sagen
    statt einen ImportError zu zeigen."""
    monkeypatch.setattr(abo_service, "_mail_modul", lambda: None)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/testmail")
    assert r.status_code == 503
    assert "abo_mail" in r.get_json()["fehler"]


def test_testmail_geht_ueber_render_und_sende(client, monkeypatch):
    """Der reguläre Weg: abo_mail rendert, abo_mail verschickt."""
    gesehen = {}

    class FakeMail:
        @staticmethod
        def render(nachrichten, *, empfaenger, unsubscribe_link):
            gesehen.update(nachrichten=nachrichten, empfaenger=empfaenger,
                           link=unsubscribe_link("abo1"))
            return "Betreff", "<p>html</p>", "text"

        @staticmethod
        def sende(empfaenger, betreff, html, text):
            gesehen.update(gesendet=(empfaenger, betreff, html, text))
            return True

        @staticmethod
        def unsubscribe_token(abo_id):
            return f"tok-{abo_id}"

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/testmail")
    assert r.status_code == 200, r.get_json()
    assert gesehen["empfaenger"] == "a@b.de"
    assert gesehen["nachrichten"][0]["kandidat"]["betreff"].startswith("Sanierung")
    assert "tok-abo1" in gesehen["link"]
    assert gesehen["gesendet"][1] == "Betreff"


def test_testmail_legt_den_abzug_der_mail_ab(client, monkeypatch):
    """Auch die Testmail trägt den Feedback-Knopf, also braucht sie ihren Abzug."""
    import abo_mail
    gesehen = {}

    class FakeMail:
        @staticmethod
        def render(nachrichten, *, empfaenger, unsubscribe_link):
            return abo_mail.Gerendert("B", "<p>h</p>", "t", archiv={"mail_id": "x"})

        @staticmethod
        def sende(empfaenger, betreff, html, text, *, archiv=None):
            gesehen["archiv"] = archiv
            return True

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    assert client.post(f"/abo/{abo['id']}/testmail").status_code == 200
    assert gesehen["archiv"] == {"mail_id": "x"}


def test_testmail_meldet_gescheiterten_versand(client, monkeypatch):
    """`sende` wirft nie, es gibt False zurück (z.B. ohne Resend-Key). Ohne
    diese Prüfung meldete die Oberfläche einen Erfolg, den es nie gab."""
    class FakeMail:
        @staticmethod
        def render(nachrichten, *, empfaenger, unsubscribe_link):
            return "B", "<p>h</p>", "t"

        @staticmethod
        def sende(empfaenger, betreff, html, text):
            return False

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/testmail")
    assert r.status_code == 502
    assert "nicht angenommen" in r.get_json()["fehler"]


def test_abbestellen_deaktiviert_das_abo(client, monkeypatch):
    """Der Abbestell-Link in der Mail soll im Prototyp nicht ins Leere gehen."""
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]

    class FakeMail:
        @staticmethod
        def verify_unsubscribe_token(token):
            return abo["id"] if token == "gut" else None

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    assert client.get("/abbestellen?t=boese").status_code == 400
    # Der Link öffnet erst eine Rückfrage (Link-Scanner rufen jeden Link ab).
    assert client.get("/abbestellen?t=gut").status_code == 200
    assert client.get("/abos?email=a@b.de").get_json()["abos"][0]["aktiv"] is True
    assert client.post("/abbestellen", data={"t": "gut"}).status_code == 200
    # Die von Hand geschriebene Schreibweise darf auch nicht scheitern.
    assert client.post("/abbestellen?token=gut").status_code == 200
    assert client.get("/abos?email=a@b.de").get_json()["abos"][0]["aktiv"] is False


def test_testmail_ruft_das_modul_mit_passenden_argumenten(client, monkeypatch):
    """Fallback, falls abo_mail seine Oberfläche ändert: Argumente werden über
    die Parameternamen gebunden, nicht über die Position."""
    gesehen = {}

    class FakeMail:
        @staticmethod
        def sende_zustellung(empfaenger, nachrichten):
            gesehen.update(empfaenger=empfaenger, nachrichten=nachrichten)
            return {"id": "msg_1"}

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/testmail")
    assert r.status_code == 200, r.get_json()
    assert gesehen["empfaenger"] == "a@b.de"
    assert gesehen["nachrichten"][0]["kandidat"]["id"] == "fuerstenau:1"


def test_testmail_meldet_unpassende_signatur_statt_zu_krachen(client, monkeypatch):
    class FakeMail:
        @staticmethod
        def sende_zustellung(irgendwas_unbekanntes):
            return None

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: FakeMail)
    abo = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                    "rhythmus": "taeglich"}).get_json()["abo"]
    r = client.post(f"/abo/{abo['id']}/testmail")
    assert r.status_code == 501
    assert "irgendwas_unbekanntes" in r.get_json()["fehler"]


# --- Reine Bausteine ------------------------------------------------------

def test_korpus_wird_nur_einmal_geladen(monkeypatch, tmp_path):
    """Der Bestand hat über 5000 Einträge. Pro Request laden hieße: jeder
    Klick zahlt den Download erneut."""
    zaehler = {"n": 0}

    def laden():
        zaehler["n"] += 1
        return list(KANDIDATEN)

    a = abo_service.create_app(datei=tmp_path / "abos.json", korpus=laden)
    monkeypatch.setattr(abo_service, "_kandidaten", lambda regel, alle: list(alle))
    monkeypatch.setattr(abo_service, "_katalog", lambda index: [])
    monkeypatch.setattr(abo_service, "_regel_bauen",
                        lambda satz, katalog, bisher, hinweis: dict(REGEL))
    monkeypatch.setattr(abo_service, "_volltexte", lambda keys: {})
    monkeypatch.setattr(abo_service, "_urteil",
                        lambda k, t, v: [{"passt": False, "konfidenz": 0.0,
                                          "begruendung": "", "fundstelle": ""}])
    c = a.test_client()
    c.post("/entwurf", json={"satz": "Freibad"})
    c.post("/entwurf", json={"satz": "Freibad"})
    assert zaehler["n"] == 1


def _stiller_service(tmp_path, monkeypatch, laden):
    """Service, dessen Pipeline nichts tut - hier zählt nur der Korpus."""
    monkeypatch.setattr(abo_service, "_kandidaten", lambda regel, alle: [])
    monkeypatch.setattr(abo_service, "_katalog", lambda index: [])
    monkeypatch.setattr(abo_service, "_regel_bauen",
                        lambda satz, katalog, bisher, hinweis: dict(REGEL))
    monkeypatch.setattr(abo_service, "_volltexte", lambda keys: {})
    return abo_service.create_app(datei=tmp_path / "abos.json", korpus=laden)


def test_korpus_wird_nach_ablauf_der_ttl_neu_geladen(monkeypatch, tmp_path):
    """In der Cloud läuft eine Instanz mit min-instances=1 tagelang durch. Ohne
    Ablaufzeit sähe ein Abo-Dienst neue Dokumente erst nach dem nächsten
    Deploy, also ausgerechnet das nicht, wofür es ihn gibt."""
    zaehler = {"n": 0}

    def laden():
        zaehler["n"] += 1
        return list(KANDIDATEN)

    monkeypatch.setattr(abo_service, "KORPUS_TTL", 0)
    c = _stiller_service(tmp_path, monkeypatch, laden).test_client()
    c.post("/entwurf", json={"satz": "Freibad"})
    c.post("/entwurf", json={"satz": "Freibad"})
    assert zaehler["n"] == 2


def test_gescheitertes_nachladen_behaelt_den_alten_korpus(monkeypatch, tmp_path):
    """Ein Ausfall der Quelle darf den Dienst nicht lahmlegen: der alte Stand
    ist deutlich besser als eine Fehlermeldung."""
    zaehler = {"n": 0}

    def laden():
        zaehler["n"] += 1
        if zaehler["n"] > 1:
            raise RuntimeError("GCS nicht erreichbar")
        return list(KANDIDATEN)

    monkeypatch.setattr(abo_service, "KORPUS_TTL", 0)
    c = _stiller_service(tmp_path, monkeypatch, laden).test_client()
    assert c.post("/entwurf", json={"satz": "Freibad"}).status_code == 200
    r = c.post("/entwurf", json={"satz": "Freibad"})
    assert r.status_code == 200, r.get_json()


def test_erstes_laden_scheitert_als_klarer_fehler(monkeypatch, tmp_path):
    """Beim ersten Laden gibt es keinen alten Stand, den man retten könnte."""
    def laden():
        raise RuntimeError("GCS nicht erreichbar")

    c = _stiller_service(tmp_path, monkeypatch, laden).test_client()
    r = c.post("/entwurf", json={"satz": "Freibad"})
    assert r.status_code == 502
    assert "GCS nicht erreichbar" in r.get_json()["fehler"]


def test_ein_gescheitertes_urteil_kippt_nicht_die_ganze_vorschau(app, monkeypatch):
    def launisch(kand, themen, text):
        if kand["slug"] == "melle":
            raise RuntimeError("Rate-Limit")
        return [{"passt": True, "konfidenz": 0.8, "begruendung": "ja",
                 "fundstelle": "x"}]

    monkeypatch.setattr(abo_service, "_urteil", launisch)
    daten = app.test_client().post("/entwurf",
                                   json={"satz": "Freibad"}).get_json()
    assert [t["id"] for t in daten["vorschau"]] == ["fuerstenau:1"]


def test_durchlauf_zaehlt_gescheiterte_urteile(app, monkeypatch):
    """Scheitert jedes Urteil (fehlendes Modell-Backend), sieht das Ergebnis
    sonst aus wie „nichts gefunden". Die Zahl macht den Ausfall sichtbar."""
    def weg(kand, themen, text):
        raise RuntimeError("claude-CLI nicht gefunden")

    monkeypatch.setattr(abo_service, "_urteil", weg)
    ergebnis = abo_service.durchlauf(REGEL, list(KANDIDATEN), deckel=5)

    assert ergebnis["treffer"] == []
    assert ergebnis["geprueft"] > 0
    assert ergebnis["gescheitert"] == ergebnis["geprueft"]


def test_speicher_liest_kaputte_datei_als_leer(tmp_path):
    """Eine halb geschriebene JSON-Datei darf den Prototyp nicht blockieren."""
    p = tmp_path / "abos.json"
    p.write_text("{kaputt", encoding="utf-8")
    assert abo_service.lade_abos(p) == []


def test_speicher_legt_das_verzeichnis_an(tmp_path):
    p = pathlib.Path(tmp_path) / "tief" / "abos.json"
    abo_service.speichere_abos(p, [{"id": "x"}])
    assert json.loads(p.read_text(encoding="utf-8")) == [{"id": "x"}]


# --------------------------------------------------------------------------
# Beispiel-Abos: sichtbar für alle, aber ohne fremde Adressen
# --------------------------------------------------------------------------

def test_beispielabos_erscheinen_auch_ohne_adresse():
    # Wer die Seite zum ersten Mal öffnet, hat nichts abonniert. Eine leere
    # Liste sagt ihm nicht, was das Werkzeug kann.
    abos = [{"id": "b", "email": "team@redaktion.example", "beispiel": True},
            {"id": "e", "email": "wer@redaktion.example"}]
    assert [a["id"] for a in abo_service.abos_fuer(abos, "")] == ["b"]


def test_eigene_abos_kommen_zu_den_beispielen_dazu():
    abos = [{"id": "b", "email": "team@redaktion.example", "beispiel": True},
            {"id": "meins", "email": "Wer@redaktion.example"},
            {"id": "fremd", "email": "andere@redaktion.example"}]
    ids = [a["id"] for a in abo_service.abos_fuer(abos, " wer@redaktion.example ")]
    assert ids == ["b", "meins"]


def _beispiel_ablegen(tmp_path, **felder):
    """Legt ein Beispiel-Abo direkt in den Speicher.

    Über HTTP geht das absichtlich nicht: Beispiel-Abos sind kuratierte
    Schaufenster-Ware mit vorberechnetem Rückblick, kein Ergebnis eines Nutzerklicks.
    """
    abo = {"id": "beispiel1", "titel": "Freibad Fürstenau", "regel": REGEL,
           "email": "team@redaktion.example", "rhythmus": "taeglich", "aktiv": True,
           "beispiel": True, "erstellt": "2026-01-01T00:00:00+00:00"}
    abo.update(felder)
    abo_service.speichere_abos(pathlib.Path(tmp_path) / "abos.json", [abo])
    return abo


def test_beispielabo_laesst_sich_nicht_loeschen(client, tmp_path):
    # Die Beispiele stehen auf der öffentlichen Seite und gehören
    # niemandem. Ohne Sperre reicht ein Klick eines beliebigen Besuchers, um
    # allen anderen den Einstieg wegzunehmen.
    beispiel = _beispiel_ablegen(tmp_path)
    r = client.delete(f"/abo/{beispiel['id']}")
    assert r.status_code == 403
    assert "Beispiel-Abo" in r.get_json()["fehler"]
    assert "—" not in r.get_json()["fehler"]
    # Und es liegt noch da.
    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert [a["id"] for a in auf_platte] == ["beispiel1"]


def test_beispielabo_rechnet_seinen_rueckblick_nie_neu(client, tmp_path,
                                                      monkeypatch):
    # Der Rückblick der Beispiele ist kuratiert und kostet bei jedem Neubau
    # LLM-Geld. Ein Neuberechnen durch einen fremden Besucher ist beides:
    # bezahlte Arbeit und ein stiller Verlust des gezeigten Ergebnisses.
    def nie(*a, **kw):
        raise AssertionError("das Modell wurde trotz Sperre gerufen")

    monkeypatch.setattr(abo_service, "durchlauf", nie)
    gespeichert = {"status": "fertig", "tage": 90, "kandidaten": 7,
                   "geprueft": 7, "treffer": [{"id": "fuerstenau:1"}],
                   "dauer_ms": 1234, "stand": "2026-01-02T00:00:00+00:00"}
    beispiel = _beispiel_ablegen(tmp_path, rueckblick=gespeichert)

    r = client.post(f"/abo/{beispiel['id']}/rueckblick")
    assert r.status_code == 403
    assert "Beispiel-Abo" in r.get_json()["fehler"]
    assert "—" not in r.get_json()["fehler"]

    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert auf_platte[0]["rueckblick"] == gespeichert


def test_beispielabo_verschickt_keine_testmail(client, tmp_path, monkeypatch):
    # Die Adresse im Beispiel-Abo gehört jemand anderem. Ein Besucher, der auf
    # „Testmail" klickt, schickt sonst einem Fremden ungefragt Post, und zwar
    # so oft er mag.
    class NieMail:
        @staticmethod
        def render(*a, **kw):
            raise AssertionError("es wurde trotz Sperre eine Mail gebaut")

        @staticmethod
        def sende(*a, **kw):
            raise AssertionError("es ging trotz Sperre eine Mail raus")

    monkeypatch.setattr(abo_service, "_mail_modul", lambda: NieMail)
    beispiel = _beispiel_ablegen(
        tmp_path, rueckblick={"status": "fertig",
                              "treffer": [{"id": "fuerstenau:1"}]})
    r = client.post(f"/abo/{beispiel['id']}/testmail")
    assert r.status_code == 403
    assert "Beispiel-Abo" in r.get_json()["fehler"]
    assert "—" not in r.get_json()["fehler"]
    # Auch nicht maskiert: die fremde Adresse hat in der Absage nichts zu suchen.
    assert "redaktion.example" not in r.get_data(as_text=True)


def test_eigenes_abo_bleibt_neben_dem_beispiel_voll_bedienbar(client, tmp_path,
                                                              monkeypatch):
    # Die Sperre darf nur die Beispiele treffen. Griffe sie zu weit, wäre der
    # Dienst für seinen eigentlichen Zweck tot, ohne dass ein Fehler auffällt.
    monkeypatch.setattr(abo_service, "_im_fenster", lambda kand, tage: True)
    _beispiel_ablegen(tmp_path)
    meins = client.post("/abo", json={"regel": REGEL, "email": "a@b.de",
                                      "rhythmus": "taeglich"}).get_json()["abo"]

    rb = client.post(f"/abo/{meins['id']}/rueckblick")
    assert rb.status_code == 200
    assert [t["id"] for t in rb.get_json()["rueckblick"]["treffer"]] == \
        ["fuerstenau:1"]
    assert client.delete(f"/abo/{meins['id']}").status_code == 200

    # Das Beispiel hat all das unbeschadet überstanden.
    auf_platte = json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert [a["id"] for a in auf_platte] == ["beispiel1"]


def test_gesperrter_rueckblick_kostet_kein_kontingent(app, tmp_path, monkeypatch):
    # Die Sperre muss VOR dem Zähler stehen. Sonst kann ein Besucher mit
    # Klicks auf ein Beispiel-Abo das Tageskontingent leerlaufen lassen und
    # allen anderen die Vorschau nehmen, ohne dass er dafür etwas bekommt.
    monkeypatch.setattr(abo_store, "MAX_VORSCHAU_PRO_TAG", 1)
    beispiel = _beispiel_ablegen(tmp_path)
    c = app.test_client()
    assert c.post(f"/abo/{beispiel['id']}/rueckblick").status_code == 403
    # Das eine Kontingent des Tages ist noch da.
    assert c.post("/entwurf", json={"satz": "Freibad"}).status_code == 200


@pytest.mark.parametrize("abo,erwartet", [
    ({"beispiel": True}, True),
    ({"beispiel": False}, False),
    ({}, False),
    (None, False),
])
def test_ist_beispiel_ist_eine_reine_funktion(abo, erwartet):
    # Ein fehlendes Feld darf niemals „geschützt" heißen: sonst wäre nach
    # einem halb migrierten Datensatz plötzlich jedes Abo unlöschbar.
    assert abo_service.ist_beispiel(abo) is erwartet


def test_beispielabo_traegt_keine_adresse_nach_aussen():
    # Es geht an jeden raus, also darf dort auch keine Maske stehen, aus der
    # sich über die Domäne noch etwas ableiten ließe.
    oeffentlich = abo_service.oeffentliches_abo(
        {"id": "b", "email": "admin@example.org", "beispiel": True})
    assert oeffentlich["email"] == ""
    # Ein normales Abo bleibt maskiert, nicht leer.
    assert abo_service.oeffentliches_abo(
        {"id": "e", "email": "schmitt@redaktion.example"})["email"] == "s***@redaktion.example"
