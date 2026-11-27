"""Laufzeit-Wächter: meldet, wenn ein Lauf sein Task-Timeout-Budget auffrisst.

Der Anlass steht in docs/infra.md: am 16.09.2026 kam der 10-Uhr-Lauf mit VIER
SEKUNDEN Reserve durch und sah im Log aus wie jeder gesunde Lauf davor. Eine
Stunde später riss er die Grenze, und `max-retries 1` fuhr einen zweiten
kompletten Scrape über 39 RIS. Diese Tests halten fest, dass sich so eine Wand
künftig ankündigt, statt nur anzuschlagen.
"""
import datetime as dt

import laufzeit as lz


# --- Stufen -----------------------------------------------------------------

def test_ein_kurzer_lauf_ist_keine_stufe():
    assert lz.stufe(dauer=600, budget=3000) is None


def test_drei_viertel_des_budgets_sind_die_erste_stufe():
    assert lz.stufe(dauer=2300, budget=3000) == 0.75


def test_neunzig_prozent_sind_die_zweite_stufe():
    assert lz.stufe(dauer=2750, budget=3000) == 0.90


def test_die_hoechste_gerissene_stufe_gewinnt():
    # Genau auf der Grenze zählt die Stufe als erreicht.
    assert lz.stufe(dauer=2700, budget=3000) == 0.90


def test_ohne_budget_wird_nicht_gewacht():
    # Das Task-Timeout steht NICHT in der Container-Umgebung; ohne gesetztes
    # Budget darf der Wächter nicht raten, sonst meldet er gegen eine erfundene
    # Zahl. Schweigen ist hier richtig, nicht schätzen.
    assert lz.stufe(dauer=99999, budget=None) is None
    assert lz.stufe(dauer=99999, budget=0) is None


# --- Stufen-Drossel ---------------------------------------------------------

def _t(stunde=12, tag=1):
    return dt.datetime(2026, 9, tag, stunde, tzinfo=dt.timezone.utc)


def test_ein_ruhiger_lauf_schreibt_nur_die_messung_fort():
    aktion, neu = lz.entscheide({}, stufe_wert=None, dauer=600, jetzt=_t())
    assert aktion == "ruhig"
    assert neu["dauer"] == 600
    assert "gemeldete_stufe" not in neu


def test_die_erste_gerissene_stufe_alarmiert():
    aktion, neu = lz.entscheide({}, stufe_wert=0.75, dauer=2300, jetzt=_t())
    assert aktion == "alarm"
    assert neu["gemeldete_stufe"] == 0.75


def test_dieselbe_stufe_alarmiert_kein_zweites_mal():
    _, nach_erstem = lz.entscheide({}, stufe_wert=0.75, dauer=2300, jetzt=_t())
    aktion, _ = lz.entscheide(nach_erstem, stufe_wert=0.75, dauer=2310, jetzt=_t(13))
    assert aktion == "gemeldet"


def test_die_verschaerfung_auf_die_naechste_stufe_alarmiert_erneut():
    _, nach_erstem = lz.entscheide({}, stufe_wert=0.75, dauer=2300, jetzt=_t())
    aktion, neu = lz.entscheide(nach_erstem, stufe_wert=0.90, dauer=2750, jetzt=_t(13))
    assert aktion == "alarm"
    assert neu["gemeldete_stufe"] == 0.90


def test_eine_entspannung_setzt_die_stufenfolge_zurueck():
    # Wird der Lauf wieder kurz (Kommune rausgenommen, Budget erhoeht), muss die
    # Folge von vorn beginnen. Sonst schwiege der Waechter nach einem einmaligen
    # Ausreisser fuer immer und meldete beim naechsten Anlauf erst bei 90 %.
    _, nach_alarm = lz.entscheide({}, stufe_wert=0.90, dauer=2750, jetzt=_t())
    _, nach_ruhe = lz.entscheide(nach_alarm, stufe_wert=None, dauer=900, jetzt=_t(13))
    assert "gemeldete_stufe" not in nach_ruhe
    aktion, _ = lz.entscheide(nach_ruhe, stufe_wert=0.75, dauer=2300, jetzt=_t(14))
    assert aktion == "alarm"


# --- Betrieb: melden() ------------------------------------------------------

