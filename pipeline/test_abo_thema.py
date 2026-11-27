"""Bändigung der Modellausgabe — hier entscheidet sich die Abo-Qualität."""

import abo_prompts
import abo_regel
import abo_thema

KATALOG = [{"slug": "bersenbrueck", "orte": ["Bersenbrück", "Gemeinde Gehrde"]},
           {"slug": "melle", "orte": ["Stadt Melle"]}]


def test_erfundene_portale_fliegen_raus():
    # Modelle erfinden Slugs ("bersenbrueck-stadt"). Ein erfundener Slug würde
    # das Abo dauerhaft leer laufen lassen, ohne dass es jemand merkt.
    regel = abo_thema.normalisiere_regel(
        {"slugs": ["bersenbrueck", "bersenbrueck-stadt", "wolfsburg"],
         "any_of": [["grundschul"]]}, KATALOG)
    assert regel["slugs"] == ["bersenbrueck"]


def test_terme_werden_normalisiert_und_zu_kurze_verworfen():
    # "am" ist Rauschen und fliegt; "OGS" ist ein echter Schulbegriff und bleibt.
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["Grundschule", "Schulzentrum", "am", "OGS"]]}, KATALOG)
    assert regel["any_of"] == [["ogs", "grundschule", "schulzentrum"]]


def test_umlaute_bleiben_erhalten_und_matchen_trotzdem():
    # Gespeichert wird die natürliche Schreibweise (die Volltextsuche braucht
    # sie so), gefaltet wird erst beim Vergleich - beidseitig.
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["Grünfläch", "Straßenausbau"]]}, KATALOG)
    assert regel["any_of"] == [["grünfläch", "straßenausbau"]]
    hay = abo_regel.haystack({"betreff": "Pflege der Grünflächen"})
    assert abo_regel.term_trifft(regel["any_of"][0][0], hay)


def test_redundante_terme_werden_zusammengefasst():
    # "grundschul" deckt "grundschulneubau" bereits ab (Substring-Matching).
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["grundschulneubau", "grundschul", "grundschulgebaeude"]]},
        KATALOG)
    assert regel["any_of"] == [["grundschul"]]


def test_ausschluss_der_die_suche_selbst_trifft_wird_verworfen():
    # Ein "not", das einen gesuchten Begriff enthält, macht das Abo blind.
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["grundschul"]], "not": ["grundschulsanierung", "kindergart"]},
        KATALOG)
    assert regel["not"] == ["kindergart"]


def test_leere_gruppen_verschwinden():
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["windpark"], [], ["ab", "zu"]]}, KATALOG)
    assert regel["any_of"] == [["windpark"]]


def test_katalog_fasst_samtgemeinde_zusammen():
    katalog = abo_thema.kommunen_katalog([
        {"slug": "bersenbrueck", "kommune": "Bersenbrück", "stadt": "Bersenbrück"},
        {"slug": "bersenbrueck", "kommune": "Gemeinde Gehrde", "stadt": "Bersenbrück"},
    ])
    assert katalog == [{"slug": "bersenbrueck",
                        "orte": ["Bersenbrück", "Gemeinde Gehrde"]}]


def test_umlaut_dubletten_fliegen_raus():
    # Das Modell schreibt denselben Begriff gern zweimal, einmal mit Umlaut und
    # einmal in der ue-Ersatzschreibung. Für die Suche ist das dieselbe Regel
    # (abo_regel.term_trifft faltet beide Seiten), in der Anzeige stehen zwei
    # Chips, die dasselbe sagen. Bleiben darf die natürliche Schreibweise: nur
    # sie findet über den FTS-Index auch Kandidaten (s. _saubere_terme).
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["am mühlenteich", "am muehlenteich",
                     "tsv luettdorf", "tsv lüttdorf"]]}, KATALOG)
    assert regel["any_of"] == [["tsv lüttdorf", "am mühlenteich"]]


def test_orte_ohne_umlaut_dublette():
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["stadion"]], "orte": ["Lüttdorf", "Luettdorf"]}, KATALOG)
    assert regel["orte"] == ["lüttdorf"]


def test_ausschluss_trifft_gesuchten_begriff_auch_ueber_umlaute():
    # "gruenflaech" und "grünfläch" sind dieselbe Suche - der Ausschluss würde
    # das Abo blind machen, auch wenn er anders geschrieben ist.
    regel = abo_thema.normalisiere_regel(
        {"any_of": [["grünfläch"]], "not": ["gruenflaechenplan", "kindergart"]},
        KATALOG)
    assert regel["not"] == ["kindergart"]


# --------------------------------------------------------------------------
# Nachschaerfen: das Modell schreibt den SATZ mit fort
# --------------------------------------------------------------------------
#
# Der Satz ist die Urteilsgrundlage (abo_service._urteile gibt dem Modell den
# Satz, nicht die Regel). Wer die Regel per Aenderungswunsch umbaut, ohne den
# Satz mitzuziehen, laesst Vorfilter und Urteil auseinanderlaufen: der Filter
# sucht das Neue, das Urteil verwirft es wieder.


