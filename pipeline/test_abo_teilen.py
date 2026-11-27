"""Themen teilen, kopieren, Gebiet je Abo (Paket C4).

Drei Dinge, die zusammengehören: ein Thema für die Redaktion sichtbar machen,
es als eigenständige Kopie übernehmen, und je Abo festhalten, für welches
Gebiet es gelten soll.
"""
import time

import pytest

import abo_auth
import abo_service
import abo_teilen as T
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


def _kopf(email):
    return {"Authorization": f"Bearer {abo_auth.signiere(email, time.time() + 900, SECRET)}"}


def _lege_an(client, email, titel="Freibad", **extra):
    r = client.post("/abo", json=dict({"regel": dict(REGEL, titel=titel),
                                       "email": email, "rhythmus": "sofort"}, **extra),
                    headers=_kopf(email))
    assert r.status_code == 201, r.get_json()
    return r.get_json()["abo"]


# ---------------------------------------------------------------------------
# Reine Logik
# ---------------------------------------------------------------------------
def test_fehlendes_feld_heisst_privat():
    """Alt-Abos wurden ohne jede Sichtbarkeitsfrage angelegt. Sie nachträglich
    für die ganze Redaktion zu öffnen wäre ein Vertrauensbruch — ein Thema wie
    „Bauskandal Kommune X" verrät, woran jemand gerade arbeitet."""
    assert T.ist_geteilt({"titel": "Alt-Abo"}) is False
    assert T.ist_geteilt({"geteilt": True}) is True
    assert T.ist_geteilt({"geteilt": False}) is False


def test_geteiltes_abo_traegt_keine_adresse_nach_aussen():
    abo = {"id": "a1", "titel": "Freibad", "satz": "Was wird aus dem Freibad?",
           "regel": REGEL, "email": "a.muster@redaktion.example", "geteilt": True,
           "gebiet": ["Melle"], "rueckblick": {"stand": "2026-08-10T06:00:00Z",
                                               "treffer": [{"id": "melle:1"}]}}

    oeff = T.geteiltes_abo(abo)

    assert "email" not in oeff
    assert oeff["titel"] == "Freibad"
    assert oeff["gebiet"] == ["Melle"]
    # Die Trefferliste des letzten Laufs kommt mit, samt Standangabe. Live neu
    # zu rechnen dauert 40 bis 90 Sekunden — dafür ist eine Übersichtsliste
    # der falsche Ort.
    assert oeff["letzter_lauf"]["stand"] == "2026-08-10T06:00:00Z"
    assert oeff["letzter_lauf"]["treffer"] == [{"id": "melle:1"}]


def test_geteiltes_abo_ohne_lauf_bleibt_leer():
    oeff = T.geteiltes_abo({"id": "a1", "titel": "X", "regel": REGEL, "geteilt": True})

    assert oeff["letzter_lauf"] is None


def test_kopie_ist_eigenstaendig():
    """Kein Verweis auf das Original: der würde eine Kopplung suggerieren, die
    es nicht gibt. Wer das Original ändert oder löscht, ändert die Kopie nicht."""
    original = {"id": "a1", "titel": "Freibad", "satz": "Satz", "regel": REGEL,
                "email": "chef@redaktion.example", "geteilt": True, "gebiet": ["Melle"]}

    kopie = T.kopie_von(original, "a.muster@redaktion.example", "taeglich",
                        gebiet=["Bramsche"], geteilt=True)

    assert kopie["email"] == "a.muster@redaktion.example"
    assert kopie["rhythmus"] == "taeglich"
    assert kopie["regel"] == REGEL
    assert kopie["id"] != original["id"]
    # Das Gebiet ist das des KOPIERENDEN, nicht das des Originals.
    assert kopie["gebiet"] == ["Bramsche"]
    assert kopie["geteilt"] is True
    assert "original" not in kopie and "quelle" not in kopie
    assert kopie["rueckblick"] is None


def test_gebiet_null_heisst_alle():
    """Dieselben drei Zustände wie im Nutzerprofil: `null` = nie gewählt = alle,
    `[]` = bewusst alles abgewählt, sonst die Auswahl."""
    assert T.normiere_gebiet(None) is None
    assert T.normiere_gebiet([]) == []
    assert T.normiere_gebiet(["Melle", "gemeinde:Probehain"]) == ["Melle", "gemeinde:Probehain"]
    assert T.normiere_gebiet("kaputt") is None
    assert T.normiere_gebiet([1, None, "Melle"]) == ["Melle"]


@pytest.mark.parametrize("gebiet,stadt,kommune,drin", [
    (None, "Melle", "Melle", True),                       # nie gewählt = alle
    ([], "Melle", "Melle", False),                        # bewusst alles ab
    (["Melle"], "Melle", "Melle", True),
    (["Melle"], "Bramsche", "Bramsche", False),
    # Ganze Samtgemeinde gewählt: jede Mitgliedsgemeinde ist drin.
    (["Samtgemeinde Lindental"], "Samtgemeinde Lindental", "Eichendorf", True),
    # Nur eine Mitgliedsgemeinde gewählt.
    (["gemeinde:Eichendorf"], "Samtgemeinde Lindental", "Eichendorf", True),
    (["gemeinde:Probehain"], "Samtgemeinde Lindental", "Eichendorf", False),
])
def test_gebietsfilter(gebiet, stadt, kommune, drin):
    treffer = {"id": "x", "stadt": stadt, "kommune": kommune}

    assert T.im_gebiet(treffer, gebiet) is drin