class _Fake:
    def __init__(self, versand_ok=True):
        self.stand, self.mails, self.versand_ok = {}, [], versand_ok

    def installiere(self, monkeypatch):
        monkeypatch.setattr(lz, "_lade_stand", lambda s3=None, key=None: dict(self.stand))
        monkeypatch.setattr(lz, "_speichere_stand",
                            lambda stand, s3=None, key=None: self.stand.update(stand))
        monkeypatch.setattr(lz, "_send", lambda to, betreff, html, text:
                            (self.mails.append((betreff, text)), self.versand_ok)[1]
                            if self.versand_ok else False)
        return self


def test_ein_knapper_lauf_mailt_genau_einmal(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    assert lz.melden(dauer=2300, budget=3000, jetzt=_t()) == 0.75
    assert lz.melden(dauer=2310, budget=3000, jetzt=_t(13)) is None
    assert len(f.mails) == 1


def test_die_mail_nennt_reserve_und_budget(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    lz.melden(dauer=2300, budget=3000, jetzt=_t())
    _, text = f.mails[0]
    assert "2300" in text and "3000" in text     # gemessen und Budget
    assert "700" in text                          # verbleibende Reserve


def test_gescheiterter_versand_wird_im_naechsten_lauf_wiederholt(monkeypatch):
    f = _Fake(versand_ok=False).installiere(monkeypatch)
    lz.melden(dauer=2300, budget=3000, jetzt=_t())
    assert "gemeldete_stufe" not in f.stand       # Stufe NICHT festgeschrieben
    f.versand_ok = True
    assert lz.melden(dauer=2300, budget=3000, jetzt=_t(13)) == 0.75


def test_ohne_gesetztes_budget_passiert_nichts(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    monkeypatch.delenv("LAUFZEIT_BUDGET_SEC", raising=False)
    assert lz.melden(dauer=99999, jetzt=_t()) is None
    assert f.mails == []


def test_das_budget_kommt_aus_der_umgebung(monkeypatch):
    f = _Fake().installiere(monkeypatch)
    monkeypatch.setenv("LAUFZEIT_BUDGET_SEC", "3000")
    assert lz.melden(dauer=2750, jetzt=_t()) == 0.90
    assert len(f.mails) == 1


def test_der_waechter_wirft_nie(monkeypatch):
    # Ein Waechter darf den Lauf niemals kippen -- auch dann nicht, wenn sein
    # eigener GCS-Zugriff platzt.
    def _kaputt(s3=None, key=None):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(lz, "_lade_stand", _kaputt)
    assert lz.melden(dauer=2900, budget=3000, jetzt=_t()) is None


def test_der_stuendliche_lauf_ruft_den_waechter():
    # Waechter ueber den Waechter: die Verdrahtung darf nicht still verlorengehen
    # (Muster test_leerlauf).
    import inspect
    import scrape_incremental
    assert "laufzeit.melden(" in inspect.getsource(scrape_incremental.main)


# --- Mehrere Läufe nebeneinander (Stundenlauf in drei Gruppen, 2026-09-23) ---

def test_jeder_lauf_hat_seinen_eigenen_stand(monkeypatch):
    """Teilten sich die Gruppen einen Stand, setzte die ruhige Gruppe B (28 %)
    die gemeldete Stufe von C (80 %) zurück, und C mailte jede Stunde neu."""
    from fake_gcs import FakeBucket
    b = FakeBucket()
    mails = []
    monkeypatch.setattr(lz, "_send", lambda to, betreff, html, text:
                        (mails.append(betreff), True)[1])
    assert lz.melden(dauer=2400, budget=3000, lauf="incremental-c", s3=b, jetzt=_t()) == 0.75
    lz.melden(dauer=840, budget=3000, lauf="incremental-b", s3=b, jetzt=_t(12))
    assert lz.melden(dauer=2410, budget=3000, lauf="incremental-c", s3=b, jetzt=_t(13)) is None
    assert len(mails) == 1
    assert set(b.objects) == {"data/laufzeit-incremental-c.json",
                              "data/laufzeit-incremental-b.json"}


def test_die_mail_nennt_den_lauf(monkeypatch):
    from fake_gcs import FakeBucket
    mails = []
    monkeypatch.setattr(lz, "_send", lambda to, betreff, html, text:
                        (mails.append((betreff, text)), True)[1])
    lz.melden(dauer=2400, budget=3000, lauf="incremental-c", s3=FakeBucket(), jetzt=_t())
    betreff, text = mails[0]
    assert "incremental-c" in betreff and "incremental-c" in text
