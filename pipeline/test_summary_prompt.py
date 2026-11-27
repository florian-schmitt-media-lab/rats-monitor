"""Tests für die Prompt-Auswahl je Vorlagenart (summary_prompt.prompt_for) und
den Input-Bau (build_input). Reine Datenlogik, kein Netz."""
import summary_prompt as sp


def _rec(art="Antrag", betreff="Irgendein Antrag"):
    return {"vorlagenart": art, "betreff": betreff}


def test_prompt_for_returns_antrag_prompt():
    assert sp.prompt_for(_rec("Antrag")) is sp.SUMMARY_PROMPT


def test_prompt_for_returns_none_for_unregistered_art():
    # Ohne Prompt bleiben Arten, für die keiner der Prompts fachlich passt
    # (Anfrage, Sammelbegriffe, Berichte), Personalsachen und die Rohwerte,
    # die kein Adapter normalisiert.
    for art in ("Personalvorlage", "Beteiligungsbericht", "Anfrage",
                "Sitzungsvorlage", "Vorlage", "Tischvorlage",
                "Berichtsvorlage", "Orientierungsvorlage", "Bericht",
                "Bericht des Bürgermeisters"):
        assert sp.prompt_for(_rec(art)) is None, art


def test_prompt_for_returns_own_prompt_for_beschlussvorlage():
    # Beschlussvorlagen laufen seit v6 mit — aber mit einem EIGENEN Prompt
    # (Verwaltungs-Perspektive), nicht mit dem Antrag-Prompt.
    p = sp.prompt_for(_rec("Beschlussvorlage", betreff="Neubau Feuerwache"))
    assert p is sp.BESCHLUSSVORLAGE_PROMPT
    assert p is not sp.SUMMARY_PROMPT


def test_prompt_for_aenderungsantrag_nutzt_den_antrag_prompt():
    # Der Antrag-Prompt deckt Änderungsanträge per Sonderregel 4 ab
    # (Parsing-Modus, Pflicht-Kennzeichnung als Änderungsantrag).
    p = sp.prompt_for(_rec("Änderungsantrag"))
    assert p is sp.SUMMARY_PROMPT
    assert "Sonderregel für Änderungsanträge" in p


def test_prompt_for_mitteilungsvorlage_nutzt_den_beschlussvorlagen_prompt():
    # Der Beschlussvorlagen-Prompt ist für "Beschluss-, Informations- oder
    # Mitteilungsvorlage" geschrieben.
    p = sp.prompt_for(_rec("Mitteilungsvorlage"))
    assert p is sp.BESCHLUSSVORLAGE_PROMPT
    assert "Mitteilungsvorlage" in p


def test_prompt_for_covers_aenderungsantrag_by_title():
    # Alt-Records vor der Vorlagenart-Verfeinerung (Art 'Antrag', Titel weist
    # Änderungsantrag aus) laufen seit v5 ebenfalls mit — die frühere defensive
    # Titel-Sperre ist aufgehoben, der Prompt behandelt Änderungsanträge selbst.
    r = _rec("Antrag", betreff="Kita XY (Änderungsantrag zu TOP 5)")
    assert sp.prompt_for(r) is sp.SUMMARY_PROMPT


def test_build_input_uses_given_prompt_and_embeds_volltext():
    out = sp.build_input("DER VOLLTEXT", prompt="ROLLE-X")
    assert out.startswith("ROLLE-X")
    assert "DER VOLLTEXT" in out


def test_build_input_defaults_to_antrag_prompt():
    # Rückwärtskompatibel: ohne prompt-Argument der Antrag-Prompt (gemini_summary).
    # Seit 2026-09-16 mit gefülltem {GEBIET} — der Rohtext steht so nie im Input.
    out = sp.build_input("DER VOLLTEXT")
    assert out.startswith(sp.mit_gebiet(sp.SUMMARY_PROMPT, None))
    assert "DER VOLLTEXT" in out


# --- Beschlussvorlage mit protokolliertem Ergebnis --------------------------

def _beratung(gremium, datum, beschluss=None, status=None):
    return {"gremium": gremium, "sitzungsdatum": datum, "status": status,
            "beschluss": beschluss, "oeffentlich": None}


def _fundstelle(datum, gremium, auszug, ergebnis=True):
    return {"sitzung_id": "x:1", "gremium": gremium, "sitzungsdatum": datum,
            "pdf_url": "https://example.org/p.pdf", "auszug": auszug,
            "ergebnis": ergebnis}


