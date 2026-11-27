"""regisafe klassifiziert nach `data-type`, nicht nach dem Beschriftungstext.

Zwei Dokumentarten brauchen eine eigene Einordnung:

- **`Sitzungsniederschriftsauszug`** (Badge „N", Beschriftung „Niederschriftsauszug")
  hängt nach der Freigabe der Niederschrift an JEDEM Tagesordnungspunkt. Der
  bisherige Parser machte daraus je Sitzung 15 bis 20 Pseudo-Vorlagen ohne
  Vorlagennummer — bzw., wenn der Punkt eine echte Vorlage hatte, eine falsche
  Anlage. Es sind Protokollauszüge im Sinne von `doktypen` (§2.1) und gehören
  als Sitzungsdokument erfasst, nicht als Vorlage.
- **`SitzungsunterlageTOP`** (Badge „U") ist eine Anlage, nie eine Vorlage.
  `_parse_vorlagennummer` zog aus ihrer Beschriftung live Schrott wie
  „Empfehlungsbeschluss".

Und auf Sitzungsebene darf `Sitzungsunterlage` nicht über den Freitext
klassifiziert werden: „Beratung und Beschlussfassung über einen
Grundsatzbeschluss …" wurde so zur `beschlussuebersicht`.

Die Testseiten sind synthetische, auf wenige Tagesordnungspunkte reduzierte
Sitzungsdetailseiten. Kein Netz.
"""

import adapter_regisafe as R


# ---------------------------------------------------------------------------
# 1. data-type -> Doktyp
# ---------------------------------------------------------------------------
def test_data_type_bestimmt_den_doktyp():
    assert R._doktyp_aus_data_type("Sitzungsniederschrift") == "protokoll"
    assert R._doktyp_aus_data_type("Sitzungsniederschriftsauszug") == "protokollauszug"
    assert R._doktyp_aus_data_type("Sitzungsbekanntmachung") == "einladung"
    assert R._doktyp_aus_data_type("Sitzungsvorlage") == "vorlage"
    assert R._doktyp_aus_data_type("Sitzungsunterlage") == "anlage"
    assert R._doktyp_aus_data_type("SitzungsunterlageTOP") == "anlage"


def test_der_auszug_schlaegt_die_niederschrift():
    """Beide Wörter stecken in einem einzigen data-type — der Auszug muss
    gewinnen, sonst gälte er systemweit als Vollprotokoll."""
    assert R._doktyp_aus_data_type("Sitzungsniederschriftsauszug") == "protokollauszug"


def test_unbekannter_data_type_faellt_auf_das_label_zurueck():
    assert R._doktyp_aus_data_type("") is None
    assert R._doktyp_aus_data_type(None) is None
    assert R._doktyp_aus_data_type("Irgendwasneues") is None


# ---------------------------------------------------------------------------
# 4. Beispielmarsch: Anlagen tragen denselben data-type wie die Vorlage
# ---------------------------------------------------------------------------


def test_echte_beispielmarscher_nummern_bleiben_erhalten():
    assert R._parse_vorlagennummer("Sitzungsvorlage (DS 274-2025)") == "DS 274-2025"


def test_musterstaedter_nummern_bleiben_unveraendert():
    """Regressionsschutz für den Bestand."""
    assert R._parse_vorlagennummer("Sitzungsvorlage (VA; GR-184/2025)") == "GR-184/2025"
    assert R._parse_vorlagennummer("Sitzungsvorlage (GR;ORB;PBA;VA-145/2026)") == "VA-145/2026"
    assert R._parse_vorlagennummer("Sitzungsvorlage (OSA-2/2025)") == "OSA-2/2025"
    assert R._parse_vorlagennummer("Ergänzungsvorlage") is None