def test_gebietsfilter_ohne_kommune_faellt_auf_die_stadt_zurueck():
    assert T.im_gebiet({"id": "x", "stadt": "Melle"}, ["Melle"]) is True


def test_filtere_treffer():
    treffer = [{"id": "1", "stadt": "Melle"}, {"id": "2", "stadt": "Bramsche"}]

    assert [t["id"] for t in T.filtere_treffer(treffer, ["Melle"])] == ["1"]
    assert [t["id"] for t in T.filtere_treffer(treffer, None)] == ["1", "2"]


def test_gebiet_weicht_ab_vergleicht_als_menge():
    """Die Reihenfolge der Auswahl ist bedeutungslos — ein Hinweis „weicht ab",
    der nur an der Sortierung hängt, wäre reines Rauschen."""
    assert T.gebiet_weicht_ab(["Melle", "Bramsche"], ["Bramsche", "Melle"]) is False
    assert T.gebiet_weicht_ab(["Melle"], ["Melle", "Bramsche"]) is True
    assert T.gebiet_weicht_ab(None, None) is False
    assert T.gebiet_weicht_ab(None, []) is True
    assert T.gebiet_weicht_ab([], None) is True


# ---------------------------------------------------------------------------
# Endpunkte
# ---------------------------------------------------------------------------
def test_anlegen_speichert_teilen_und_gebiet(client):
    abo = _lege_an(client, "a.muster@redaktion.example", geteilt=True, gebiet=["Melle"])

    assert abo["geteilt"] is True
    assert abo["gebiet"] == ["Melle"]


def test_anlegen_ohne_angabe_ist_privat(client):
    """Der Vorgabewert steht in der OBERFLÄCHE (Kästchen angehakt), nicht im
    Dienst. Wer den Dienst ohne das Feld ruft, hat sich nicht entschieden — und
    dann ist privat die einzige vertretbare Annahme."""
    abo = _lege_an(client, "a.muster@redaktion.example")

    assert abo["geteilt"] is False
    assert abo["gebiet"] is None


def test_geteilte_liste_zeigt_fremde_themen_ohne_adresse(client):
    _lege_an(client, "chef@redaktion.example", titel="Chefsache", geteilt=True)
    _lege_an(client, "chef@redaktion.example", titel="Geheim")

    r = client.get("/themen-geteilt", headers=_kopf("a.muster@redaktion.example"))

    themen = r.get_json()["themen"]
    assert [t["titel"] for t in themen] == ["Chefsache"]
    assert all("email" not in t for t in themen)


def test_geteilte_liste_verlangt_ein_token(client):
    """Nur Angemeldete sollen die Themen der Redaktion lesen."""
    _lege_an(client, "chef@redaktion.example", titel="Chefsache", geteilt=True)

    assert client.get("/themen-geteilt").status_code == 401


def test_teilen_nachtraeglich_umschalten(client):
    abo = _lege_an(client, "a.muster@redaktion.example")

    r = client.post(f"/abo/{abo['id']}/teilen", json={"geteilt": True},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 200 and r.get_json()["abo"]["geteilt"] is True
    assert len(client.get("/themen-geteilt",
                          headers=_kopf("chef@redaktion.example")).get_json()["themen"]) == 1


def test_fremdes_abo_laesst_sich_nicht_teilen(client):
    fremd = _lege_an(client, "chef@redaktion.example")

    r = client.post(f"/abo/{fremd['id']}/teilen", json={"geteilt": True},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403


def test_gebiet_je_abo_aendern(client):
    abo = _lege_an(client, "a.muster@redaktion.example", gebiet=["Melle"])

    r = client.post(f"/abo/{abo['id']}/gebiet", json={"gebiet": ["Bramsche"]},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.get_json()["abo"]["gebiet"] == ["Bramsche"]


def test_kopie_ueberlebt_das_loeschen_des_originals(client):
    original = _lege_an(client, "chef@redaktion.example", titel="Chefsache", geteilt=True)

    r = client.post(f"/abo/{original['id']}/uebernehmen",
                    json={"email": "a.muster@redaktion.example", "rhythmus": "sofort",
                          "gebiet": ["Bramsche"], "geteilt": False},
                    headers=_kopf("a.muster@redaktion.example"))
    assert r.status_code == 201
    kopie = r.get_json()["abo"]

    client.delete(f"/abo/{original['id']}", headers=_kopf("chef@redaktion.example"))

    meine = client.get("/abos", headers=_kopf("a.muster@redaktion.example")).get_json()["abos"]
    assert [a["id"] for a in meine] == [kopie["id"]]
    assert meine[0]["titel"] == "Chefsache"
    assert meine[0]["gebiet"] == ["Bramsche"]


def test_uebernehmen_geht_nur_bei_geteilten_themen(client):
    privat = _lege_an(client, "chef@redaktion.example", titel="Geheim")

    r = client.post(f"/abo/{privat['id']}/uebernehmen",
                    json={"email": "a.muster@redaktion.example", "rhythmus": "sofort"},
                    headers=_kopf("a.muster@redaktion.example"))

    assert r.status_code == 403
