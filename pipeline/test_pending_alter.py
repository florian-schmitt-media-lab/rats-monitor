"""Tests für die Altersgrenze der Pending-Protocol-Worklist.

Warum: die Worklist verfolgt Sitzungen, deren Protokoll noch aussteht, und
pollt sie täglich nach — bis `expire` sie nach 120 Tagen verwirft. Aufgenommen
wurde bisher aber JEDE protokolllose Sitzung, unabhängig von ihrem Alter. Ein
Archiv-Lauf (eine Stadt ab 2021, ~484 Alt-Sitzungen, deren Ausschüsse ohnehin
nur `protokollauszug` statt `protokoll` veröffentlichen) hätte die Worklist mit
Sitzungen gefüllt, deren Protokoll seit Jahren nicht kommt — 484 zusätzliche
`get_meeting`-Abrufe pro Tag, 120 Tage lang, für nichts.

Im Regelbetrieb (60-Tage-Fenster < 120-Tage-Grenze) ist die Regel ein No-op.
"""
import pending_protocols as P


def _sitzung(**over):
    s = {"slug": "oparla", "source_id": "9133709",
         "gremium": "Rat der Stadt Musterstadt", "sitzungsdatum": "2026-08-01",
         "detail_url": "https://x/to010?SILFDNR=9133709"}
    s.update(over)
    return s


HEUTE = "2026-08-26"


def test_eine_junge_sitzung_ohne_protokoll_wird_weiter_verfolgt():
    state = {}
    assert P.reconcile(state, _sitzung(), {"einladung"}, HEUTE) == "pending"
    assert "9133709" in state


def test_eine_alt_sitzung_kommt_gar_nicht_erst_in_die_worklist():
    """Was älter ist als der expire-Horizont, würde ohnehin nie aufgelöst."""
    state = {}
    ergebnis = P.reconcile(state, _sitzung(sitzungsdatum="2021-09-14"),
                           {"einladung", "protokollauszug"}, HEUTE)
    assert ergebnis == "zu_alt"
    assert state == {}


def test_eine_bereits_verfolgte_sitzung_altert_nicht_aus_der_pflege_heraus():
    """Sonst bliebe ein Eintrag mit veraltetem `found`-Stand ewig stehen und
    `alerts_due` meldete beim nächsten Fund einen Übergang, den es nicht gab."""
    state = {}
    P.reconcile(state, _sitzung(sitzungsdatum="2026-04-20"), {"einladung"},
                today="2026-04-21")
    # 130 Tage später ist die Sitzung „zu alt" — aber sie wird ja schon verfolgt.
    assert P.reconcile(state, _sitzung(sitzungsdatum="2026-04-20"),
                       {"einladung", "beschlussuebersicht"}, HEUTE) == "pending"
    assert set(state["9133709"]["found"]) == {"einladung", "beschlussuebersicht"}
    assert state["9133709"]["last_checked"] == HEUTE


def test_ein_gefundenes_protokoll_loest_auch_eine_alte_sitzung_auf():
    """Das Alter darf nie einen Eintrag festhalten, der fertig ist."""
    state = {}
    P.add_pending(state, "9133709", _sitzung(), today="2026-04-01")
    assert P.reconcile(state, _sitzung(sitzungsdatum="2021-09-14"),
                       {"protokoll"}, HEUTE) == "resolved"
    assert state == {}


def test_eine_sitzung_ohne_datum_wird_aufgenommen():
    """Nicht raten: Musterstadts nichtöffentlicher Verwaltungsausschuss bekommt
    von der Quelle nie einen Termin. Ohne Datum ist „zu alt" eine Behauptung."""
    state = {}
    assert P.reconcile(state, _sitzung(sitzungsdatum=None), {"einladung"},
                       HEUTE) == "pending"
    assert "9133709" in state


def test_ohne_grenze_bleibt_das_alte_verhalten():
    state = {}
    assert P.reconcile(state, _sitzung(sitzungsdatum="2021-09-14"),
                       {"einladung"}, HEUTE, max_alter_tage=None) == "pending"
    assert "9133709" in state


def test_die_grenze_ist_der_expire_horizont():
    """Beide Zahlen beschreiben dieselbe Sache: ab wann eine Sitzung als
    ‚Protokoll kommt nicht mehr' gilt. Zwei driftende Konstanten wären ein
    Zustand, in dem etwas aufgenommen und sofort wieder verworfen wird."""
    import inspect
    assert P.VERFOLGUNG_MAX_TAGE == inspect.signature(
        P.expire).parameters["max_age_days"].default
