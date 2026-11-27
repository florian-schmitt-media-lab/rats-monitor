"""Tests für die Zwei-Stufen-Alarm-Logik (notify_protocol.py).

Reine Entscheidungslogik (kein Mailversand, kein Netz): Aus den zuvor bekannten
und den jetzt gefundenen Doktypen einer Sitzung wird abgeleitet, welche
Alarm-Stufen NEU auszulösen sind. Zwei Stufen:
  - 'beschluss'  = Beschlussübersicht/Beschluss (kommt schnell nach der Sitzung)
  - 'protokoll'  = Vollprotokoll/Niederschrift (kommt oft Wochen später)
Jede Stufe je Sitzung genau EINMAL.
"""
import notify_protocol as N


def test_stage_for_doktyp_ordnet_die_stufen_zu():
    assert N.stage_for_doktyp("beschlussuebersicht") == "beschluss"
    assert N.stage_for_doktyp("protokoll") == "protokoll"
    # Nicht-alarmierende Doktypen
    assert N.stage_for_doktyp("tagesordnung") is None
    assert N.stage_for_doktyp("einladung") is None
    assert N.stage_for_doktyp("anlage") is None
    assert N.stage_for_doktyp("vorlage") is None


def test_beschluss_zuerst_dann_protokoll_je_einmal():
    # Lauf 1: Beschlussübersicht taucht auf -> Stufe 'beschluss'
    assert N.decide_alerts(prev_found=[], new_found=["beschlussuebersicht"]) == ["beschluss"]
    # Lauf 2: nichts Neues -> keine Stufe
    assert N.decide_alerts(prev_found=["beschlussuebersicht"],
                           new_found=["beschlussuebersicht"]) == []
    # Lauf 3 (Wochen später): Vollprotokoll -> Stufe 'protokoll'
    assert N.decide_alerts(prev_found=["beschlussuebersicht"],
                           new_found=["beschlussuebersicht", "protokoll"]) == ["protokoll"]


def test_beide_stufen_gleichzeitig_wenn_alles_auf_einmal_da_ist():
    stages = N.decide_alerts(prev_found=[], new_found=["protokoll", "beschlussuebersicht"])
    assert set(stages) == {"beschluss", "protokoll"}


def test_keine_doppelte_stufe_wenn_schon_alarmiert():
    # protokoll war schon bekannt -> nicht erneut alarmieren
    assert N.decide_alerts(prev_found=["protokoll"],
                           new_found=["protokoll"]) == []


def test_nicht_alarmierende_doktypen_loesen_nichts_aus():
    assert N.decide_alerts(prev_found=[],
                           new_found=["tagesordnung", "einladung", "anlage"]) == []
