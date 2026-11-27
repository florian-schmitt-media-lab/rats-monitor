"""Ping-Wächter: meldet Pässe, die pingen wollen, aber keine Ping-URL haben.

Der Anlass steht in docs/alarme.md: `hc.ping_success("beschluss_status")` stand
seit dem Einbau des Passes im Code, die Env-Var am Job fehlte — und ohne sie
überspringt `ping_success` den Ping WORTLOS. Der Pass sah im Code überwacht aus
und war es nicht; aufgefallen ist das erst Wochen später beim Doku-Lesen. Diese
Tests halten fest, dass so eine Lücke sich künftig selbst meldet.

Das Schweigen bei fehlender Var ist dabei kein Bug, sondern gewollt (lokale
Läufe dürfen einen kaputten Cloud-Job nicht maskieren, s. `healthcheck.py`).
Der Wächter dreht es nicht um, er macht es nur sichtbar — und zwar genau dort,
wo die Vars hingehören: im Cloud-Lauf.
"""
import datetime as dt
import re

import pingwache as pw


def _t(stunde=12, tag=1):
    return dt.datetime(2026, 9, tag, stunde, tzinfo=dt.timezone.utc)


# --- Welche Namen haben keine Ping-URL? -------------------------------------

def test_ein_name_ohne_env_var_fehlt():
    assert pw.fehlende(["markup"], env={}) == ["markup"]


def test_ein_name_mit_ping_url_fehlt_nicht():
    assert pw.fehlende(["markup"], env={"HC_PING_MARKUP": "https://hc/x"}) == []


def test_eine_leere_env_var_zaehlt_als_fehlend():
    # `ping_success` strippt und prüft auf Wahrheit: eine leere Var ist exakt so
    # stumm wie eine fehlende, also muss sie hier auch so zählen.
    assert pw.fehlende(["markup"], env={"HC_PING_MARKUP": "   "}) == ["markup"]


def test_der_slug_wird_fuer_die_env_var_grossgeschrieben():
    assert pw.fehlende(["oparla"], env={"HC_PING_OPARLA": "https://hc/x"}) == []


def test_das_ergebnis_ist_sortiert_und_doppelte_zaehlen_einmal():
    assert pw.fehlende(["markup", "ocr", "markup"], env={}) == ["markup", "ocr"]


# --- Drossel: eine Mail je Lücke, nicht je Lauf -----------------------------

def test_ohne_luecke_bleibt_es_ruhig():
    aktion, neu = pw.entscheide({}, fehlend=[], jetzt=_t())
    assert aktion == "ruhig"
    assert "gemeldet" not in neu


def test_die_erste_luecke_alarmiert():
    aktion, neu = pw.entscheide({}, fehlend=["beschluss_status"], jetzt=_t())
    assert aktion == "alarm"
    assert neu["gemeldet"] == ["beschluss_status"]


def test_dieselbe_luecke_alarmiert_kein_zweites_mal():
    # Die Lücke ändert sich nur beim Deployen, nicht stündlich. Eine Mail pro
    # Lauf wäre 11 Mails am Tag und damit nach zwei Tagen ein Filter.
    stand = {"gemeldet": ["beschluss_status"]}
    aktion, _ = pw.entscheide(stand, fehlend=["beschluss_status"], jetzt=_t())
    assert aktion == "gemeldet"


def test_eine_zusaetzliche_luecke_alarmiert_erneut():
    stand = {"gemeldet": ["beschluss_status"]}
    aktion, neu = pw.entscheide(stand, fehlend=["beschluss_status", "markup"],
                                jetzt=_t())
    assert aktion == "alarm"
    assert neu["gemeldet"] == ["beschluss_status", "markup"]


def test_eine_geschlossene_luecke_setzt_die_drossel_zurueck():
    # Sonst schwiege der Wächter, wenn dieselbe Var später erneut verschwindet.
    stand = {"gemeldet": ["beschluss_status"]}
    aktion, neu = pw.entscheide(stand, fehlend=[], jetzt=_t())
    assert aktion == "ruhig"
    assert "gemeldet" not in neu


