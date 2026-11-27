"""Drei regisafe-Amtsportale und der Kommune-Split.

Amt Musterfurt, Amt Beispielmarsch und Amt Probeland liegen auf derselben
comundus-regisafe-Plattform wie Musterstadt. Neu ist die
Verwaltungsform: jedes dieser Ämter führt mehrere eigenständige Gemeinden
unter EINEM Portal. `kommune = cfg["stadt"]` machte daraus eine einzige
Kommune „Amt Beispielmarsch" — im Explorer wären alle Gemeinden zu einer Zeile
verschmolzen.

Die Ableitung ist bewusst **cfg-getrieben und je Portal verschieden**, keine
globale Heuristik: jedes der drei Portale schreibt seine Gremiennamen anders,
und eine falsche Kommune ist schlimmer als keine (dieselbe Lehre wie bei
`s3index.heal_kommune`). Musterstadts Verhalten darf sich dabei NICHT ändern —
es hat keinen `kommune_stil` und bleibt bei der Portal-Stadt.

Die Testdaten sind synthetische, auf wenige Einträge reduzierte
loadSessions-Antworten. Kein Netz.
"""

import pytest

import adapter_regisafe as R
from tests import portal_cfgs as PC


@pytest.fixture(autouse=True)
def _test_portale(monkeypatch):
    PC.einsetzen(monkeypatch, R)


# ---------------------------------------------------------------------------
# 1. Registry
# ---------------------------------------------------------------------------
# Die Portale sind Fantasie-Testportale; die cfgs kommen aus tests/portal_cfgs.py.


# ---------------------------------------------------------------------------
# 3. Kommune-Split — Musterstadt bleibt, wie es war
# ---------------------------------------------------------------------------
def test_regisafea_bleibt_bei_der_portal_stadt():
    """Regression: die Bestandskommune hat keinen `kommune_stil` und darf durch
    den Umbau kein anderes Ergebnis bekommen."""
    cfg = PC.cfg("regisafea")
    assert "kommune_stil" not in cfg
    for gremium in ("Gemeinderat", "Ortsrat Beispielfeld",
                    "Ausschuss für Klimaschutz, Planen und Bauen",
                    "Verwaltungsausschuss", ""):
        assert R.kommune_fuer_gremium(cfg, gremium) == "Musterstadt"


# --- regisafeb: „… der Gemeinde X" / „… der Stadt X" ---------------------------
def test_regisafeb_zieht_die_gemeinde_aus_dem_gremiumnamen():
    cfg = PC.cfg("regisafeb")
    assert R.kommune_fuer_gremium(
        cfg, "Stadtverordnetenversammlung der Stadt Probestadt") == "Stadt Probestadt"
    assert R.kommune_fuer_gremium(
        cfg, "Gemeindevertretung der Gemeinde Beispielwerder") == "Gemeinde Beispielwerder"
    # Auch wenn vor der Kommune noch ein Genitiv steht.
    assert R.kommune_fuer_gremium(
        cfg, "Ausschuss zur Prüfung der Jahresrechnung der Gemeinde Probefeld") == "Gemeinde Probefeld"


# --- regisafec: Nummernpräfix ------------------------------------------
def test_regisafec_loest_ueber_das_nummernpraefix_auf():
    cfg = PC.cfg("regisafec")
    assert R.kommune_fuer_gremium(cfg, "45 - Stadtvertretung Modellmoor") == "Stadt Modellmoor"
    assert R.kommune_fuer_gremium(cfg, "43 - Gemeindevertretung Beispielmoor") == "Gemeinde Beispielmoor"
    assert R.kommune_fuer_gremium(cfg, "41 - Bau- und Wegeausschuss Musterbüll") == "Gemeinde Musterbüll"


def test_regisafec_fehlendes_leerzeichen_vor_dem_bindestrich():
    """Ein RIS schreibt die Nummer auch ohne Leerzeichen vor dem Bindestrich."""
    cfg = PC.cfg("regisafec")
    assert R.kommune_fuer_gremium(cfg, "43- Finanzausschuss Beispielmoor") == "Gemeinde Beispielmoor"


