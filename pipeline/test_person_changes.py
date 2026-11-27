"""Tests für den Stammdaten-Diff des wöchentlichen Personen-Laufs (person_changes).

Der Diff ist der Auslöser 2 des Personen-Abos („Person beobachten", Plan C2):
Ändert sich an einer beobachteten Person etwas Strukturelles, soll der Abo-Dienst
mailen. Weil er auf 1.700 Profile losgeht, ist die teuerste Fehlklasse nicht ein
verpasstes Ereignis, sondern ein FALSCHES — jedes Phantom-Ereignis wird zu einer
Mail. Die Tests halten darum vor allem die Stillhalte-Regeln fest: Erstlauf,
unbekannter Alt-Stand und neu auftauchende Personen erzeugen NICHTS.
"""
import person_changes as PC


def profil(pid, name, stadt="Bersenbrück", fraktion="CDU", gremien=()):
    """Personenprofil in der Form, die s3personen.build_from_db liefert.

    Nur die Felder, auf die der Diff schaut; `gremien` ist eine Kurzform
    (gremium_id, name, rolle) für die Mitgliedschaften."""
    return {
        "canonical_id": pid,
        "name": name,
        "kommunen": [stadt],
        "mitgliedschaften": [
            {"gremium_id": gid, "gremium_name": gname, "rolle": rolle,
             "stadt": stadt, "fraktion": fraktion, "bis": None, "aktuell": True}
            for gid, gname, rolle in gremien
        ] or [
            {"gremium_id": f"{stadt}:rat", "gremium_name": "Rat", "rolle": "Mitglied",
             "stadt": stadt, "fraktion": fraktion, "bis": None, "aktuell": True}
        ],
    }


def test_fraktionswechsel_wird_gemeldet():
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="CDU")])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="SPD")])

    events = PC.diff(alt, neu)

    assert [e["typ"] for e in events] == ["fraktionswechsel"]
    e = events[0]
    assert e["person_id"] == "p-1"
    assert e["name"] == "Anja Probst"
    assert e["kommune"] == "Bersenbrück"
    assert (e["alt"], e["neu"]) == ("CDU", "SPD")
    assert "CDU" in e["text"] and "SPD" in e["text"]


def test_person_faellt_aus_dem_index_und_gilt_als_ausgeschieden():
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst"),
                                 profil("p-2", "Gerd Hoffmann")])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst")])

    events = PC.diff(alt, neu)

    assert [(e["typ"], e["person_id"]) for e in events] == [("ausgeschieden", "p-2")]
    assert events[0]["name"] == "Gerd Hoffmann"
    assert events[0]["kommune"] == "Bersenbrück"


def test_unveraenderter_stand_erzeugt_nichts():
    stand = PC.stand_aus_profilen([profil("p-1", "Anja Probst"),
                                   profil("p-2", "Gerd Hoffmann")])

    assert PC.diff(stand, dict(stand)) == []


def test_erstlauf_ohne_alt_stand_meldet_nichts():
    # Der allererste Lauf hat keinen Alt-Stand im Bucket. Ohne diese Regel
    # meldete er 1.700 Personen auf einmal -> eine Mail-Lawine an jedes Abo.
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst")])

    assert PC.diff(None, neu) == []
    assert PC.diff({}, neu) == []


def test_leerer_neuer_stand_meldet_nichts():
    # Ein leerer neuer Stand ist ein kaputter Lauf, kein Massen-Ausscheiden.
    # (Der Aufrufer schreibt bei ungesundem Lauf ohnehin nichts, s.
    # build_personen_all._run_healthy — hier die zweite Sicherung.)
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst")])

    assert PC.diff(alt, {}) == []
    assert PC.diff(alt, None) == []


def test_neu_hinzugekommene_person_erzeugt_keine_ereignisse():
    # Eine Person, die es vorher nicht gab, hat naturgemäß lauter „neue"
    # Gremien und eine „neue" Fraktion — das ist keine Änderung, sondern
    # Erstsichtung. Sonst spülte jede frisch erfasste Kommune Ereignisse hoch.
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst")])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst"),
                                 profil("p-9", "Neu Im Rat")])

    assert PC.diff(alt, neu) == []


