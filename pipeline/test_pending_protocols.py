"""Tests für die Pending-Protocol-Worklist (pending_protocols.py).

Reine Zustandslogik (kein GCS, kein Netz): eine Kommune führt eine Liste von
Sitzungen, deren Protokoll noch aussteht. Jeder Lauf pollt die fälligen Sitzungen
nach, bis das Protokoll erscheint (resolve) oder die Sitzung veraltet (expire).
Datum wird injiziert (deterministisch, kein Zugriff auf die Systemuhr).
"""
import pending_protocols as P


def _meta(**over):
    m = {"slug": "oparla", "source_id": "9133709",
         "gremium": "Ausschuss für Stadtentwicklung und Umwelt",
         "sitzungsdatum": "2026-05-07",
         "detail_url": "https://x/to010?SILFDNR=9133709"}
    m.update(over)
    return m


def test_add_pending_ist_idempotent():
    state = {}
    assert P.add_pending(state, "oparla:9133709", _meta(), today="2026-05-08") is True
    # zweites Mal: schon vorhanden -> nicht erneut hinzugefügt, added bleibt stabil
    assert P.add_pending(state, "oparla:9133709", _meta(), today="2026-06-01") is False
    assert len(state) == 1
    assert state["oparla:9133709"]["added"] == "2026-05-08"


def test_due_liefert_offene_sitzungen_aber_nicht_die_heute_schon_geprueften():
    state = {}
    P.add_pending(state, "a", _meta(source_id="a"), today="2026-05-08")
    P.add_pending(state, "b", _meta(source_id="b"), today="2026-05-08")
    # alle offen -> beide fällig
    assert set(P.due(state, today="2026-05-10")) == {"a", "b"}
    # a heute schon geprüft -> heute nicht erneut fällig (bounded re-poll)
    P.mark_checked(state, "a", today="2026-05-10")
    assert set(P.due(state, today="2026-05-10")) == {"b"}
    # nächster Tag -> a wieder fällig
    assert set(P.due(state, today="2026-05-11")) == {"a", "b"}


def test_record_found_merkt_gefundene_doktypen():
    state = {}
    P.add_pending(state, "a", _meta(source_id="a"), today="2026-05-08")
    P.record_found(state, "a", "beschlussuebersicht", today="2026-05-09")
    assert "beschlussuebersicht" in state["a"]["found"]
    # erneut denselben Typ finden ist ok (idempotent, kein Fehler)
    P.record_found(state, "a", "beschlussuebersicht", today="2026-05-12")
    assert list(state["a"]["found"]).count("beschlussuebersicht") == 1


def test_resolve_entfernt_die_sitzung():
    state = {}
    P.add_pending(state, "a", _meta(source_id="a"), today="2026-05-08")
    entry = P.resolve(state, "a")
    assert entry is not None and "a" not in state
    # resolve einer unbekannten Sitzung ist harmlos
    assert P.resolve(state, "unbekannt") is None


def test_expire_entfernt_zu_alte_sitzungen():
    state = {}
    P.add_pending(state, "alt", _meta(source_id="alt"), today="2026-01-01")
    P.add_pending(state, "neu", _meta(source_id="neu"), today="2026-06-01")
    expired = P.expire(state, today="2026-06-02", max_age_days=120)
    assert expired == ["alt"]
    assert "alt" not in state and "neu" in state


# ---- reconcile: verbindet die Primitive zu einer Poll-Entscheidung je Sitzung ---
def test_reconcile_nimmt_sitzung_ohne_protokoll_in_die_worklist():
    state = {}
    # nur Einladung/BÜ da, Protokoll fehlt noch -> Sitzung wird/bleibt pending
    r = P.reconcile(state, _meta(source_id="9133709"),
                    {"einladung", "beschlussuebersicht"}, today="2026-05-10")
    assert r == "pending"
    assert "9133709" in state
    assert "beschlussuebersicht" in state["9133709"]["found"]
    assert state["9133709"]["last_checked"] == "2026-05-10"