def test_regisafec_gremien_ohne_ortsnamen_haengen_trotzdem_richtig():
    """Der Ortsname fehlt in etlichen Ausschussnamen — die Nummer trägt sie
    trotzdem. Genau deshalb ist die Nummer der Anker und nicht das Zeilenende."""
    cfg = PC.cfg("regisafec")
    assert R.kommune_fuer_gremium(cfg, "47 - Ausschuss für Dorfentwicklung") == "Gemeinde Probeau"
    assert R.kommune_fuer_gremium(cfg, "45 - Sonderausschuss Leitbild") == "Stadt Modellmoor"


def test_regisafec_amtseigene_gremien_bleiben_beim_amt():
    cfg = PC.cfg("regisafec")
    for g in ("01 - Amtsausschuss", "01 - Haupt- und Finanzausschuss des Amtes",
              "52 - Schulverband Probewarf", "55 - Schulverband Beispielmarsch",
              "70 - Wasser- und Bodenverband Musterniederung",
              "73 - Zweckverband Breitband Beispielkreis"):
        assert R.kommune_fuer_gremium(cfg, g) == "Amt Beispielmarsch", g


def test_regisafec_unbekannte_nummer_raet_nicht():
    cfg = PC.cfg("regisafec")
    assert R.kommune_fuer_gremium(cfg, "99 - Neuer Ausschuss Irgendwo") == "Amt Beispielmarsch"
    assert R.kommune_fuer_gremium(cfg, "Gremium ganz ohne Nummer") == "Amt Beispielmarsch"


# --- regisafed: Ortsname am Zeilenende ---------------------------------------
def test_regisafed_liest_die_gemeinde_am_zeilenende():
    cfg = PC.cfg("regisafed")
    assert R.kommune_fuer_gremium(cfg, "Gemeindevertretung Musterlund") == "Gemeinde Musterlund"
    assert R.kommune_fuer_gremium(cfg, "Finanzausschuss Probeland") == "Gemeinde Probeland"


def test_regisafed_verwechselt_nord_und_sued_beispielau_nicht():
    cfg = PC.cfg("regisafed")
    assert R.kommune_fuer_gremium(
        cfg, "Ausschuss für Wege und Gewässer Nord-Beispielau") == "Gemeinde Nord-Beispielau"
    assert R.kommune_fuer_gremium(
        cfg, "Gemeindevertretung Süd-Beispielau") == "Gemeinde Süd-Beispielau"


def test_regisafed_amtseigene_gremien_bleiben_beim_amt():
    """„Schulverbandsausschuss Probeland" endet auf einem Gemeindenamen und gehört
    trotzdem dem Amt — ohne diese Regel würde der Schulverband der Gemeinde
    Probeland zugeschlagen."""
    cfg = PC.cfg("regisafed")
    for g in ("Amtsausschuss", "Haupt- und Finanzausschuss Amt Probeland",
              "Schulverbandsausschuss Probeland", "Schulverbandsversammlung Probeland"):
        assert R.kommune_fuer_gremium(cfg, g) == "Amt Probeland", g


def test_regisafed_unbekannter_ort_raet_nicht():
    cfg = PC.cfg("regisafed")
    assert R.kommune_fuer_gremium(cfg, "Gemeindevertretung Nirgendwo") == "Amt Probeland"


# ---------------------------------------------------------------------------
# 4. Die Ableitung hängt am cfg, nicht am Adapter
# ---------------------------------------------------------------------------
def test_jede_kommune_traegt_ihre_eigenen_stammdaten():
    assert PC.cfg("regisafec")["kommune_nummern"]["45"] == "Stadt Modellmoor"
    assert "Gemeinde Nord-Beispielau" in PC.cfg("regisafed")["kommune_namen"]
    # Neun Mitgliedsgemeinden (acht Gemeinden + Stadt Modellmoor), acht bei Probeland.
    assert len(PC.cfg("regisafec")["kommune_nummern"]) == 9
    assert len(PC.cfg("regisafed")["kommune_namen"]) == 8