def test_neues_gremium_wird_gemeldet():
    rat = ("bersenbrueck:1", "Rat", "Mitglied")
    bau = ("bersenbrueck:2", "Bauausschuss", "Mitglied")
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", gremien=[rat])])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst", gremien=[rat, bau])])

    events = PC.diff(alt, neu)

    assert [e["typ"] for e in events] == ["gremium_neu"]
    assert events[0]["gremium"] == "Bauausschuss"
    assert events[0]["kommune"] == "Bersenbrück"
    assert (events[0]["alt"], events[0]["neu"]) == (None, "Bauausschuss")


def test_beendetes_gremium_wird_gemeldet():
    rat = ("bersenbrueck:1", "Rat", "Mitglied")
    bau = ("bersenbrueck:2", "Bauausschuss", "Mitglied")
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", gremien=[rat, bau])])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst", gremien=[rat])])

    events = PC.diff(alt, neu)

    assert [e["typ"] for e in events] == ["gremium_beendet"]
    assert events[0]["gremium"] == "Bauausschuss"
    assert (events[0]["alt"], events[0]["neu"]) == ("Bauausschuss", None)


def test_abdatierte_mitgliedschaft_gilt_als_beendet():
    # Die Stammdaten löschen beendete Mitgliedschaften NICHT, sie setzen `bis`
    # (store.close_stale_mitgliedschaften). Zählte der Stand jede Zeile, bliebe
    # ein Austritt für immer unsichtbar.
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst")])
    ausgetreten = profil("p-1", "Anja Probst")
    ausgetreten["mitgliedschaften"][0].update({"bis": "2026-08-01", "aktuell": False})
    neu = PC.stand_aus_profilen([ausgetreten])

    assert [e["typ"] for e in PC.diff(alt, neu)] == ["gremium_beendet"]


def test_uebernommener_vorsitz_wird_gemeldet():
    alt = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann", gremien=[("b:2", "Bauausschuss", "Ausschussmitglied")])])
    neu = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann", gremien=[("b:2", "Bauausschuss", "Ausschussvorsitzender")])])

    events = PC.diff(alt, neu)

    assert [e["typ"] for e in events] == ["vorsitz"]
    assert events[0]["gremium"] == "Bauausschuss"
    assert (events[0]["alt"], events[0]["neu"]) == ("Mitglied", "Vorsitz")


def test_abgegebener_vorsitz_wird_gemeldet():
    alt = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann", gremien=[("b:2", "Bauausschuss", "Ausschussvorsitzender")])])
    neu = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann", gremien=[("b:2", "Bauausschuss", "Ausschussmitglied")])])

    events = PC.diff(alt, neu)

    assert [e["typ"] for e in events] == ["vorsitz"]
    assert (events[0]["alt"], events[0]["neu"]) == ("Vorsitz", "Mitglied")


def test_stellvertretender_vorsitz_ist_kein_vorsitz():
    # Gleiche Regel wie in gremien.json (s3gremien._is_vorsitz) — sonst meldete
    # jede Stellvertretung einen Vorsitz-Wechsel.
    alt = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann", gremien=[("b:2", "Bauausschuss", "Ausschussmitglied")])])
    neu = PC.stand_aus_profilen([profil(
        "p-1", "Gerd Hoffmann",
        gremien=[("b:2", "Bauausschuss", "Stellvertretender Ausschussvorsitzender")])])

    assert PC.diff(alt, neu) == []


def test_mehrere_rollen_im_selben_gremium_zaehlen_als_ein_gremium():
    # Der Primärschlüssel ist person+gremium+rolle: dieselbe Person kann im
    # selben Gremium zwei Zeilen haben. Das ist EIN Gremium, nicht zwei.
    p = profil("p-1", "Gerd Hoffmann",
               gremien=[("b:2", "Bauausschuss", "Ausschussmitglied"),
                        ("b:2", "Bauausschuss", "Ausschussvorsitzender")])
    stand = PC.stand_aus_profilen([p])

    assert list(stand["p-1"]["gremien"]) == ["b:2"]
    assert stand["p-1"]["gremien"]["b:2"]["vorsitz"] is True


