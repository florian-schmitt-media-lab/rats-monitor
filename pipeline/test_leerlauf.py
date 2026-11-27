"""Leerlauf-Wächter: erkennt eine Kommune, deren Vorlagen-Listing dauerhaft leer ist.

Die Schwellen sind bewusst großzügig (Sommerpause!), deshalb prüfen diese Tests vor
allem, dass NICHT alarmiert wird — die stillen Monate sind der Normalfall.
"""
import datetime as dt

import leerlauf


def _t(tag, stunde=12):
    return dt.datetime(2026, 1, 1, stunde, tzinfo=dt.timezone.utc) + dt.timedelta(days=tag)


def test_erstes_leeres_listing_startet_nur_die_phase():
    aktion, eintrag = leerlauf.entscheide(None, slug="melle", leer=True, jetzt=_t(0))
    assert aktion == "neustart"
    assert eintrag["leer_seit"] == _t(0).isoformat()


def test_gefuelltes_listing_beendet_die_leerphase():
    _, eintrag = leerlauf.entscheide(None, slug="melle", leer=True, jetzt=_t(0))
    aktion, eintrag = leerlauf.entscheide(eintrag, slug="melle", leer=False, jetzt=_t(1))
    assert aktion == "gefuellt"
    assert not eintrag.get("leer_seit")


def test_laufende_leerphase_behaelt_ihren_beginn():
    _, eintrag = leerlauf.entscheide(None, slug="melle", leer=True, jetzt=_t(0))
    aktion, eintrag = leerlauf.entscheide(eintrag, slug="melle", leer=True, jetzt=_t(1))
    assert aktion == "laeuft"
    assert eintrag["leer_seit"] == _t(0).isoformat()


def _still(slug, tage, eintrag=None):
    """Simuliert `tage` Tage taeglicher Laeufe mit leerem Listing (Tag 0 = Beginn)."""
    aktionen = []
    for tag in range(tage + 1):
        aktion, eintrag = leerlauf.entscheide(eintrag, slug=slug, leer=True, jetzt=_t(tag))
        aktionen.append(aktion)
    return aktionen, eintrag


def test_alarm_erst_nach_der_kommunen_schwelle():
    """Melle liefert historisch lückenlos (längste gemessene Leerphase: 0 Tage) und
    hat damit die Mindestschwelle von 45 Tagen."""
    aktionen, _ = _still("melle", 45)
    assert aktionen[44] == "laeuft"
    assert aktionen[45] == "alarm"


def test_sommerpause_einer_stillen_kommune_alarmiert_nicht():
    """Beispielwald hatte 2026 eine gemessene Leerphase von 54 Tagen — die darf
    NIE eine Mail auslösen (Schwelle 108)."""
    aktionen, _ = _still("beispielwald", 107)
    assert set(aktionen) == {"neustart", "laeuft"}


def test_betriebspause_zaehlt_nicht_als_stille():
    """Nach 60 Tagen ohne Lauf (Job pausiert, Backfill, lokaler Teillauf) darf der
    erste Lauf nicht sofort mailen — die Kalenderzeit war schlicht unbeobachtet."""
    _, eintrag = leerlauf.entscheide(None, slug="melle", leer=True, jetzt=_t(0))
    aktion, eintrag = leerlauf.entscheide(eintrag, slug="melle", leer=True, jetzt=_t(60))
    assert aktion == "neustart"
    assert eintrag["leer_seit"] == _t(60).isoformat()


def test_ueberstandene_stille_macht_die_schwelle_weiter():
    """Wird eine Kommune 40 Tage still und meldet sich dann von allein zurück, war
    die Stille nachweislich echt. Beim nächsten Mal darf 40 Tage nicht mehr knapp
    unter der Schwelle liegen — die Schwelle wächst auf 2 x 40 = 80 Tage."""
    _, eintrag = _still("melle", 40)
    _, eintrag = leerlauf.entscheide(eintrag, slug="melle", leer=False, jetzt=_t(41))
    assert eintrag["gelernt"] == 40
    aktionen, _ = _still("melle", 45, eintrag=dict(eintrag, zuletzt_gesehen=None))
    assert "alarm" not in aktionen


