"""Der Abo-Speicher — geprüft wird das, was in der Cloud still Daten kostet.

Kein Netz: der GCS-Store läuft gegen einen Fake-Bucket, der die GCS-Semantik
nachbildet, die hier zählt (Generation je Objekt, `PreconditionFailed` bei
veralteter Generation). Bewusst über die echten `s3util`-Helfer statt gegen
gemockte Store-Methoden — sonst testete das hier nur sich selbst und nicht den
Weg, den die Daten in der Cloud wirklich nehmen.
"""

import datetime
import json

import pytest
from google.api_core import exceptions as gexc

import abo_store


UTC = datetime.timezone.utc
JETZT = datetime.datetime(2026, 8, 6, 14, 30, tzinfo=UTC)


# --------------------------------------------------------------------------
# Fake-GCS
# --------------------------------------------------------------------------

class FakeBlob:
    def __init__(self, bucket, key):
        self._bucket = bucket
        self._key = key
        self.cache_control = None

    @property
    def generation(self):
        return self._bucket.generationen[self._key]

    def download_as_bytes(self):
        return self._bucket.objekte[self._key]

    def upload_from_string(self, data, content_type=None, **kw):
        # Der Fremdschreiber sitzt bewusst HIER und nicht beim Lesen: nur ein
        # Schreibvorgang zwischen unserem Lesen und unserem Schreiben erzeugt
        # den Konflikt, gegen den die Precondition existiert.
        if self._bucket.beim_schreiben:
            self._bucket.beim_schreiben(self._bucket, self._key)
        erwartet = kw.get("if_generation_match")
        ist = self._bucket.generationen.get(self._key, 0)
        if erwartet is not None and erwartet != ist:
            raise gexc.PreconditionFailed("generation mismatch")
        self._bucket.objekte[self._key] = (
            data if isinstance(data, bytes) else data.encode("utf-8"))
        self._bucket.generationen[self._key] = ist + 1
        self._bucket.schreibvorgaenge.append(self._key)


class FakeBucket:
    """Bucket mit Generationen. `beim_schreiben` schiebt einen Fremdschreiber
    zwischen unser Lesen und unser Schreiben."""

    def __init__(self, objekte=None):
        self.objekte = dict(objekte or {})
        self.generationen = {k: 1 for k in self.objekte}
        self.schreibvorgaenge = []
        self.beim_schreiben = None

    def blob(self, key):
        return FakeBlob(self, key)

    def get_blob(self, key):
        return FakeBlob(self, key) if key in self.objekte else None

    def einmal_dazwischen(self, daten):
        """Genau ein fremder Schreibvorgang, dann Ruhe."""
        def hook(b, key):
            b.beim_schreiben = None
            b.setze_json(key, daten)
        self.beim_schreiben = hook

    def setze_json(self, key, daten):
        self.objekte[key] = json.dumps(daten).encode("utf-8")
        self.generationen[key] = self.generationen.get(key, 0) + 1

    def lies_json(self, key):
        return json.loads(self.objekte[key])


@pytest.fixture
def bucket():
    return FakeBucket()


@pytest.fixture
def store(bucket):
    return abo_store.GcsStore(bucket=bucket)


def abo(id_="a1", email="red@example.org"):
    return {"id": id_, "titel": "Freibad", "email": email, "aktiv": True}


# --------------------------------------------------------------------------
# Ablageort
# --------------------------------------------------------------------------

def test_abos_liegen_unter_dem_abos_prefix(store, bucket):
    """Der Prefix ist der Vertrag mit der IAM-Bedingung des Service-Accounts:
    schreibt der Store woandershin, verliert er in der Cloud das Schreibrecht."""
    store.abo_anlegen(abo())
    assert list(bucket.objekte) == ["abos/abos.json"]
    assert abo_store.ABOS_KEY.startswith("abos/")
    assert abo_store.KONTINGENT_KEY.startswith("abos/")


def test_ohne_bucket_name_ein_klarer_fehler_statt_eines_falschen_ablageorts(monkeypatch):
    monkeypatch.setitem(abo_store.s3util._ENV, "FEEDBACK_GCS_BUCKET", "")
    s = abo_store.GcsStore()
    with pytest.raises(abo_store.SpeicherFehler) as exc:
        s.lade_abos()
    assert "FEEDBACK_GCS_BUCKET" in str(exc.value)


# --------------------------------------------------------------------------
# Compare-and-Swap
# --------------------------------------------------------------------------

def test_anlegen_und_lesen(store):
    store.abo_anlegen(abo())
    assert [a["id"] for a in store.lade_abos()] == ["a1"]