def test_weggefallene_fraktion_ist_kein_wechsel():
    # Fraktion vorher da, jetzt leer: fast immer eine Lücke im Scrape, kein
    # Parteiaustritt. Ein Wechsel braucht beide Seiten.
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="CDU")])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion=None)])

    assert PC.diff(alt, neu) == []


def test_neue_kommune_ist_kein_fraktionswechsel():
    # Ein zusätzliches Mandat in einer zweiten Kommune bringt dort eine erste
    # Fraktion mit — das ist kein Wechsel in der alten Kommune.
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", stadt="Melle")])
    zweit = profil("p-1", "Anja Probst", stadt="Melle")
    zweit["kommunen"].append("Bersenbrück")
    zweit["mitgliedschaften"].append(
        {"gremium_id": "b:1", "gremium_name": "Rat", "rolle": "Mitglied",
         "stadt": "Bersenbrück", "fraktion": "SPD", "bis": None, "aktuell": True})
    neu = PC.stand_aus_profilen([zweit])

    assert [e["typ"] for e in PC.diff(alt, neu)] == ["gremium_neu"]


def test_ereignisse_kommen_in_stabiler_reihenfolge():
    # Die Datei wird jede Woche ersetzt und ist ein Artefakt: gleiche Eingabe,
    # gleiche Reihenfolge — sonst rauscht jeder Vergleich zweier Läufe.
    alt = PC.stand_aus_profilen([
        profil("p-2", "Gerd Hoffmann", gremien=[("b:1", "Rat", "Mitglied"),
                                                ("b:2", "Bauausschuss", "Mitglied")]),
        profil("p-1", "Anja Probst", fraktion="CDU"),
    ])
    neu = PC.stand_aus_profilen([
        profil("p-2", "Gerd Hoffmann", gremien=[("b:1", "Rat", "Mitglied")]),
        profil("p-1", "Anja Probst", fraktion="SPD"),
    ])

    assert [(e["person_id"], e["typ"]) for e in PC.diff(alt, neu)] == [
        ("p-1", "fraktionswechsel"), ("p-2", "gremium_beendet")]


def test_stand_aus_index_kennt_keine_gremien_und_schweigt_darueber():
    # Fallback für den allerersten Lauf: da liegt im Bucket nur der schlanke
    # personen-index.json (ohne Gremien). Unbekannt != leer -> aus ihm entstehen
    # nur Fraktions- und Ausscheide-Ereignisse, nie Gremien-Ereignisse.
    alt = PC.stand_aus_index([
        {"canonical_id": "p-1", "name": "Anja Probst", "kommunen": ["Bersenbrück"],
         "fraktion_je_kommune": {"Bersenbrück": "CDU"}},
        {"canonical_id": "p-2", "name": "Gerd Hoffmann", "kommunen": ["Melle"],
         "fraktion_je_kommune": {"Melle": "SPD"}},
    ])
    neu = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="SPD")])

    assert alt["p-1"]["gremien"] is None
    assert [(e["person_id"], e["typ"]) for e in PC.diff(alt, neu)] == [
        ("p-1", "fraktionswechsel"), ("p-2", "ausgeschieden")]


def test_stand_aus_index_faellt_auf_die_fraktionsliste_zurueck():
    # Ältere Index-Stände tragen `fraktion_je_kommune` noch nicht. Mit genau
    # einer Kommune und genau einer Fraktion ist die Zuordnung eindeutig.
    alt = PC.stand_aus_index([{"canonical_id": "p-1", "name": "Anja Probst",
                               "kommunen": ["Bersenbrück"], "fraktionen": ["CDU"]}])

    assert alt["p-1"]["fraktionen"] == {"Bersenbrück": "CDU"}


