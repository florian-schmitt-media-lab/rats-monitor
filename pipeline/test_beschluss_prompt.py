"""Tests für die reinen Daten/Funktionen des Beschluss-Status-Klassifikators.

Kein Netz, kein GCS, kein LLM: hier laufen nur Label-Zuordnung, Fingerprint,
Modell-Input und die Prüfung einer Modellantwort.
"""

import beschluss_prompt as bp
import summary_prompt


class TestAusLabel:
    """Die deterministische Quelle: `beratungen[].beschluss` aus dem RIS."""

    def test_ungeaendert_beschlossen_ist_angenommen(self):
        assert bp.aus_label("ungeändert beschlossen") == "angenommen"

    def test_jedes_label_der_allowlist_ist_zugeordnet(self):
        """Kopplung an summary_prompt.ERGEBNIS_LABELS.

        Die Allowlist dort bleibt die Wahrheit darüber, WAS als Ergebnis zählt.
        Wer sie erweitert, ohne hier zuzuordnen, bekäme still eine Vorlage mit
        belegtem Ergebnis, die im Filter trotzdem als unbeurteilt erscheint."""
        assert set(bp.LABEL_ZU_ERGEBNIS) == set(summary_prompt.ERGEBNIS_LABELS)

    def test_zugeordnet_wird_nur_auf_bekannte_ergebnisse(self):
        assert set(bp.LABEL_ZU_ERGEBNIS.values()) <= set(bp.ERGEBNISSE)

    def test_unbekanntes_label_ergibt_nichts(self):
        assert bp.aus_label("Beschlusstext VL-31/2026 (öffentlich) … (82 KB)") is None


AUSZUG = ("Zu 5.2 Sanierung der Turnhalle VO/2026/118 Beratungsverlauf: Eine "
          "Aussprache findet nicht statt. Beschluss: Die Turnhalle wird "
          "saniert. Abstimmungsergebnis: Einstimmig angenommen")