def test_zu_stille_kommune_wird_gar_nicht_mehr_ueberwacht():
    """Wer regelmäßig über fünf Monate nichts veröffentlicht, gibt kein brauchbares
    Signal her. Dann lieber gar nicht überwachen als einen Fehlalarm riskieren."""
    assert leerlauf.schwelle("melle", gelernt=80) is None
    aktionen, _ = _still("melle", 200, eintrag={"gelernt": 80})
    assert "alarm" not in aktionen
    assert "unueberwacht" in aktionen


def test_alarm_meldet_hoechstens_einmal_pro_tag():
    """Der stündliche Lauf darf nicht elf Mails am Tag schicken."""
    aktionen, eintrag = _still("melle", 45)
    assert aktionen[45] == "alarm"
    aktion, eintrag = leerlauf.entscheide(dict(eintrag, zuletzt_gemeldet="2026-02-15"),
                                          slug="melle", leer=True, jetzt=_t(45, stunde=17))
    assert aktion == "gedrosselt"


def test_auswerten_sammelt_nur_die_faelligen_kommunen():
    stand = {}
    for tag in range(46):
        alarme, stand = leerlauf.auswerten(stand, {"melle": 0, "oparla": 12}, jetzt=_t(tag))
    assert [a["slug"] for a in alarme] == ["melle"]
    assert alarme[0]["tage"] == 45
    assert alarme[0]["schwelle"] == 45
    assert stand["oparla"]["zuletzt_gefuellt"] == _t(45).isoformat()


# ---------------------------------------------------------------------------
# melden — Integration (GCS-Stand + Versand gemonkeypatcht, Zeit injiziert)
# ---------------------------------------------------------------------------
class _Fake:
    def __init__(self):
        self.stand, self.mails = {}, []

    def install(self, monkeypatch):
        monkeypatch.setattr(leerlauf, "_lade_stand", lambda s3=None: dict(self.stand))
        monkeypatch.setattr(leerlauf, "_speichere_stand",
                            lambda mutator, s3=None: self.stand.update(mutator(dict(self.stand))))
        monkeypatch.setattr(leerlauf, "_send",
                            lambda to, subject, html, text: self.mails.append((subject, text)) or True)


def test_melden_schickt_erst_nach_der_schwelle_genau_eine_mail(monkeypatch):
    f = _Fake(); f.install(monkeypatch)
    for tag in range(46):
        leerlauf.melden({"melle": 0, "oparla": 3}, jetzt=_t(tag))
    assert len(f.mails) == 1
    betreff, text = f.mails[0]
    assert "Melle" in betreff or "melle" in betreff
    assert "45" in text
    assert "oparla" not in text


def test_melden_schweigt_ohne_beobachtungen(monkeypatch):
    f = _Fake(); f.install(monkeypatch)
    leerlauf.melden({}, jetzt=_t(0))
    assert f.mails == []
    assert f.stand == {}


def test_gescheiterter_versand_wird_wiederholt(monkeypatch):
    """Eine an Resend gescheiterte Mail darf nicht als 'heute schon gemeldet' gelten."""
    f = _Fake(); f.install(monkeypatch)
    monkeypatch.setattr(leerlauf, "_send", lambda *a: False)
    for tag in range(46):
        leerlauf.melden({"melle": 0}, jetzt=_t(tag))
    assert not f.stand["melle"].get("zuletzt_gemeldet")
    monkeypatch.setattr(leerlauf, "_send",
                        lambda to, subject, html, text: f.mails.append((subject, text)) or True)
    leerlauf.melden({"melle": 0}, jetzt=_t(46))
    assert len(f.mails) == 1