class FakeLLM:
    """Merkt sich das benutzte Schema und liefert eine feste Rohantwort."""

    def __init__(self, roh):
        self.roh = roh
        self.schema = None
        self.user = None

    def __call__(self, system, user, schema=None, **kw):
        self.schema = schema
        self.user = user
        return dict(self.roh)


def test_anlage_uebernimmt_den_satz_des_redakteurs_unveraendert():
    # Ohne Aenderungswunsch gibt es nichts fortzuschreiben. Selbst wenn das
    # Modell ungefragt ein Satz-Feld liefert, bleibt der Satz des Redakteurs
    # stehen - er ist die Wahrheit ueber seine Absicht.
    llm = FakeLLM({"titel": "Freibad", "any_of": [["freibad"]],
                   "satz": "vom Modell erfunden"})
    regel = abo_thema.regel_aus_satz("Was wird aus dem Freibad?", KATALOG, llm=llm)
    assert regel["satz"] == "Was wird aus dem Freibad?"
    assert llm.schema is abo_prompts.REGEL_SCHEMA


def test_nachschaerfen_uebernimmt_den_fortgeschriebenen_satz():
    llm = FakeLLM({"titel": "Freibad", "any_of": [["freibad"]],
                   "satz": "Was wird aus dem Freibad, ohne Hallenbad?"})
    regel = abo_thema.regel_aus_satz(
        "Was wird aus dem Freibad?", KATALOG, llm=llm,
        bisher={"any_of": [["freibad", "hallenbad"]]}, hinweis="Hallenbad raus")
    assert regel["satz"] == "Was wird aus dem Freibad, ohne Hallenbad?"
    assert llm.schema is abo_prompts.REGEL_SCHEMA_MIT_SATZ


def test_leerer_modellsatz_faellt_auf_den_alten_zurueck():
    # Lieber der alte Satz als gar keiner: ohne Satz urteilt der Betrieb
    # gegen nichts und meldet entweder alles oder nichts.
    llm = FakeLLM({"titel": "Freibad", "any_of": [["freibad"]], "satz": "   "})
    regel = abo_thema.regel_aus_satz("Was wird aus dem Freibad?", KATALOG,
                                     llm=llm, bisher={"any_of": [["freibad"]]},
                                     hinweis="Hallenbad raus")
    assert regel["satz"] == "Was wird aus dem Freibad?"


def test_fortgeschriebener_satz_ist_eine_reine_funktion():
    assert abo_thema.fortgeschriebener_satz("alt", " neu  formuliert ") == "neu formuliert"
    assert abo_thema.fortgeschriebener_satz("alt", "") == "alt"
    assert abo_thema.fortgeschriebener_satz("alt", None) == "alt"
    # Ein ausuferndes Modell darf die Urteilsgrundlage nicht zum Aufsatz machen.
    lang = "x" * (abo_thema.SATZ_MAX + 50)
    assert len(abo_thema.fortgeschriebener_satz("alt", lang)) == abo_thema.SATZ_MAX


def test_nachschaerf_prompt_nennt_den_urspruenglichen_satz():
    # Ohne den Original-Satz im Prompt kann das Modell ihn nicht fortschreiben -
    # im Regel-JSON steht er nicht zwingend drin.
    user = abo_prompts.regel_user("Was wird aus dem Freibad?", KATALOG,
                                  "Hallenbad raus", {"any_of": [["freibad"]]})
    assert "Was wird aus dem Freibad?" in user
    assert "satz" in user.lower()


def test_das_basis_schema_bleibt_ohne_satz():
    # Der Anlage-Pfad soll sich nicht aendern: sein Schema ist unberuehrt.
    assert "satz" not in abo_prompts.REGEL_SCHEMA["properties"]
    assert "satz" in abo_prompts.REGEL_SCHEMA_MIT_SATZ["properties"]
    assert "satz" in abo_prompts.REGEL_SCHEMA_MIT_SATZ["required"]


# --- Modell und Denk-Tiefe (Messung 2026-09-24, themen-abo-plan §12.6) ------

import llm  # noqa: E402
import s3util  # noqa: E402


def _regel_payload(monkeypatch, env: dict) -> dict:
    """Payload, den `regel_aus_satz` ohne injizierten Aufruf an OpenAI schickt."""
    monkeypatch.setattr(s3util, "_ENV", {"ABO_LLM": "openai", **env})
    seen = {}

    def post_chat(payload, **kw):
        seen.update(payload)
        return {"choices": [{"finish_reason": "stop", "message": {
            "content": '{"begriffe": [["schwimmbad"]], "orte": [], "arten": []}'}}]}

    monkeypatch.setattr(llm.openai_client, "post_chat", post_chat)
    abo_thema.regel_aus_satz("Schwimmbad Fürstenau", [])
    return seen


def test_regel_laeuft_auf_luna_mit_mittlerem_denken(monkeypatch):
    p = _regel_payload(monkeypatch, {})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")


def test_regel_eigene_env_schlaegt_default(monkeypatch):
    p = _regel_payload(monkeypatch, {"OPENAI_MODEL_REGEL": "gpt-5.4-mini",
                                     "OPENAI_EFFORT_REGEL": "low"})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-5.4-mini", "low")