class FakeBucket:
    """Bucket-Doppel: hält Objekte als Bytes im Speicher (kein Netz)."""

    def __init__(self, objekte=None):
        self.objekte = dict(objekte or {})

    def get_blob(self, key):
        if key not in self.objekte:
            return None
        return FakeBlob(self, key)

    def blob(self, key):
        return FakeBlob(self, key)


class FakeBlob:
    def __init__(self, bucket, key):
        self.bucket, self.key = bucket, key
        self.cache_control = None
        self.generation = 1

    def download_as_bytes(self):
        return self.bucket.objekte[self.key]

    def upload_from_string(self, data, content_type=None, **kw):
        self.bucket.objekte[self.key] = data


def _json(bucket, key):
    import json
    return json.loads(bucket.objekte[key])


def test_publiziere_schreibt_ereignisse_und_den_neuen_stand(monkeypatch):
    import json
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="CDU")])
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    events = PC.publiziere([profil("p-1", "Anja Probst", fraktion="SPD")])

    assert [e["typ"] for e in events] == ["fraktionswechsel"]
    doc = _json(bucket, PC.AENDERUNGEN_KEY)
    assert doc["aenderungen"] == events
    assert doc["anzahl"] == 1
    assert doc["erzeugt"].endswith("Z")
    # Der frische Stand liegt für den nächsten Lauf bereit.
    assert _json(bucket, PC.STAND_KEY)["p-1"]["fraktionen"] == {"Bersenbrück": "SPD"}