# ---------------------------------------------------------------------------
# Verdrahtung in den stündlichen Lauf
# ---------------------------------------------------------------------------
def test_vorlagen_pass_meldet_die_listing_laenge_nicht_die_neuzugaenge(monkeypatch):
    """'40 Vorlagen im Fenster, davon 0 neu' ist gesund und muss als 40 ankommen —
    sonst schlüge der Wächter in jeder ruhigen Woche an."""
    import scrape_incremental as SI

    zeilen = {f"v{i}": {"source_id": f"v{i}", "vorlagennummer": f"VO/{i}",
                        "freigabedatum": "2026-08-01", "betreff": "x"} for i in range(40)}

    class _FakeAdapter:
        @staticmethod
        def list_vorlagen(session, cfg, start):
            return zeilen

    monkeypatch.setattr(SI, "make_session", lambda: object())
    monkeypatch.setattr(SI, "_fail_if_gate_blocked", lambda *a: None)
    monkeypatch.setattr(SI.s3util, "object_exists", lambda s3, key: True)   # alles schon da
    monkeypatch.setattr(leerlauf, "_BEOBACHTET", {})
    monkeypatch.setattr(leerlauf, "_STADT", {})

    neu, _, _ = SI.html_vorlagen_incremental({"slug": "melle", "stadt": "Melle"},
                                             object(), None, _t(0).date(), _FakeAdapter)
    assert neu == 0
    assert leerlauf._BEOBACHTET == {"melle": 40}
    assert leerlauf._STADT == {"melle": "Melle"}


def test_leeres_listing_kommt_als_null_an(monkeypatch):
    import scrape_incremental as SI

    class _FakeAdapter:
        @staticmethod
        def list_vorlagen(session, cfg, start):
            return {}

    monkeypatch.setattr(SI, "make_session", lambda: object())
    monkeypatch.setattr(SI, "_fail_if_gate_blocked", lambda *a: None)
    monkeypatch.setattr(leerlauf, "_BEOBACHTET", {})
    monkeypatch.setattr(leerlauf, "_STADT", {})

    SI.html_vorlagen_incremental({"slug": "melle", "stadt": "Melle"},
                                 object(), None, _t(0).date(), _FakeAdapter)
    assert leerlauf._BEOBACHTET == {"melle": 0}


# ---------------------------------------------------------------------------
# Fehlalarm-Schutz: die gemessene Wirklichkeit darf NIE mailen
# ---------------------------------------------------------------------------
def test_keine_gemessene_leerphase_loest_aus():
    """Replay: jede Kommune wird genau so lange still, wie sie es zwischen
    2025-06 und 2026-08 tatsächlich war (inkl. der laufenden Sommerpause 2026).
    Keine einzige darf eine Mail auslösen — sonst ist die Schwelle zu eng."""
    for slug, gemessen in leerlauf.MESSUNG_2026_08.items():
        aktionen, _ = _still(slug, gemessen)
        assert "alarm" not in aktionen, f"{slug} würde bei {gemessen} Tagen alarmieren"


def test_jede_schwelle_haelt_den_doppelten_messwert_aus():
    """Sicherheitsabstand: eine Sommerpause dürfte doppelt so lang ausfallen wie
    die längste je gemessene, bevor der Wächter überhaupt piept."""
    for slug, gemessen in leerlauf.MESSUNG_2026_08.items():
        grenze = leerlauf.schwelle(slug)
        assert grenze is None or grenze >= 2 * gemessen, slug
        assert grenze is None or grenze >= leerlauf.SCHWELLE_MIN, slug


