"""Tests für `analytics_hogql` — den Namensvertrag zwischen Export und Dashboard.

Die Funnel-Regel „gearbeitet" steht in der TS-Registry; PostHog kennt sie nur
über den Python-Spiegel. Läuft er auseinander, zählt das Dashboard still andere
Arbeit als früher /statistik.
"""
import pathlib
import re

import analytics_hogql as hq
import analytics_nutzungsmail as anm

REGISTRY = pathlib.Path(__file__).resolve().parent.parent / "frontend/lib/analytics/registry.ts"
KENNZAHLEN = pathlib.Path(__file__).resolve().parent.parent / "frontend/lib/analytics/kennzahlen.ts"


def _registry_eintraege():
    text = REGISTRY.read_text(encoding="utf-8")
    block = text.split("FEATURE_REGISTRY", 1)[1].split("SEITEN_REGISTRY", 1)[0]
    # Ein Eintrag beginnt mit `name: {` und reicht bis zum nächsten Eintrag.
    teile = re.split(r"\n\s{2}(\w+):\s*\{", block)
    return {teile[i]: teile[i + 1] for i in range(1, len(teile) - 1, 2)}


def test_arbeit_spiegelt_die_registry():
    arbeit = {n for n, rumpf in _registry_eintraege().items()
              if re.search(r"\barbeit:\s*true", rumpf)}
    assert arbeit, "Registry nicht gelesen"
    assert set(hq.ARBEIT_FEATURES) == arbeit


def test_rhythmus_baender_spiegeln_die_kennzahlen():
    text = KENNZAHLEN.read_text(encoding="utf-8")
    block = text.split("RHYTHMUS_BAENDER = [", 1)[1].split("]", 1)[0]
    ts = [(int(m), l) for m, l in re.findall(r'min:\s*(\d+),\s*label:\s*"([^"]+)"', block)]
    assert ts and list(hq.RHYTHMUS_BAENDER) == ts


def test_nutzungsmail_nutzt_dieselbe_nutzerregel():
    assert anm.NUTZER == hq.NUTZER and anm.TAG == hq.TAG
    assert "isNull(properties.testkonto)" in hq.NUTZER


def test_nutzerregel_schliesst_das_alt_pseudonym_des_testkontos_aus():
    """Das Abnahme-Konto lief am 23./24.09. ohne `testkonto`-Stempel durch den
    Export und das Browser-Skript (Pseudonym aus dem Projekt-Testfilter). Das
    Dashboard blendet es über `filterTestAccounts` aus, die Morgen-Mail kennt
    nur `NUTZER` und zählte es bis 2026-09-29 als Redakteurin mit."""
    assert "distinct_id NOT IN ('0000000000000000')" in hq.NUTZER


def test_dedupliziert_zieht_filters_in_die_unterabfrage():
    sql = hq.dedupliziert("SELECT count() FROM events WHERE a = 1 AND {filters} GROUP BY x")
    assert sql == ("SELECT count() FROM (SELECT uuid, event, timestamp, distinct_id, properties "
                   "FROM events WHERE {filters} LIMIT 1 BY uuid) WHERE a = 1 GROUP BY x")


def test_dedupliziert_ist_idempotent():
    einmal = hq.dedupliziert("SELECT 1 FROM events WHERE a")
    assert hq.dedupliziert(einmal) == einmal


def test_dedupliziert_filtert_nur_die_quelle_mit_eigenem_filters():
    """Eine Unterabfrage auf den jüngsten Snapshot (Portale-Nenner, Abo-Bestand)
    trägt kein `{filters}` und darf den Zeitraum nicht erben: sonst wäre der
    Nenner bei einem vergangenen Zeitraum leer oder zählte einen alten Bestand."""
    sql = hq.dedupliziert(
        "SELECT (SELECT count() FROM events WHERE a AND {filters}) AS x, "
        "(SELECT max(p) FROM events WHERE b ORDER BY timestamp DESC LIMIT 1) AS y")
    gefiltert = "(SELECT uuid, event, timestamp, distinct_id, properties FROM events WHERE {filters} LIMIT 1 BY uuid)"
    roh = "(SELECT uuid, event, timestamp, distinct_id, properties FROM events LIMIT 1 BY uuid)"
    assert sql == (f"SELECT (SELECT count() FROM {gefiltert} WHERE a) AS x, "
                   f"(SELECT max(p) FROM {roh} WHERE b ORDER BY timestamp DESC LIMIT 1) AS y")


def test_dedupliziert_aeussere_quelle_mit_filter_innere_ohne():
    """Muster des Funnels: äußere Quelle gefiltert, innere Snapshot-Abfrage im
    WHERE der äußeren nicht."""
    sql = hq.dedupliziert(
        "SELECT count() FROM events WHERE d IN (SELECT a FROM events WHERE e = 1) AND {filters}")
    assert sql.count("WHERE {filters} LIMIT 1 BY uuid") == 1
    assert sql.index("WHERE {filters} LIMIT 1 BY uuid") < sql.index("WHERE d IN")
