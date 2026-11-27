"""Das Nutzungs-Protokoll des Themen-Abo-Dienstes.

Geprüft wird, was sonst still schiefgeht: dass die Ereignisse überhaupt im
Bucket landen (und zwar unter dem Prefix, für den der Dienst-SA als einziges
Schreibrecht hat), dass ein Protokollfehler nie die Vorschau des Nutzers
mitreißt, und dass wieder herauskommt, was hineinging.

Kein Netz: gegen einen Fake-Bucket, der die hier relevante GCS-Semantik
nachbildet (Objekt anlegen, Prefix auflisten, herunterladen).
"""

import datetime
import json

import abo_protokoll
import analytics_pseudonym


UTC = datetime.timezone.utc
JETZT = datetime.datetime(2026, 8, 7, 9, 15, 30, tzinfo=UTC)


class FakeBlob:
    def __init__(self, bucket, key):
        self._bucket = bucket
        self.name = key
        self.cache_control = None

    def download_as_bytes(self):
        return self._bucket.objekte[self.name]

    def upload_from_string(self, data, content_type=None, **kw):
        if self._bucket.beim_schreiben:
            self._bucket.beim_schreiben(self.name)
        self._bucket.objekte[self.name] = (
            data if isinstance(data, bytes) else data.encode("utf-8"))


class FakeBucket:
    def __init__(self):
        self.objekte = {}
        self.beim_schreiben = None

    def blob(self, key):
        return FakeBlob(self, key)

    def get_blob(self, key):
        return FakeBlob(self, key) if key in self.objekte else None

    def list_blobs(self, prefix=None):
        return [FakeBlob(self, k) for k in sorted(self.objekte)
                if not prefix or k.startswith(prefix)]


def test_vorschau_landet_als_eigenes_objekt_unter_abos_protokoll():
    """Der Dienst-SA darf im privaten Bucket NUR unterhalb von `abos/`
    schreiben (bedingte IAM-Bindung). Ein anderer Ablageort heißt: kein
    Schreibrecht, und das Protokoll bliebe für immer leer."""
    bucket = FakeBucket()
    protokoll = abo_protokoll.GcsProtokoll(bucket=bucket)

    protokoll.schreibe(abo_protokoll.eintrag(
        "vorschau", jetzt=JETZT, satz="Freibad Fürstenau",
        treffer=[{"titel": "Sanierung Freibad"}]))

    keys = list(bucket.objekte)
    assert len(keys) == 1
    assert keys[0].startswith("abos/protokoll/2026-08-07/")
    daten = json.loads(bucket.objekte[keys[0]])
    assert daten["art"] == "vorschau"
    assert daten["satz"] == "Freibad Fürstenau"
    assert daten["treffer"] == [{"titel": "Sanierung Freibad"}]


def test_zeit_und_schluessel_haben_dasselbe_format_wie_der_frontend_schreiber():
    """Zweiter Schreiber im selben Ordner ist `lib/protokoll/store.ts` (JS kennt
    nur die Z-Form). Zwei Schreibweisen hießen zwei Schlüssel-Formate, die sich
    nicht mehr sauber gegeneinander sortieren lassen — und ein `+` mitten im
    Objektnamen."""
    e = abo_protokoll.eintrag("vorschau", jetzt=JETZT, satz="egal")

    assert e["zeit"] == "2026-08-07T09:15:30Z"
    assert abo_protokoll.schluessel(e) == (
        f"abos/protokoll/2026-08-07/20260807T091530Z-{e['id']}.json")


def test_schreibfehler_reisst_den_request_nicht_mit():
    """Fail-open: Der Nutzer hat 40-90 s auf seine Vorschau gewartet — sie ihm
    wegen eines GCS-Schluckaufs als Fehler zu zeigen, wäre schlimmer als eine
    Lücke im Protokoll."""
    bucket = FakeBucket()

    def kaputt(_key):
        raise RuntimeError("403 kein Schreibrecht")

    bucket.beim_schreiben = kaputt
    protokoll = abo_protokoll.GcsProtokoll(bucket=bucket)

    protokoll.sicher_schreibe("vorschau", satz="egal")  # darf nicht werfen

    assert bucket.objekte == {}