def test_messen_bestimmt_die_laengste_leere_fensterlage():
    """Zwei Vorlagen im Abstand von 100 Tagen. Das Fenster [tag-30, tag] ist an
    beiden Enden einschließend (wie `freigabedatum >= start` im Adapter), deckt also
    31 Tage ab -> 100 - 31 = 69 Tage, an denen es durchgehend leer bleibt."""
    index = [{"slug": "x", "freigabedatum": "2026-01-01"},
             {"slug": "x", "freigabedatum": "2026-04-11"}]
    assert leerlauf.messen(index, heute=dt.date(2026, 4, 11))["x"] == 69


# ---------------------------------------------------------------------------
# Neue Kommunen: sicherer Default und ein Anlass, die Tabelle nachzuziehen
# ---------------------------------------------------------------------------
def test_neue_kommune_laeuft_auf_der_lockersten_schwelle():
    """Ohne Messung gibt es keine Erfahrung — also die weiteste Schwelle, nicht die
    engste. Eine frisch eingebaute Kommune darf niemals als Erstes einen Fehlalarm
    produzieren."""
    assert "vechta" not in leerlauf.MESSUNG_2026_08
    assert leerlauf.schwelle("vechta") == leerlauf.SCHWELLE_MAX
    aktionen, _ = _still("vechta", leerlauf.SCHWELLE_MAX - 1)
    assert "alarm" not in aktionen


def test_pruefe_meldet_nur_kommunen_mit_genug_historie():
    """Eine Kommune mit drei Monaten Bestand hat ihre längste Leerphase noch gar
    nicht gezeigt — sie gehört noch NICHT in die Tabelle, sonst wird die Schwelle
    aus einem zu kurzen Ausschnitt zu eng abgeleitet."""
    heute = dt.date(2026, 8, 24)
    jung = [{"slug": "jung", "freigabedatum": "2026-06-01"},
            {"slug": "jung", "freigabedatum": "2026-08-20"}]
    reif = [{"slug": "reif", "freigabedatum": f"2025-{m:02d}-01"} for m in range(1, 13)]
    reif += [{"slug": "reif", "freigabedatum": "2026-08-20"}]
    bericht = leerlauf.pruefe(jung + reif, heute=heute)
    assert [e["slug"] for e in bericht["jung"]] == ["jung"]
    assert [e["slug"] for e in bericht["reif"]] == ["reif"]


def test_lauf_weist_auf_kommunen_ohne_messung_hin(monkeypatch, capsys):
    """Der Hinweis steht im Job-Log, wo er beim Einbau einer neuen Kommune auffällt."""
    f = _Fake(); f.install(monkeypatch)
    leerlauf.melden({"vechta": 7, "melle": 12}, jetzt=_t(0))
    ausgabe = capsys.readouterr().out
    assert "vechta" in ausgabe
    assert "melle" not in ausgabe


# ---------------------------------------------------------------------------
# Parallele Läufe (Stundenlauf in drei Gruppen, seit 2026-09-23)
# ---------------------------------------------------------------------------
def test_der_stand_einer_parallelen_gruppe_geht_nicht_verloren(monkeypatch):
    """Gruppe A schreibt `lkos` zwischen unserem Lesen und Schreiben. Ohne CAS
    überschrieb der zweite Schreiber das ganze Dict, und `leer_seit`, gelernte
    Schwellen und die Tages-Drossel der anderen Gruppe waren still weg."""
    import json
    from fake_gcs import FakeBucket
    import s3util
    monkeypatch.setattr(s3util.time, "sleep", lambda *_: None)
    fremd = {"lkos": {"leer_seit": "2026-09-01T08:00:00+02:00"}}
    bucket = FakeBucket({leerlauf.STAND_KEY: json.dumps({})})
    einmal = [True]

    def stoere():
        if einmal:
            einmal.pop()
            bucket.setze(leerlauf.STAND_KEY, fremd)

    bucket.vor_put = stoere
    leerlauf.melden({"melle": 3}, s3=bucket, jetzt=_t(0))
    stand = bucket.json(leerlauf.STAND_KEY)
    assert stand["lkos"] == fremd["lkos"]
    assert "melle" in stand