def test_paralleles_anlegen_verliert_kein_abo(store, bucket):
    """Der Kernfall: zwei Instanzen legen gleichzeitig an. Ohne Precondition
    gewinnt der Letzte und das andere Abo ist spurlos weg."""
    store.abo_anlegen(abo("a1"))
    bucket.einmal_dazwischen([abo("a1"), abo("fremd")])
    store.abo_anlegen(abo("a2"))
    assert sorted(a["id"] for a in store.lade_abos()) == ["a1", "a2", "fremd"]


def test_erster_schreibvorgang_legt_nur_an_wenn_nichts_da_ist(store, bucket):
    """Generation 0 heißt „nur anlegen". Läuft ein anderer Prozess zwischen
    unserem (leeren) Lesen und dem Schreiben dazwischen, muss der Versuch
    scheitern und wiederholt werden statt dessen Objekt zu ersetzen."""
    bucket.einmal_dazwischen([abo("zuerst")])
    store.abo_anlegen(abo("danach"))
    assert sorted(a["id"] for a in store.lade_abos()) == ["danach", "zuerst"]


def test_dauerkonflikt_wirft_statt_zu_ueberschreiben(store, bucket):
    bucket.beim_schreiben = lambda b, key: b.setze_json(key, [abo("fremd")])
    with pytest.raises(abo_store.SpeicherFehler):
        store.abo_anlegen(abo("meins"))
    # Der fremde Bestand steht noch, unser Abo hat ihn NICHT ersetzt.
    assert [a["id"] for a in bucket.lies_json("abos/abos.json")] == ["fremd"]


def test_defekte_json_wird_nie_ueberschrieben(store, bucket):
    """Der bequeme Fallback (kaputt = leere Liste) wäre der eigentliche
    Datenverlust: der nächste Schreibvorgang machte ihn dauerhaft."""
    bucket.objekte["abos/abos.json"] = b"{halb geschrieben"
    bucket.generationen["abos/abos.json"] = 1
    with pytest.raises(ValueError):
        store.lade_abos()
    with pytest.raises(ValueError):
        store.abo_anlegen(abo())
    assert bucket.objekte["abos/abos.json"] == b"{halb geschrieben"
    assert bucket.schreibvorgaenge == []


def test_loeschen_und_unbekanntes_abo(store, bucket):
    store.abo_anlegen(abo("a1"))
    store.abo_anlegen(abo("a2"))
    assert store.abo_loeschen("a1") is True
    assert [a["id"] for a in store.lade_abos()] == ["a2"]
    vorher = list(bucket.schreibvorgaenge)
    assert store.abo_loeschen("gibtsnicht") is False
    # Nichts zu tun heißt: NICHT schreiben (sonst nur Konflikte für andere).
    assert bucket.schreibvorgaenge == vorher


def test_aendern_trifft_nur_dieses_abo(store, bucket):
    store.abo_anlegen(abo("a1"))
    store.abo_anlegen(abo("a2"))

    # Während unserer Änderung legt eine andere Instanz ein drittes Abo an.
    bucket.einmal_dazwischen([abo("a1"), abo("a2"), abo("a3")])
    geaendert = store.abo_aendern("a2", lambda a: {**a, "aktiv": False})
    assert geaendert["aktiv"] is False
    stand = {a["id"]: a for a in store.lade_abos()}
    assert set(stand) == {"a1", "a2", "a3"}
    assert stand["a1"]["aktiv"] is True and stand["a2"]["aktiv"] is False


def test_aendern_eines_unbekannten_abos_gibt_none(store):
    assert store.abo_aendern("weg", lambda a: a) is None


# --------------------------------------------------------------------------
# Kostendeckel
# --------------------------------------------------------------------------

def test_tagesdeckel_greift_und_meldet_ohne_em_dash():
    stand = {}
    for _ in range(3):
        stand, meldung = abo_store.kontingent_pruefen(
            stand, "1.2.3.4", JETZT, max_tag=3, max_ip_stunde=99)
        assert meldung == ""
    stand, meldung = abo_store.kontingent_pruefen(
        stand, "9.9.9.9", JETZT, max_tag=3, max_ip_stunde=99)
    assert meldung == abo_store.MELDUNG_TAG
    assert "—" not in meldung and "—" not in abo_store.MELDUNG_IP
    # Eine Ablehnung verbraucht nichts zusätzlich.
    assert stand["tag"]["2026-08-06"] == 3