class TestPruefeAntwort:
    """Das Anti-Halluzinations-Ventil: ohne wörtlichen Beleg kein Ergebnis."""

    def test_antwort_mit_woertlichem_beleg_bleibt_stehen(self):
        antwort = {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                   "beleg": "Abstimmungsergebnis: Einstimmig angenommen"}
        assert bp.pruefe_antwort(antwort, AUSZUG) == {
            "ergebnis": "angenommen", "mehrheit": "einstimmig",
            "beleg": "Abstimmungsergebnis: Einstimmig angenommen"}

    def test_zeilenumbruch_im_beleg_zaehlt_noch_als_woertlich(self):
        antwort = {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                   "beleg": "Beschluss:\n  Die Turnhalle wird saniert."}
        assert bp.pruefe_antwort(antwort, AUSZUG)["ergebnis"] == "angenommen"

    def test_weiches_trennzeichen_im_auszug_bricht_das_zitat_nicht(self):
        """PDF-Trennung darf eine richtige Antwort nicht zu `unklar` machen.

        Protokoll-PDFs trennen am Zeilenende mit U+00AD (weiches Trennzeichen),
        und das Zeichen ist UNSICHTBAR: das Modell liest „Buergermeister"
        und zitiert es auch so, waehrend im Auszug „Buerger\u00ad meister"
        steht. Ohne Normalisierung scheitert daran die Substring-Pruefung, und
        das Ventil verwirft nicht eine Halluzination, sondern ein korrektes
        Urteil. Gemessen am Bestand vom 2026-09-16: 17 der 132 `unklar`-Faelle
        mit Abstimmungszeile tragen U+00AD genau in dieser Zeile."""
        auszug = ("Abstimmungsergebnis: Mehrheitlich gegen die CDU-Fraktion, "
                  "die FDP-Fraktion, Herrn Kramer und den B\u00fcrger\u00ad "
                  "meister angenommen")
        antwort = {"ergebnis": "angenommen", "mehrheit": "mehrheitlich",
                   "beleg": ("Abstimmungsergebnis: Mehrheitlich gegen die "
                             "CDU-Fraktion, die FDP-Fraktion, Herrn Kramer "
                             "und den B\u00fcrgermeister angenommen")}
        assert bp.pruefe_antwort(antwort, auszug)["ergebnis"] == "angenommen"

    def test_trennung_als_leerzeichen_gelesen_zaehlt_auch_als_woertlich(self):
        """Die zweite Lesart derselben Trennstelle.

        Ob das Modell „ange\u00ad nommen" als „angenommen" oder als „ange
        nommen" liest, haengt an seiner Tokenisierung und ist nicht vorhersagbar.
        Beide Lesarten zitieren dieselbe Stelle korrekt, also muessen beide
        durchkommen - sonst repariert der Fix nur die Haelfte der Faelle."""
        auszug = "Abstimmungsergebnis: Einstimmig ange\u00ad nommen"
        antwort = {"ergebnis": "angenommen", "mehrheit": "einstimmig",
                   "beleg": "Abstimmungsergebnis: Einstimmig ange nommen"}
        assert bp.pruefe_antwort(antwort, auszug)["ergebnis"] == "angenommen"

    def test_erfundener_beleg_bleibt_auch_mit_trennzeichen_verworfen(self):
        """Die Normalisierung lockert das Ventil nicht.

        Sie entfernt eine Trennhilfe, kein Wort. Ein Beleg, der so nicht
        dasteht, faellt weiterhin durch."""
        auszug = "Beschluss: Die Turn\u00ad halle wird saniert."
        antwort = {"ergebnis": "abgelehnt", "mehrheit": "mehrheitlich",
                   "beleg": "Der Rat lehnt die Sanierung ab."}
        assert bp.pruefe_antwort(antwort, auszug) == bp.UNBEURTEILT

    def test_erfundener_beleg_verwirft_die_ganze_antwort(self):
        """Wer falsch zitiert, hat auch das Ergebnis nicht gelesen."""
        antwort = {"ergebnis": "abgelehnt", "mehrheit": "mehrheitlich",
                   "beleg": "Der Rat lehnt die Sanierung mehrheitlich ab."}
        assert bp.pruefe_antwort(antwort, AUSZUG) == bp.UNBEURTEILT

    def test_ohne_beleg_kein_ergebnis(self):
        antwort = {"ergebnis": "angenommen", "mehrheit": "einstimmig", "beleg": ""}
        assert bp.pruefe_antwort(antwort, AUSZUG) == bp.UNBEURTEILT

    def test_unbekanntes_ergebnis_faellt_auf_unklar(self):
        antwort = {"ergebnis": "durchgewunken", "mehrheit": "einstimmig",
                   "beleg": "Abstimmungsergebnis: Einstimmig angenommen"}
        assert bp.pruefe_antwort(antwort, AUSZUG) == bp.UNBEURTEILT

    def test_unklares_ergebnis_traegt_nie_eine_mehrheit(self):
        antwort = {"ergebnis": "unklar", "mehrheit": "einstimmig",
                   "beleg": "Abstimmungsergebnis: Einstimmig angenommen"}
        assert bp.pruefe_antwort(antwort, AUSZUG)["mehrheit"] == "unklar"

    def test_unbekannte_mehrheit_faellt_auf_unklar_ohne_das_ergebnis_zu_kippen(self):
        antwort = {"ergebnis": "angenommen", "mehrheit": "knapp",
                   "beleg": "Beschluss: Die Turnhalle wird saniert."}
        geprueft = bp.pruefe_antwort(antwort, AUSZUG)
        assert (geprueft["ergebnis"], geprueft["mehrheit"]) == ("angenommen", "unklar")

    def test_muell_statt_antwort_ist_unbeurteilt(self):
        assert bp.pruefe_antwort(None, AUSZUG) == bp.UNBEURTEILT
        assert bp.pruefe_antwort({}, AUSZUG) == bp.UNBEURTEILT


def _fund(auszug=AUSZUG, sid="s1", datum="2026-06-17", ergebnis=True):
    return {"sitzung_id": sid, "gremium": "Rat", "sitzungsdatum": datum,
            "pdf_url": f"https://example/{sid}.pdf", "auszug": auszug,
            "ergebnis": ergebnis}