def test_ergebnis_stationen_nimmt_nur_echte_ergebnis_label():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": [
        _beratung("Kreisausschuss", None, "Beratung"),            # Behandlungsart
        _beratung("Rat", "2026-05-07", "Entscheidung"),           # Behandlungsart
        _beratung("Rat", "2026-06-02", "ungeändert beschlossen"),  # Ergebnis
    ]}
    stationen = sp.ergebnis_stationen(rec)
    assert [s["beschluss"] for s in stationen] == ["ungeändert beschlossen"]


def test_ergebnis_stationen_ignoriert_ein_dokumentlabel():
    # Manches RIS legt in die Beschluss-Spalte den Linktext eines Dokuments.
    # Das Wort „Beschluss" darin ist kein Ergebnis.
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": [
        _beratung("Gemeinderat", "2026-03-04",
                  "Beschluss zu Drucksache 2026-114, Gemeinderat Musterwald, "
                  "Sitzung am 04.03.2026, PDF 140 KB"),
    ]}
    assert sp.ergebnis_stationen(rec) == []


def test_kontext_mit_protokollauszug_nennt_gremium_und_datum():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": []}
    kontext = sp.ergebnis_kontext(rec, [
        _fundstelle("2026-05-07", "Ausschuss für Stadtentwicklung und Umwelt",
                    "Zu 5.2 Bebauungsplan ... Abstimmungsergebnis: Einstimmig")])
    assert "PROTOKOLLAUSZUG" in kontext
    assert "Ausschuss für Stadtentwicklung und Umwelt" in kontext
    assert "7. Mai 2026" in kontext          # ausgeschrieben, nie numerisch
    assert "Abstimmungsergebnis: Einstimmig" in kontext


def test_kontext_ohne_protokoll_nennt_das_ergebnis_und_sperrt_die_abstimmung():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": [
        _beratung("Ausschuss für Planen und Bauen", "2026-05-27",
                  "ungeändert beschlossen")]}
    kontext = sp.ergebnis_kontext(rec, [])
    assert "BERATUNGSFOLGE" in kontext
    assert "ungeändert beschlossen" in kontext
    assert "PROTOKOLLAUSZUG" not in kontext
    # Ohne Protokolltext kennt niemand das Stimmenverhältnis.
    assert "kein Abstimmungsergebnis" in kontext


def test_kein_kontext_ohne_jede_evidenz():
    rec = {"vorlagenart": "Beschlussvorlage",
           "beratungen": [_beratung("Rat", "2026-06-02", "Entscheidung")]}
    assert sp.ergebnis_kontext(rec, []) is None


def test_nur_erwaehnung_im_protokoll_ist_keine_evidenz():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": []}
    assert sp.ergebnis_kontext(rec, [
        _fundstelle("2026-05-07", "Rat", "TOP 3 Anfragen ... VO/2026/7",
                    ergebnis=False)]) is None


def test_protokoll_prompt_nur_fuer_beschlussvorlagen():
    assert sp.PROMPTS_PROTOKOLL["Beschlussvorlage"] is sp.BESCHLUSS_PROTOKOLL_PROMPT
    assert "Antrag" not in sp.PROMPTS_PROTOKOLL


def test_fingerprint_aendert_sich_bei_neuer_station_und_bei_spaetem_protokoll():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": [
        _beratung("Fachausschuss", "2026-05-07", "ungeänderte Empfehlung")]}
    ohne = sp.ergebnis_fingerprint(rec, [])
    mit_protokoll = sp.ergebnis_fingerprint(rec, [
        _fundstelle("2026-05-07", "Fachausschuss", "Zu 5 ... Beschluss: ...")])
    rec_spaeter = {"vorlagenart": "Beschlussvorlage", "beratungen":
                   rec["beratungen"] + [_beratung("Rat", "2026-06-02",
                                                  "ungeändert beschlossen")]}
    assert ohne != mit_protokoll
    assert sp.ergebnis_fingerprint(rec_spaeter, []) != ohne
    # Gleiche Lage -> gleicher Fingerprint (sonst regeneriert die Pipeline endlos).
    assert sp.ergebnis_fingerprint(rec, []) == ohne


def test_build_input_haengt_den_kontext_hinter_den_volltext():
    eingabe = sp.build_input("VOLLTEXT", prompt="ROLLE", kontext="KONTEXTBLOCK")
    assert eingabe.startswith("ROLLE")
    assert eingabe.index("VOLLTEXT") < eingabe.index("KONTEXTBLOCK")
    assert eingabe.index(sp.INPUT_SUFFIX) < eingabe.index("KONTEXTBLOCK")