def test_reconcile_loest_sitzung_mit_protokoll_auf():
    state = {}
    P.add_pending(state, "9133709", _meta(source_id="9133709"), today="2026-05-10")
    # Protokoll ist jetzt da -> Sitzung faellt aus der Worklist
    r = P.reconcile(state, _meta(source_id="9133709"),
                    {"einladung", "protokoll"}, today="2026-06-20")
    assert r == "resolved"
    assert "9133709" not in state


# ---- alerts_due: Fund-Übergang als Alarm-Anker (statt Sitzungstermin-Aktualität) --
_ALARM = {"beschlussuebersicht", "protokoll"}


def test_alerts_due_spaetes_protokoll_auf_verfolgter_sitzung_meldet_trotz_alter():
    # Sitzung ist seit einem prior Lauf in der Worklist (Einladung bekannt), das
    # Protokoll erscheint erst Monate später -> Sitzungstermin längst außer Fenster.
    state = {}
    P.reconcile(state, _meta(source_id="9133709"), {"einladung"}, today="2026-05-10")
    due = P.alerts_due(state, _meta(source_id="9133709"),
                       {"einladung", "protokoll"}, suppress=False, alarm_doktypen=_ALARM)
    assert due == {"protokoll"}


def test_alerts_due_meldet_bereits_bekannten_doktyp_nicht_erneut():
    # Beschlussübersicht wurde in einem vorigen Lauf schon erfasst (persistiert).
    state = {}
    P.reconcile(state, _meta(source_id="a"),
                {"einladung", "beschlussuebersicht"}, today="2026-05-10")
    due = P.alerts_due(state, _meta(source_id="a"),
                       {"einladung", "beschlussuebersicht"}, suppress=False,
                       alarm_doktypen=_ALARM)
    assert due == set()


def test_alerts_due_erstsichtung_alarmiert_nie():
    # Erstsichtung (Sitzung noch nicht in der Worklist) hat KEINEN Übergangs-Verlauf
    # -> nie alarmieren. Deckt Backfill (leere Worklist = alles first-seen) UND den
    # Re-Alarm nach resolve ab (resolved -> aus Worklist raus -> wieder first-seen).
    state = {}
    due = P.alerts_due(state, _meta(source_id="alt"),
                       {"einladung", "beschlussuebersicht", "protokoll"},
                       suppress=False, alarm_doktypen=_ALARM)
    assert due == set()


def test_alerts_due_kein_re_alarm_nach_resolve():
    # Voller Zwei-Stufen-Zyklus, dann Re-Sichtung: darf NICHT erneut alarmieren.
    state = {}
    # Lauf 1: nur Einladung -> pending, kein Alarm (Erstsichtung).
    assert P.alerts_due(state, _meta(source_id="s"), {"einladung"},
                        suppress=False, alarm_doktypen=_ALARM) == set()
    P.reconcile(state, _meta(source_id="s"), {"einladung"}, today="2026-05-10")
    # Lauf 2: Protokoll erscheint auf verfolgter Sitzung -> Alarm, dann resolve.
    assert P.alerts_due(state, _meta(source_id="s"), {"einladung", "protokoll"},
                        suppress=False, alarm_doktypen=_ALARM) == {"protokoll"}
    P.reconcile(state, _meta(source_id="s"), {"einladung", "protokoll"}, today="2026-06-20")
    assert "s" not in state  # resolved -> aus der Worklist
    # Lauf 3: Sitzung wird erneut gelistet (Protokoll weiter in GCS) -> KEIN Re-Alarm.
    assert P.alerts_due(state, _meta(source_id="s"), {"einladung", "protokoll"},
                        suppress=False, alarm_doktypen=_ALARM) == set()


def test_alerts_due_suppress_schaltet_alles_ab():
    # ALERT_SUPPRESS: harter Kill-Switch für den Archiv-Import.
    state = {}
    P.reconcile(state, _meta(source_id="a"), {"einladung"}, today="2026-05-10")
    due = P.alerts_due(state, _meta(source_id="a"),
                       {"einladung", "protokoll"}, suppress=True, alarm_doktypen=_ALARM)
    assert due == set()