def test_publiziere_faellt_ohne_stand_datei_auf_den_index_zurueck(monkeypatch):
    import json
    index = [{"canonical_id": "p-1", "name": "Anja Probst",
              "kommunen": ["Bersenbrück"], "fraktion_je_kommune": {"Bersenbrück": "CDU"}}]
    bucket = FakeBucket({"data/personen-index.json": json.dumps(index).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    events = PC.publiziere([profil("p-1", "Anja Probst", fraktion="SPD")])

    assert [e["typ"] for e in events] == ["fraktionswechsel"]


def test_publiziere_schreibt_beim_allerersten_lauf_eine_leere_liste(monkeypatch):
    # Weder Stand noch Index im Bucket: keine Ereignisse, aber die Datei muss
    # trotzdem entstehen — sonst liest der Abo-Dienst eine Woche lang den
    # Stand eines Laufs, den es nie gab.
    bucket = FakeBucket()
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    assert PC.publiziere([profil("p-1", "Anja Probst")]) == []
    assert _json(bucket, PC.AENDERUNGEN_KEY)["aenderungen"] == []
    assert PC.STAND_KEY in bucket.objekte


# --- Verdrahtung im wöchentlichen Lauf (build_personen_all.run) ---------------

def _wochenlauf(monkeypatch, kaputte_slugs=()):
    """Baut den Wochenlauf ohne Netz/DB nach und protokolliert die Schreibschritte."""
    import build_personen_all as PA
    import build_personen_index as BPI
    import gremien_besetzung
    import healthcheck
    import mitgliedschafts_historie as mh
    import s3personen
    import s3util
    import scrape_stammdaten
    import store

    schritte = []

    def scrape(slug):
        if slug in kaputte_slugs:
            raise RuntimeError(f"RIS {slug} zuckt")

    monkeypatch.setattr(scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(store, "connect", lambda *a, **k: None)
    monkeypatch.setattr(store, "init_db", lambda conn: None)
    monkeypatch.setattr(store, "load_person_registry", lambda conn: {})
    monkeypatch.setattr(store, "save_canonical_ids", lambda conn, reg: None)
    monkeypatch.setattr(BPI, "_load_overrides", lambda: {})
    monkeypatch.setattr(BPI, "_write_local", lambda out, res: None)
    monkeypatch.setattr(s3personen, "build_from_db", lambda *a, **k: {
        "registry": {}, "index": [], "profiles": [profil("p-1", "Anja Probst")]})
    monkeypatch.setattr(scrape_stammdaten, "refresh_index_to_s3",
                        lambda ok: schritte.append("gremien"))
    monkeypatch.setattr(BPI, "_write_s3", lambda res: schritte.append("index"))
    monkeypatch.setattr(healthcheck, "ping_success", lambda name, body=None: schritte.append("ping"))
    monkeypatch.setattr(healthcheck, "ping_fail", lambda name, text: schritte.append("ping_fail"))
    monkeypatch.setattr(PA, "WIEDERHOLUNG_PAUSE", 0)
    # Kein Stand der ausgefallenen Kommune, aber live Bestand: wie bisher kein Write.
    monkeypatch.setattr(s3util, "get_json", lambda s3, key, default=None: {"melle": [{}]})
    monkeypatch.setattr(PA.stand, "lade", lambda s3, slug: None)
    monkeypatch.setattr(PA.stand, "exportiere", lambda conn, slug, run_ts: {"slug": slug})
    monkeypatch.setattr(PA.stand, "schreibe", lambda s3, doc: schritte.append("stand"))
    monkeypatch.setattr(PC, "publiziere", lambda profiles, **kw: schritte.append("diff") or [])
    # Die Mitgliedschafts-Historie haengt in derselben Kette: ohne Doppel ginge
    # der Lauf hier ans Netz. Der Schnappschuss kommt aus der DB, die es hier
    # nicht gibt -> leeres Geruest.
    monkeypatch.setattr(s3util, "get_client", lambda: object())
    monkeypatch.setattr(mh, "lauf_snapshot", lambda conn, slugs, run_ts: {
        "run_ts": run_ts, "slugs": {s: {"gremien": {}, "zeilen": []} for s in slugs}})
    monkeypatch.setattr(mh, "lade", lambda s3: mh.leer())
    monkeypatch.setattr(mh, "pruefe_leerlauf", lambda alt, snap: [])
    monkeypatch.setattr(mh, "merge_nach_gcs",
                        lambda s3, snap, run_ts: schritte.append("historie") or {})
    monkeypatch.setattr(gremien_besetzung, "schreibe",
                        lambda s3, stand, slugs: schritte.append("besetzung"))
    import raete
    monkeypatch.setattr(raete, "baue", lambda conn, slugs, profile, *a, **k: {})
    monkeypatch.setattr(raete, "schreibe", lambda s3, neu, slugs, *a, **k: schritte.append("raete"))

    # conn.commit()/close() laufen auf dem None-Doppel ins Leere -> kleiner Stub.
    class Conn:
        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(store, "connect", lambda *a, **k: Conn())
    return PA, schritte


def test_wochenlauf_bildet_den_diff_vor_dem_index_schreiben(monkeypatch):
    # Reihenfolge ist tragend: der Notbehelf-Alt-Stand kommt aus dem alten
    # personen-index.json. Wird der zuerst überschrieben, ist der Diff leer.
    PA, schritte = _wochenlauf(monkeypatch)

    PA.run(["bersenbrueck"], to_s3=True)

    assert schritte.index("diff") < schritte.index("index")
    # Die Historie steht vor ihrer Ableitung (die Besetzung ist eine reine
    # Funktion des gerade gemergten Stands), der Ping am Ende.
    # raete.json NACH dem Index (Mandatsträger-Seite, 2026-10-07).
    assert schritte == ["diff", "historie", "besetzung", "gremien", "index", "raete",
                        "stand", "ping"]


def test_wochenlauf_meldet_ein_kaputtes_journal_per_fail_ping(monkeypatch):
    """Das Journal hält die Stammdaten nicht auf, bleibt aber nicht still."""
    PA, schritte = _wochenlauf(monkeypatch)

    def publiziere(profiles, **kw):
        schritte.append("diff")
        PC.LETZTER_JOURNAL_FEHLER = "data/personen-journal.json: kaputt"
        return []
    monkeypatch.setattr(PC, "publiziere", publiziere)

    PA.run(["bersenbrueck"], to_s3=True)

    assert "index" in schritte and "raete" in schritte
    assert schritte[-1] == "ping_fail"


def test_wochenlauf_meldet_einen_gescheiterten_raete_write(monkeypatch):
    import raete
    PA, schritte = _wochenlauf(monkeypatch)

    def kaputt(*a, **k):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(raete, "schreibe", kaputt)

    PA.run(["bersenbrueck"], to_s3=True)

    assert "index" in schritte
    assert schritte[-1] == "ping_fail"


def test_wochenlauf_schreibt_bei_ungesundem_lauf_keine_aenderungen(monkeypatch):
    # Ein ausgefallener Slug heißt: der Voll-Rebuild ist lückenhaft. Ein Diff
    # daraus meldete die Personen der fehlenden Kommune reihenweise als
    # ausgeschieden — genau die Mail-Lawine, die _run_healthy verhindert.
    PA, schritte = _wochenlauf(monkeypatch, kaputte_slugs={"melle"})

    PA.run(["bersenbrueck", "melle"], to_s3=True)

    assert schritte == ["stand", "ping_fail"]


def test_lokaler_lauf_schreibt_keine_aenderungen(monkeypatch):
    PA, schritte = _wochenlauf(monkeypatch)

    PA.run(["bersenbrueck"], to_s3=False)

    assert schritte == []


def test_publiziere_ohne_meldung_schreibt_nur_den_stand(monkeypatch):
    # Nach einem Parser-Fix (etwa: jede historische Rolle galt als
    # laufend) wäre der Diff ein Artefakt des Fixes, keine Änderung im
    # Rat. `melden=False` legt den neuen Stand ab und meldet nichts.
    import json
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst", fraktion="CDU")])
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    assert PC.publiziere([profil("p-1", "Anja Probst", fraktion="SPD")], melden=False) == []
    assert _json(bucket, PC.AENDERUNGEN_KEY)["aenderungen"] == []
    assert _json(bucket, PC.STAND_KEY)["p-1"]["fraktionen"] == {"Bersenbrück": "SPD"}


def test_eine_bewusst_ausgelassene_kommune_meldet_niemanden_als_ausgeschieden(monkeypatch):
    # PERSONEN_OHNE nimmt eine Kommune mit Bestand heraus (nach acht Wochen
    # Ausfall). Ihre Personen fehlen im neuen Stand, das ist eine Entscheidung,
    # kein Ausscheiden; eine Mail „nicht mehr geführt" wäre falsch.
    import json
    alt = PC.stand_aus_profilen([profil("p-1", "Anja Probst"),
                                 profil("p-2", "Tom Hartwig", stadt="Stadt Birkenhain")])
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    events = PC.publiziere([profil("p-1", "Anja Probst", fraktion="SPD")],
                           ohne_kommunen={"Stadt Birkenhain"})
    assert [e["typ"] for e in events] == ["fraktionswechsel"]


def test_eine_ausgelassene_kommune_meldet_auch_keinen_gremien_austritt(monkeypatch):
    # Wer in zwei Kommunen sitzt, bleibt im Stand; seine Gremien der
    # ausgelassenen Kommune fehlen trotzdem, und das ist kein Austritt.
    import json
    zwei = profil("p-1", "Anja Probst", gremien=[("bers:rat", "Rat", "Mitglied")])
    zwei["kommunen"].append("Stadt Birkenhain")
    zwei["mitgliedschaften"].append({"gremium_id": "torn:rat", "gremium_name": "Ratsversammlung",
                                     "rolle": "Mitglied", "stadt": "Stadt Birkenhain",
                                     "fraktion": "CDU", "bis": None, "aktuell": True})
    alt = PC.stand_aus_profilen([zwei])
    bucket = FakeBucket({PC.STAND_KEY: json.dumps(alt).encode("utf-8")})
    monkeypatch.setattr(PC.s3util, "get_client", lambda: bucket)

    neu = profil("p-1", "Anja Probst", gremien=[("bers:rat", "Rat", "Mitglied")])
    assert PC.publiziere([neu], ohne_kommunen={"Stadt Birkenhain"}) == []