def test_eintraege_eines_tages_sortieren_sich_chronologisch_ueber_den_schluessel():
    """Die Statistik-Seite listet ein Prefix und will nicht erst alle Inhalte
    herunterladen müssen, um sie in eine Reihenfolge zu bringen."""
    frueh = abo_protokoll.eintrag("vorschau", jetzt=JETZT, satz="erste")
    spaet = abo_protokoll.eintrag(
        "vorschau", jetzt=JETZT + datetime.timedelta(hours=2), satz="zweite")

    assert abo_protokoll.schluessel(frueh) < abo_protokoll.schluessel(spaet)


def test_uebergrosse_eingabe_wird_gekuerzt_statt_das_protokoll_zu_sprengen():
    bucket = FakeBucket()
    protokoll = abo_protokoll.GcsProtokoll(bucket=bucket)

    protokoll.sicher_schreibe("vorschau", satz="x" * 50_000,
                              treffer=[{"i": i} for i in range(500)])

    daten = json.loads(list(bucket.objekte.values())[0])
    assert len(daten["satz"]) < 3000
    assert len(daten["treffer"]) == abo_protokoll.MAX_TREFFER


# ---------------------------------------------------------------------------
# Pseudonyme statt Adressen (SPEC §6.3)
# ---------------------------------------------------------------------------
SECRET = "test-secret"


def test_die_adresse_wird_zum_pseudonym(monkeypatch):
    """Ein Eintrag beantwortet „eine Person zehnmal oder zehn Personen je
    einmal" — dafür genügt eine stabile Kennung. Die Adresse selbst braucht
    das Protokoll nicht, und was nicht dasteht, kann auch nicht auffallen."""
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", SECRET)

    e = abo_protokoll.eintrag("vorschau", jetzt=JETZT, satz="egal",
                              email="A.Muster@redaktion.example")

    assert "email" not in e
    assert e["pseudonym"] == analytics_pseudonym.pseudonym("a.muster@redaktion.example",
                                                           SECRET)
    assert "muster" not in json.dumps(e).lower()


def test_ohne_secret_steht_null_statt_der_adresse(monkeypatch):
    """Fail-open, aber NIE mit Klartext als Rückfall: eine fehlende Env-Var
    darf nicht ausgerechnet dann Adressen schreiben, wenn die Konfiguration
    schiefliegt."""
    monkeypatch.delenv("ANALYTICS_PSEUDONYM_SECRET", raising=False)
    bucket = FakeBucket()
    protokoll = abo_protokoll.GcsProtokoll(bucket=bucket)

    protokoll.sicher_schreibe("abo_angelegt", email="a.muster@redaktion.example")

    roh = list(bucket.objekte.values())[0].decode("utf-8")
    assert json.loads(roh)["pseudonym"] is None
    assert "muster" not in roh.lower()
    assert "redaktion.example" not in roh.lower()


def test_besucher_kennung_entfaellt(monkeypatch):
    """Die Verkettung Vorschau → angelegtes Abo leistet jetzt das Pseudonym:
    seit dem Login-Zwang liegt die Adresse in jedem Schritt vor, anders als zur
    Beta-Zeit, als die Vorschau noch ohne Anmeldung lief."""
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", SECRET)

    e = abo_protokoll.eintrag("vorschau", jetzt=JETZT, satz="egal",
                              email="a@redaktion.example", besucher="b-12345")

    assert "besucher" not in e
    assert "b-12345" not in json.dumps(e)


def test_ohne_adresse_bleibt_das_pseudonym_leer(monkeypatch):
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", SECRET)

    e = abo_protokoll.eintrag("vorschau", jetzt=JETZT, satz="egal", email="")

    assert e["pseudonym"] is None