def test_kontext_nimmt_nur_die_letzten_stationen():
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": []}
    viele = [_fundstelle(f"2026-0{i}-01", f"Gremium {i}", f"Zu {i} Beschluss: X{i}")
             for i in range(1, 6)]
    kontext = sp.ergebnis_kontext(rec, viele)
    assert kontext.count("PROTOKOLLAUSZUG (") == sp.MAX_FUNDSTELLEN
    assert "X5" in kontext and "X1" not in kontext   # die JÜNGSTEN gewinnen


def test_kontext_verbietet_das_reden_ueber_die_quelle():
    # Beobachtet im Backfill: "Der Rat hat X beraten, der konkrete Beschluss ist
    # im Auszug aber nicht festgehalten." Das Modell soll über den Sachverhalt
    # berichten, nie über das Material, das es dafür bekommen hat.
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": []}
    mit = sp.ergebnis_kontext(rec, [
        _fundstelle("2026-05-07", "Rat", "Zu 5 ... Beschluss: X")])
    ohne = sp.ergebnis_kontext(
        {"vorlagenart": "Beschlussvorlage", "beratungen": [
            _beratung("Rat", "2026-05-27", "vertagt")]}, [])
    for kontext in (mit, ohne):
        assert "nie über dieses Material" in kontext


def test_kontext_trennt_den_abgedruckten_vorschlag_vom_ergebnis():
    # Im Backfill vom 2026-08-21 gemessen: 28 von 661 Zusammenfassungen mit
    # Protokollauszug blieben im Planungsmodus ("Der Rat soll ... ernennen"),
    # obwohl das Protokoll vorlag. Ursache ist kein Datenfehler — die Protokolle
    # drucken den Beschlussvorschlag der Vorlage WÖRTLICH ab, bevor sie die
    # Abstimmung protokollieren ("Beschlussvorschlag: Der Rat beschliesst, Herrn
    # X zu ernennen. ... Abstimmungsergebnis: einstimmig"). Das Modell las den
    # Vorschlag als Absicht und hörte davor auf. Der Rahmen muss den Unterschied
    # benennen, sonst hilft ihm die Chronologie-Regel allein nicht.
    rec = {"vorlagenart": "Beschlussvorlage", "beratungen": []}
    kontext = sp.ergebnis_kontext(rec, [
        _fundstelle("2026-06-18", "Rat",
                    "TOP 9 Ernennung ... Beschlussvorschlag: Der Rat der Stadt "
                    "beschließt, Herrn Markus Probst zu ernennen. "
                    "Abstimmungsergebnis: einstimmig")])
    assert "abgedruckt" in kontext, "der Rahmen muss den Abdruck benennen"
    # Der Hinweis gilt nur dort, wo Protokolltext vorliegt: ohne ihn gibt es
    # keinen abgedruckten Vorschlag, den man verwechseln könnte.
    ohne = sp.ergebnis_kontext(
        {"vorlagenart": "Beschlussvorlage",
         "beratungen": [_beratung("Rat", "2026-05-27", "vertagt")]}, [])
    assert "abgedruckt" not in ohne


def test_input_prefix_erklaert_die_markup_marken_und_verbietet_ihr_echo():
    """Der Volltext kommt seit dem Markup-Sidecar mit Marken.

    Ohne Legende stünden für das Modell unerklärte eckige Klammern im Text —
    und ohne das Echo-Verbot gäbe es sie wörtlich zurück, wo sie niemand mehr
    dem Input zuordnet. Die Legende steht im INPUT_PREFIX und nicht in einem
    einzelnen Rollen-Prompt, weil sie für jede Vorlagenart gilt und über
    data/summary-prompt.json ohne Frontend-Deploy mitwandert.
    """
    p = sp.INPUT_PREFIX
    assert "[fett]" in p and "[gestrichen]" in p
    # Für ein Dokument ohne Auszeichnung muss die Legende trotzdem wahr sein.
    assert "kann" in p
    # Die Legende gehört vor den Volltext, nicht dahinter.
    assert p.index("[gestrichen]") < p.index("=== VOLLTEXT START ===")


def test_markup_legende_steuert_die_fettung_positiv():
    """Die Legende darf die Pflicht-Fettung der AUSGABE nicht miterschlagen.

    Gemessener Schaden: die erste Fassung sagte „uebernimm keine Fettung aus
    dem Eingabetext". Eine Verbotsformulierung zieht das Verbotene in den
    Kontext — von 72 neu erzeugten Zusammenfassungen kamen 19 ganz ohne
    Fettung zurueck, obwohl Regel 5 sie zwingend verlangt und das Frontend sie
    rendert. Die Legende muss das Weitergelten der Regel deshalb POSITIV
    aussprechen und darf die Wortfolge „keine Fettung" nicht enthalten.
    """
    l = sp.MARKUP_LEGENDE
    assert "keine Fettung" not in l
    assert "Fettungsregel" in l
    # Was die Ausgabe NICHT tragen darf, sind die Marken — das bleibt erlaubt
    # zu sagen, weil es kein Verbot der Fettung ist.
    assert "[fett]" in l and "[gestrichen]" in l


