"""Wer den Vorsitz eines Gremiums führt — und wer eben nicht.

Seit die Adapter mehrere Angaben in EINE Rolle schreiben („Ratsmitglied,
Fraktionsvorsitzender"), reicht der alte Substring-Test auf „vorsitz" nicht
mehr: er machte den Fraktionsvorsitzenden zum Vorsitzenden des RATES. Im Rat
der Stadt Melle wäre so der CDU-Fraktionsvorsitzende als Ratsvorsitz erschienen
statt Gerhard Boßmann — er steht in der Fraktions-/Nachnamen-Sortierung vor ihm.

Es zählt nur, was zur ART des Gremiums passt (`aemter.ist_vorsitz`).
"""
import aemter
import s3gremien


def test_der_fraktionsvorsitz_ist_nicht_der_vorsitz_des_rates():
    rolle = "Ratsmitglied, Fraktionsvorsitzender"
    assert aemter.ist_vorsitz(rolle, "Rat") is False
    assert aemter.ist_vorsitz(rolle, "Fraktion/Gruppe") is True


def test_der_ratsvorsitz_zaehlt_im_rat():
    assert aemter.ist_vorsitz("Ratsvorsitzender", "Rat") is True
    assert aemter.ist_vorsitz("Vorsitzender, stellv. Fraktionsvorsitzender", "Rat") is True


def test_ein_ausschussvorsitz_zaehlt_im_ausschuss():
    assert aemter.ist_vorsitz("Ausschussvorsitzender", "Ausschuss") is True
    assert aemter.ist_vorsitz("Vorsitz", "Ausschuss") is True
    assert aemter.ist_vorsitz("Vorsitzende/r", "Sonstige") is True


def test_stellvertretungen_fuehren_keinen_vorsitz():
    for rolle in ("stellv. Vorsitzender", "Stellvertretender Ausschussvorsitzender",
                  "2. stellv. Ratsvorsitzender", "stellv. Fraktionsvorsitzende"):
        assert aemter.ist_vorsitz(rolle, "Ausschuss") is False, rolle


def test_ein_spitzenamt_ist_kein_vorsitz():
    """Der Bürgermeister sitzt im Rat, führt ihn in Niedersachsen aber nicht —
    und das war auch vorher schon so (das Wort „Vorsitz" kommt darin nicht vor)."""
    assert aemter.ist_vorsitz("Bürgermeister", "Rat") is False


def test_s3gremien_nutzt_dieselbe_regel():
    """Eine Regel, ein Ort: das Popover und die Personen-Änderungsmeldungen
    (person_changes) dürfen nicht auseinanderlaufen."""
    assert s3gremien._is_vorsitz("Ratsmitglied, Fraktionsvorsitzender", "Rat") is False
    assert s3gremien._is_vorsitz("Ratsvorsitzender", "Rat") is True


def test_ein_gremium_ohne_art_laesst_jeden_vorsitz_gelten():
    """Nicht jede Quelle füllt `gremien.art`. Fehlt sie, bleibt es beim alten,
    großzügigen Verhalten — sonst verlöre der halbe Bestand seinen Vorsitz."""
    assert aemter.ist_vorsitz("Ratsvorsitzende", None) is True
    assert aemter.ist_vorsitz("Vorsitzender", None) is True


def test_der_kreistagsvorsitz_bleibt_vorsitz_trotz_falscher_gremienart():
    """Der Landkreis führt „Vorsitzender des Kreistages" unter der Art
    „Sonstige". Ausgeschlossen wird nur der Fraktionsvorsitz, nichts sonst."""
    assert aemter.ist_vorsitz("Vorsitzender des Kreistages", "Sonstige") is True
