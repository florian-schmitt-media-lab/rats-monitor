"""Golden-Korpus: echte Gremiennamen und Rollen der Kommunen gegen die Parser.

Die Nachbesserungen vom 2026-09-29 waren Parser-Änderungen, deren Tests grün
waren und die an einer ANDEREN Kommune brachen: ein Gremienname mit
Nummernpräfix („02 - Gemeindevertretung …") fiel erst nach dem Lauf auf, der
zusammengesetzte „Samtgemeindebürgermeister" erst im Review. Der Korpus hält
jeden echten Wert mit seinem Ergebnis fest; jede Änderung am Ergebnis wird
hier rot und landet mit `korpus.py --update` als Diff im Commit.
"""
import korpus


def test_der_korpus_ist_nicht_leer():
    k = korpus.lade()
    assert len(k["classify_art"]) > 600 and len(k["amt"]) > 900


def test_classify_art_liefert_fuer_jeden_echten_gremiennamen_das_festgehaltene():
    diff = korpus.abweichungen(korpus.lade())["classify_art"]
    assert not diff, korpus.meldung("classify_art", diff)


def test_aemter_amt_liefert_fuer_jede_echte_rolle_das_festgehaltene():
    diff = korpus.abweichungen(korpus.lade())["amt"]
    assert not diff, korpus.meldung("amt", diff)


def test_amt_aus_name_liefert_fuer_jedes_echte_amt_als_namenspraefix_das_festgehaltene():
    # Nach einer Parser-Änderung erkannte amt_aus_name „Samtgemeindebürgermeister"
    # und „Bürgermeister/in" nicht mehr, gefunden erst im Review.
    diff = korpus.abweichungen(korpus.lade())["amt_aus_name"]
    assert not diff, korpus.meldung("amt_aus_name", diff)


def test_der_praefix_korpus_nimmt_nur_aemter_bis_zum_ratsvorsitz():
    k = korpus.baue({"x": [{"name": "Rat", "art": "Rat", "mitglieder": [
        {"rolle": "Mitglied, Samtgemeindebürgermeister"}, {"rolle": "Ausschussvorsitzender"}]}]})
    assert k["amt_aus_name"] == {"Samtgemeindebürgermeister": "Samtgemeindebürgermeister"}


def test_eine_geaenderte_einordnung_ist_eine_abweichung():
    k = {"classify_art": {"02 - Gemeindevertretung Musterdorf": "Sonstige"},
         "amt": {"Rat|Samtgemeindebürgermeister": None}}
    diff = korpus.abweichungen(k)
    assert diff["classify_art"] == [("02 - Gemeindevertretung Musterdorf", "Sonstige", "Rat")]
    assert diff["amt"][0][0] == "Rat|Samtgemeindebürgermeister"


def test_update_ergaenzt_und_vergisst_keinen_alten_wert():
    # Additiv: ein Gremium, das aus gremien.json verschwindet (aufgelöst,
    # umbenannt), bleibt als Regressionsfall stehen.
    alt = {"classify_art": {"Gemeinderat Alt": "Rat"}, "amt": {}}
    neu = korpus.baue({"x": [{"name": "Hauptausschuss", "art": "Ausschuss",
                              "mitglieder": [{"rolle": "Vorsitzender"}]}]}, alt)
    assert neu["classify_art"] == {"Gemeinderat Alt": "Rat", "Hauptausschuss": "Ausschuss"}
    assert neu["amt"]["Ausschuss|Vorsitzender"]["rang"] == 5