def test_eine_teilweise_geschlossene_luecke_alarmiert_nicht_erneut():
    # Weniger Lücken als gemeldet ist eine Verbesserung, keine Nachricht wert.
    stand = {"gemeldet": ["beschluss_status", "markup"]}
    aktion, neu = pw.entscheide(stand, fehlend=["markup"], jetzt=_t())
    assert aktion == "gemeldet"
    assert neu["gemeldet"] == ["markup"]


# --- Betrieb ----------------------------------------------------------------

class _Fake:
    def __init__(self, versand_ok=True):
        self.stand, self.versand_ok, self.mails = {}, versand_ok, []

    def installiere(self, monkeypatch):
        monkeypatch.setattr(pw, "_lade_stand", lambda s3=None, key=None: dict(self.stand))
        monkeypatch.setattr(pw, "_speichere_stand",
                            lambda stand, s3=None, key=None: self.stand.update(stand))
        monkeypatch.setattr(pw, "_send", lambda to, betreff, html, text:
                            (self.mails.append((betreff, text)), self.versand_ok)[1])
        monkeypatch.setenv("CLOUD_RUN_JOB", "ratsmonitor-incremental")
        return self


def test_eine_luecke_im_cloud_lauf_mailt_genau_einmal(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    monkeypatch.delenv("HC_PING_MARKUP", raising=False)
    assert pw.melden(namen=["markup"], jetzt=_t()) == ["markup"]
    assert pw.melden(namen=["markup"], jetzt=_t(13)) is None
    assert len(f.mails) == 1


def test_die_mail_nennt_den_namen_und_die_erwartete_env_var(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    monkeypatch.delenv("HC_PING_BESCHLUSS_STATUS", raising=False)
    pw.melden(namen=["beschluss_status"], jetzt=_t())
    text = f.mails[0][1]
    assert "beschluss_status" in text
    assert "HC_PING_BESCHLUSS_STATUS" in text


def test_ohne_cloud_run_job_passiert_nichts(monkeypatch):
    # Lokal ist die fehlende Var der Normalfall und ausdrücklich gewollt.
    f = _Fake().installiere(monkeypatch)
    monkeypatch.delenv("CLOUD_RUN_JOB", raising=False)
    monkeypatch.delenv("HC_PING_MARKUP", raising=False)
    assert pw.melden(namen=["markup"], jetzt=_t()) is None
    assert f.mails == []


def test_gescheiterter_versand_wird_im_naechsten_lauf_wiederholt(monkeypatch):
    f = _Fake(versand_ok=False).installiere(monkeypatch)
    monkeypatch.delenv("HC_PING_MARKUP", raising=False)
    pw.melden(namen=["markup"], jetzt=_t())
    assert f.stand.get("gemeldet") in (None, [])
    f.versand_ok = True
    assert pw.melden(namen=["markup"], jetzt=_t(13)) == ["markup"]


def test_ein_vollstaendig_verdrahteter_lauf_schweigt(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    monkeypatch.setenv("HC_PING_MARKUP", "https://hc/x")
    assert pw.melden(namen=["markup"], jetzt=_t()) is None
    assert f.mails == []


def test_der_waechter_wirft_nie(monkeypatch):
    def _kaputt(*a, **k):
        raise RuntimeError("GCS weg")
    monkeypatch.setenv("CLOUD_RUN_JOB", "x")
    monkeypatch.setattr(pw, "_lade_stand", _kaputt)
    assert pw.melden(namen=["markup"], jetzt=_t()) is None


# --- Die Registry darf nicht hinter dem Code zurückbleiben -----------------

# Die Pässe des Stundenlaufs sind am 16.09.2026 aus `scrape_incremental` in den
# eigenen Job `nachlauf` gewandert. Welche Datei sie gerade trägt, ist für diese
# Prüfung egal — beide Entrypoints zählen, und eine davon darf fehlen.
STUNDENLAUF = ("scrape_incremental.py", "nachlauf.py")
# Der nächtliche Rebuild-Job ist der dritte Job mit eigenen Pings und eigener
# Env — er fiel bis zum 17.09.2026 durch das Raster dieses Kopplungstests.
REBUILD_JOB = ("build_fulltext_db.py",)
# Der Nachlese-Job der Beratungsfolge (seit 2026-10-14), eigener Job, eigene Env.
NACHLESEN_JOB = ("beratung_nachlesen.py",)


def _ping_literale(pfade):
    namen = set()
    for pfad in pfade:
        try:
            quelle = open(pfad, encoding="utf-8").read()
        except FileNotFoundError:
            continue
        namen |= set(re.findall(r'ping_success\(\s*"([a-z_]+)"', quelle))
    return namen


def test_die_registry_kennt_jeden_ping_des_stundenlaufs():
    """Sonst wächst genau die Lücke nach, die der Wächter schließen soll.

    Ein neuer Pass mit `hc.ping_success("...")` und ohne Eintrag hier wäre
    wieder unbemerkt unüberwacht — der Fall `beschluss_status`, nur ein Jahr
    später.
    """
    im_code = _ping_literale(STUNDENLAUF)
    assert im_code == set(pw.PASS_PINGS), (
        f"im Code, nicht in PASS_PINGS: {sorted(im_code - set(pw.PASS_PINGS))}; "
        f"in PASS_PINGS, nicht im Code: {sorted(set(pw.PASS_PINGS) - im_code)}")


def test_jeder_job_der_pingt_prueft_auch_seine_verdrahtung():
    """Der Wächter muss IN dem Job laufen, dessen Env er prüft.

    Env-Vars hängen am Job, nicht am Repo: von `scrape_incremental` aus nach
    `HC_PING_MARKUP` zu sehen, sagt nichts über den `nachlauf`-Job aus, in dem
    dieser Ping tatsächlich abgesetzt wird.
    """
    for pfad in STUNDENLAUF + REBUILD_JOB + NACHLESEN_JOB:
        try:
            quelle = open(pfad, encoding="utf-8").read()
        except FileNotFoundError:
            continue
        if "ping_success(" not in quelle:
            continue
        assert "pingwache.melden(" in quelle, (
            f"{pfad} setzt Deadman-Pings ab, prüft aber seine eigene "
            "HC_PING_*-Verdrahtung nicht")


def test_die_registry_kennt_jeden_ping_des_rebuild_jobs():
    """Dasselbe für den Nachtjob: seine Pings hängen an SEINER Env."""
    im_code = _ping_literale(REBUILD_JOB)
    assert im_code == set(pw.REBUILD_PINGS), (
        f"im Code, nicht in REBUILD_PINGS: {sorted(im_code - set(pw.REBUILD_PINGS))}; "
        f"in REBUILD_PINGS, nicht im Code: {sorted(set(pw.REBUILD_PINGS) - im_code)}")


def test_die_registry_kennt_jeden_ping_des_nachlese_jobs():
    im_code = _ping_literale(NACHLESEN_JOB)
    assert im_code == set(pw.NACHLESEN_PINGS), (
        f"im Code, nicht in NACHLESEN_PINGS: {sorted(im_code - set(pw.NACHLESEN_PINGS))}; "
        f"in NACHLESEN_PINGS, nicht im Code: {sorted(set(pw.NACHLESEN_PINGS) - im_code)}")


def test_jeder_bereich_hat_seinen_eigenen_stand(monkeypatch):
    """Drei Gruppen des Stundenlaufs und der Nachlauf melden nebeneinander. Mit
    EINEM Stand setzte ein lückenloser Bereich die Drossel des anderen zurück,
    und der mailte jede Stunde neu."""
    from fake_gcs import FakeBucket
    b = FakeBucket()
    mails = []
    monkeypatch.setattr(pw, "_send", lambda to, betreff, html, text:
                        (mails.append(betreff), True)[1])
    env = {"CLOUD_RUN_JOB": "ratsmonitor-incremental"}
    assert pw.melden(namen=["allrisnetb"], bereich="incremental-c", s3=b, env=env,
                     jetzt=_t()) == ["allrisnetb"]
    pw.melden(namen=["probewalde"], bereich="incremental-b", s3=b,
              env={**env, "HC_PING_PROBEWALDE": "x"}, jetzt=_t(12))
    assert pw.melden(namen=["allrisnetb"], bereich="incremental-c", s3=b, env=env,
                     jetzt=_t(13)) is None
    assert len(mails) == 1
    assert "data/pingwache-incremental-c.json" in b.objects
