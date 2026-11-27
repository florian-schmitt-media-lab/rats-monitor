"""Tests für den Entitäten-Prompt (entities_prompt.py).

Anlass (Messung 2026-09-24): gpt-5.4-mini hat die Beispiele des Prompts als
Entitäten in Dokumente übernommen, in denen sie nicht stehen (eine Person,
einen Bebauungsplan, eine Firma). Die Beispiele waren echte Namen aus dem
Einzugsgebiet. Ein übernommenes Beispiel sieht deshalb im Register aus wie ein
echter Treffer.

Die Beispiele sind seither erkennbare Platzhalter („Muster…"): sie zeigen das
Format der Kanonisierung, können aber in keinem echten Dokument vorkommen.
"""
import re

import entities_prompt

_PROMPT = entities_prompt.build_input("", stadt="Melle")

# Kanonisierungs-Beispiele im Prompt: "<Nennung>" -> "<kanonisch>".
_BEISPIELE = re.findall(r'\("([^"]*(?:"[^"]*)?)"\s*->\s*(?:kanonisch\s*)?"([^"]+)"\)',
                        _PROMPT)


def test_prompt_enthaelt_keine_echten_namen_aus_dem_einzugsgebiet():
    # Ortsnahe Beispiel-Namen der Fassung v2, real existierend in der Region.
    for echt in ("Lütti", "Gesmolder", "Meyer", "Altstadt"):
        assert echt not in _PROMPT, echt


def test_kanonisierungs_beispiele_sind_erkennbare_platzhalter():
    # Jede Regel mit Vorher->Nachher-Beispiel (Bauvorhaben, B-Plan,
    # Organisation, Person) behält ihr Beispiel — nur eben als Platzhalter.
    assert len(_BEISPIELE) >= 4, _BEISPIELE
    for nennung, kanonisch in _BEISPIELE:
        assert "Muster" in kanonisch, (nennung, kanonisch)


def test_beispiele_zeigen_weiter_das_kanonische_format():
    ziele = [k for _, k in _BEISPIELE]
    # B-Plan: „Bebauungsplan Nr. <Nummer> <Name>" ohne Anführungszeichen,
    # die Änderung gehört zum Grundplan.
    bplan = [k for k in ziele if k.startswith("Bebauungsplan Nr. ")]
    assert bplan and re.fullmatch(r"Bebauungsplan Nr\. \d+ \w[\w ]*", bplan[0])
    # Organisation: Rechtsform bleibt, Sitz-Zusatz fällt weg.
    org = [(n, k) for n, k in _BEISPIELE if k.endswith(" GmbH")]
    assert org and "," in org[0][0] and "," not in org[0][1]
    # Person: Anrede fällt weg, der vollständigste Name bleibt.
    person = [(n, k) for n, k in _BEISPIELE if n.startswith("Herrn ")]
    assert person and person[0][1] == person[0][0][len("Herrn "):]


def test_prompt_verankert_jede_entitaet_im_dokument():
    # Positiv formuliert (Projektlehre: Regeln nie als Verbot): die Beispiele
    # sind Platzhalter, ausgegeben wird nur, was im Volltext steht.
    assert "Platzhalter" in _PROMPT
    assert "wörtlich im Dokument" in _PROMPT