def test_jeder_registrierte_prompt_verlangt_die_pflicht_fettung():
    """Die Einzig-Fettung ist eine Regel — also gilt sie für jeden registrierten Prompt.

    Gemessener Anlass (2026-09-16): ein Prompt ohne jede Fettungsregel
    lieferte 1.000 von 1.000 Zusammenfassungen ohne Fettung, während
    Beschlussvorlagen bei 1 von 342 und Änderungsanträge bei 0 von 78 lagen.
    Das Frontend rendert die Fettung als Lese-Einstieg; fehlt sie, ist der
    Eintrag optisch tot.

    Der Test bindet die Regel an die Registries statt an eine Liste von
    Konstanten: ein neuer Prompt erbt sie damit automatisch, statt sie
    stillschweigend wieder auszulassen. Geprüft werden ALLE Registries
    (sp.REGISTRIES) — dieselbe Vorlagenart wechselt im Lauf ihres Lebens von PROMPTS zu
    PROMPTS_PROTOKOLL, und der Protokoll-Prompt speist dieselbe Anzeige.
    Gleiche Schleife wie in test_summary_gebiete.py.
    """
    alle = [e for reg in sp.REGISTRIES for e in reg.items()]
    assert len(alle) == 5, "Registry-Umfang geändert, Docstring nachziehen"
    for art, p in alle:
        assert "ein einziges" in p and "Fettung" in p, (
            f"{art}: kein Pflicht-Fettungs-Satz im Prompt")


# --- Kopfzeile aus dem Index (seit 2026-09-23) ---------------------------------
# Viele Papiere nennen ihre Kommune nicht (manche Berichtsvorlagen tragen nur
# den Ausschuss im Kopf); ohne Angabe

# schrieb das Modell "Stadtverwaltung" für eine Gemeinde.

def test_kopf_fuer_nennt_kommune_und_ausgeschriebenes_datum():
    rec = {"kommune": "Gemeinde Beispielhausen", "stadt": "Beispielhausen",
           "freigabedatum": "2026-09-10"}
    assert sp.kopf_fuer(rec) == ("\n\nKommune: Gemeinde Beispielhausen"
                                 "\nDatum der Vorlage: 10. September 2026")


def test_kopf_fuer_faellt_auf_stadt_zurueck_und_laesst_fehlendes_weg():
    assert sp.kopf_fuer({"stadt": "Belm"}) == "\n\nKommune: Belm"
    assert sp.kopf_fuer({}) == ""


def test_build_input_setzt_den_kopf_vor_den_volltext_rahmen():
    out = sp.build_input("DER VOLLTEXT", prompt="ROLLE", kopf="\n\nKommune: Belm")
    assert out.startswith("ROLLE\n\nKommune: Belm" + sp.INPUT_PREFIX)
    assert out.index("Kommune: Belm") < out.index("DER VOLLTEXT")


def test_kopf_fuer_ergaenzt_die_gebietskoerperschaft_wo_der_index_sie_nicht_nennt(monkeypatch):
    # Der Index führt eine Kommune als "Musterhagen"; mit bloßem Ortsnamen im
    # Kopf schrieb gpt-5.4-mini weiter "Stadtverwaltung Musterhagen".
    monkeypatch.setitem(sp.KOMMUNEN_AMTLICH, "musterhagen", "Gemeinde Musterhagen")
    rec = {"slug": "musterhagen", "kommune": "Musterhagen"}
    assert sp.kopf_fuer(rec) == "\n\nKommune: Gemeinde Musterhagen"
    # Ein Amtsportal nennt seine Gemeinde selbst, das bleibt unangetastet.
    rec = {"slug": "amtprobe", "kommune": "Gemeinde Musterdorf"}
    assert sp.kopf_fuer(rec) == "\n\nKommune: Gemeinde Musterdorf"


def test_kommunen_amtlich_nennt_immer_die_koerperschaft(monkeypatch):
    monkeypatch.setitem(sp.KOMMUNEN_AMTLICH, "musterhagen", "Gemeinde Musterhagen")
    assert sp.KOMMUNEN_AMTLICH
    for slug, name in sp.KOMMUNEN_AMTLICH.items():
        assert name.startswith(("Gemeinde ", "Stadt ")), (slug, name)
