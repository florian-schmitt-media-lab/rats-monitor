"""ALERT_SUPPRESS schaltet ALLE Protokoll-Alarm-Mails hart ab.

Der Kill-Switch muss am zentralen Chokepoint `_fire_stage_alerts` greifen,
damit er auch den Session-/ALLRIS-/regisafe-Pfad abdeckt — nicht nur
den OParl-Worklist-Pfad (dort prüft `pending_protocols.alerts_due` zusätzlich).
Seit 2026-07-10 dauerhaft am Cloud-Job gesetzt (Florian will keine
Protokoll-Mails mehr); Gate-/Fehler-Mails bleiben davon unberührt.
"""
import notify_protocol
import scrape_incremental as SI

_SITZUNG = {
    "gremium": "Rat", "sitzungsdatum": "2026-06-30",
    "stadt": "Gemeinde Bad Rothenfelde", "detail_url": "https://example.test/si0057",
    "dokumente": [],
}


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(notify_protocol, "alert_protocol",
                        lambda stufe, sitzung: sent.append(stufe))
    return sent


def test_fire_stage_alerts_sendet_ohne_suppress(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(SI, "ALERT_SUPPRESS", False)
    SI._fire_stage_alerts(_SITZUNG, set(), {"protokoll"}, "2026-07-10")
    assert sent == ["protokoll"]


def test_suppress_schaltet_auch_session_pfad_ab(monkeypatch):
    # Genau der Pfad, aus dem die Bad-Rothenfelde-Mail kam: session_protokolle_
    # incremental ruft _fire_stage_alerts direkt, ohne alerts_due davor.
    sent = _capture(monkeypatch)
    monkeypatch.setattr(SI, "ALERT_SUPPRESS", True)
    SI._fire_stage_alerts(_SITZUNG, set(), {"protokoll", "beschlussuebersicht"}, "2026-07-10")
    assert sent == []