def test_ip_stundendeckel_trifft_nur_diese_ip():
    stand = {}
    for _ in range(2):
        stand, meldung = abo_store.kontingent_pruefen(
            stand, "1.2.3.4", JETZT, max_tag=99, max_ip_stunde=2)
    stand, meldung = abo_store.kontingent_pruefen(
        stand, "1.2.3.4", JETZT, max_tag=99, max_ip_stunde=2)
    assert meldung == abo_store.MELDUNG_IP
    stand, meldung = abo_store.kontingent_pruefen(
        stand, "5.6.7.8", JETZT, max_tag=99, max_ip_stunde=2)
    assert meldung == ""


def test_neue_stunde_und_neuer_tag_raeumen_auf():
    stand, _ = abo_store.kontingent_pruefen({}, "1.2.3.4", JETZT,
                                            max_tag=99, max_ip_stunde=1)
    spaeter = JETZT + datetime.timedelta(hours=1)
    stand, meldung = abo_store.kontingent_pruefen(stand, "1.2.3.4", spaeter,
                                                  max_tag=99, max_ip_stunde=1)
    assert meldung == ""
    # Alte Stunden-/Tageszähler wachsen nicht ewig mit.
    assert list(stand["ip"]) == ["2026-08-06T15|1.2.3.4"]
    morgen = JETZT + datetime.timedelta(days=1)
    stand, _ = abo_store.kontingent_pruefen(stand, "1.2.3.4", morgen,
                                            max_tag=99, max_ip_stunde=1)
    assert list(stand["tag"]) == ["2026-08-07"]


def test_zaehler_ueberleben_den_instanzwechsel(bucket):
    """Zwei Store-Objekte = zwei Cloud-Run-Instanzen. Der Deckel gilt trotzdem
    gemeinsam, sonst multipliziert sich das Kontingent mit der Instanzzahl."""
    eins = abo_store.GcsStore(bucket=bucket)
    zwei = abo_store.GcsStore(bucket=bucket)
    assert eins.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=2,
                                    max_ip_stunde=9) == ""
    assert zwei.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=2,
                                    max_ip_stunde=9) == ""
    assert zwei.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=2,
                                    max_ip_stunde=9) == abo_store.MELDUNG_TAG


def test_abgelehnte_vorschau_schreibt_nicht(bucket, store):
    store.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=1, max_ip_stunde=9)
    vorher = list(bucket.schreibvorgaenge)
    store.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=1, max_ip_stunde=9)
    assert bucket.schreibvorgaenge == vorher


def test_kontingent_liegt_neben_den_abos_und_faellt_ihnen_nicht_ins_objekt(store, bucket):
    store.abo_anlegen(abo())
    store.verbrauche_vorschau("1.2.3.4", jetzt=JETZT)
    assert sorted(bucket.objekte) == ["abos/abos.json", "abos/kontingent.json"]
    assert isinstance(bucket.lies_json("abos/abos.json"), list)


# --------------------------------------------------------------------------
# Lokaler Store und Auswahl
# --------------------------------------------------------------------------

def test_lokaler_store_schreibt_und_liest(tmp_path):
    s = abo_store.LokalerStore(tmp_path / "abos.json")
    s.abo_anlegen(abo())
    assert json.loads((tmp_path / "abos.json").read_text(encoding="utf-8"))
    assert [a["id"] for a in s.lade_abos()] == ["a1"]


def test_lokaler_store_bleibt_bei_kaputter_datei_nachsichtig(tmp_path):
    """Anders als in der Cloud: lokal ist der Bestand ein Wegwerf-Prototyp,
    und ein Redakteur soll weiterarbeiten können."""
    p = tmp_path / "abos.json"
    p.write_text("{kaputt", encoding="utf-8")
    assert abo_store.LokalerStore(p).lade_abos() == []


def test_lokales_kontingent_liegt_neben_der_abo_datei(tmp_path):
    s = abo_store.LokalerStore(tmp_path / "abos.json")
    assert s.verbrauche_vorschau("1.2.3.4", jetzt=JETZT, max_tag=1) == ""
    assert (tmp_path / "kontingent.json").exists()
    assert s.verbrauche_vorschau("1.2.3.4", jetzt=JETZT,
                                 max_tag=1) == abo_store.MELDUNG_TAG


def test_auswahl_per_env(monkeypatch, tmp_path):
    monkeypatch.delenv("ABO_STORE", raising=False)
    monkeypatch.setitem(abo_store.s3util._ENV, "ABO_STORE", "")
    assert isinstance(abo_store.aus_env(tmp_path / "a.json"),
                      abo_store.LokalerStore)
    monkeypatch.setenv("ABO_STORE", "gcs")
    assert isinstance(abo_store.aus_env(), abo_store.GcsStore)
    monkeypatch.setenv("ABO_STORE", "gsc")
    with pytest.raises(abo_store.SpeicherFehler):
        abo_store.aus_env()