class TestFingerprint:
    """Wann muss neu klassifiziert werden — und wann auf keinen Fall."""

    def test_gleiche_lage_ergibt_gleiche_kurzform(self):
        rec = {"beratungen": []}
        assert bp.fingerprint(rec, [_fund()]) == bp.fingerprint(rec, [_fund()])

    def test_neu_geschnittener_auszug_loest_neuklassifikation_aus(self):
        rec = {"beratungen": []}
        assert bp.fingerprint(rec, [_fund()]) != bp.fingerprint(
            rec, [_fund(auszug=AUSZUG + " Der Rat dankt den Planern.")])

    def test_ohne_belegtes_ergebnis_gibt_es_keine_kurzform(self):
        assert bp.fingerprint({"beratungen": []}, []) == ""
        assert bp.fingerprint({"beratungen": []}, [_fund(ergebnis=False)]) == ""

    def test_ein_ergebnis_label_allein_traegt_schon_eine_kurzform(self):
        rec = {"beratungen": [{"gremium": "Rat", "sitzungsdatum": "2026-06-17",
                               "beschluss": "ungeändert beschlossen"}]}
        assert bp.fingerprint(rec, []) != ""

    def test_schema_version_geht_ein(self, monkeypatch):
        """Ein Bump muss den Bestand neu klassifizieren lassen."""
        rec = {"beratungen": []}
        vorher = bp.fingerprint(rec, [_fund()])
        monkeypatch.setattr(bp, "SCHEMA_VERSION", "bs99")
        assert bp.fingerprint(rec, [_fund()]) != vorher


class TestModellInput:
    def test_schema_kennt_genau_die_taxonomie(self):
        """Ein Wert, den das Schema erlaubt, aber `pruefe_antwort` verwirft,
        wäre ein stiller Dauer-Ausschuss."""
        felder = bp.SCHEMA["schema"]["properties"]
        assert tuple(felder["ergebnis"]["enum"]) == bp.ERGEBNISSE
        assert tuple(felder["mehrheit"]["enum"]) == bp.MEHRHEITEN

    def test_schema_ist_strict_und_verlangt_den_beleg(self):
        assert bp.SCHEMA["strict"] is True
        assert set(bp.SCHEMA["schema"]["required"]) == {
            "ergebnis", "mehrheit", "beleg"}

    def test_user_input_traegt_nummer_station_und_auszug(self):
        text = bp.build_user_input(
            {"vorlagennummer": "VO/2026/118", "betreff": "Sanierung Turnhalle"},
            _fund())
        assert "VO/2026/118" in text
        assert "Sanierung Turnhalle" in text
        assert "Rat" in text and "2026-06-17" in text
        assert AUSZUG in text

    def test_prompt_verbietet_den_abgedruckten_vorschlag(self):
        """Der teuerste bekannte Fehler dieser Textsorte muss im Prompt stehen."""
        assert "Beschlussvorschlag" in bp.SYSTEM_PROMPT


class TestStatusArten:
    def test_deckungsgleich_mit_den_arten_im_fundstellen_index(self):
        """Dieselbe Frage („trägt dieses Papier eine Entscheidung?"), also
        dieselbe Menge wie `PROTOKOLL_INDEX_ARTEN` — aus dessen Fundstellen
        entsteht der Status überhaupt erst.

        Bis v7 hing die Menge an `summary_prompt.PROMPTS`. Seit v8 tragen auch
        Anfrage und Mitteilungsvorlage einen Prompt, werden aber nicht
        beschlossen; gekoppelt geblieben, hätten sie 2.485 Vorlagen als „offen"
        in die Facette gespült und sie damit wertlos gemacht.
        """
        assert bp.STATUS_ARTEN == frozenset(summary_prompt.PROTOKOLL_INDEX_ARTEN)

    def test_nicht_entscheidungsfaehige_arten_bleiben_draussen(self):
        assert "Anfrage" not in bp.STATUS_ARTEN
        assert "Mitteilungsvorlage" not in bp.STATUS_ARTEN
        assert "Beschlussvorlage" in bp.STATUS_ARTEN


# --- ist_woertlich: die Zitatprüfung, auch für die Personen-Abo-Wortmeldungen ---

def test_ist_woertlich_erkennt_ein_echtes_zitat_trotz_umbruch_und_grossschreibung():
    text = "Herr Krämer (SPD-Fraktion)\nvertritt die Ansicht, eine Kindesbetreuung"
    assert bp.ist_woertlich("herr krämer (SPD-Fraktion) vertritt die Ansicht", text)


def test_ist_woertlich_verwirft_ein_erfundenes_und_ein_leeres_zitat():
    text = "Herr Krämer vertritt die Ansicht, eine Kindesbetreuung dürfe nicht"
    assert not bp.ist_woertlich("Herr Krämer lehnt den Antrag ab", text)
    assert not bp.ist_woertlich("  ", text)


def test_ist_woertlich_nimmt_beide_lesarten_der_trennstelle():
    text = "Der Antrag wird ange­ nommen."
    assert bp.ist_woertlich("wird angenommen", text)
    assert bp.ist_woertlich("wird ange nommen", text)
