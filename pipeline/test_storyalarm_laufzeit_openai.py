"""OpenAI-Laufzeit des Recherche-Agenten mit aufgezeichneten Antworten (kein Netz).

Format der Antworten: Responses-API (`/v1/responses`). Chat Completions nimmt
Function Tools mit `reasoning_effort` für gpt-6-sol nicht an (HTTP 400 im
Probelauf 2026-10-12)."""
import copy
import json

import pytest

import llm
import openai_client
import s3util
import storyalarm_laufzeit_openai as lo
import storyalarm_recherche as rc

AUFTRAG = {"id": "k-1", "modus": "neu", "prompt_version": 1, "system": "SYS", "user": "USER",
           "schema": rc.DOSSIER_SCHEMA, "eingabe": {}}
DOSSIER = {"titel": "T", "belege": []}


def antwort(content=None, tool_calls=None, prompt=1000, completion=200, status="completed", cached=0):
    output = [{"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "gAAA"}]
    output += tool_calls or []
    if content is not None:
        output.append({"type": "message", "id": "msg_1", "role": "assistant", "status": status,
                       "content": [{"type": "output_text", "text": content, "annotations": []}]})
    return {"model": "gpt-6-sol-2026-08-01", "status": status,
            "incomplete_details": {"reason": "max_output_tokens"} if status == "incomplete" else None,
            "output": output,
            "usage": {"input_tokens": prompt, "output_tokens": completion,
                      "input_tokens_details": {"cached_tokens": cached},
                      "output_tokens_details": {"reasoning_tokens": completion // 2}}}


def werkzeugruf(i, name="suche", **args):
    if name == "suche":
        args = {"q": "Linden", "slug": None, "von": None, "bis": None, "limit": None, **args}
    return {"type": "function_call", "id": f"fc_{i}", "call_id": f"call_{i}", "name": name,
            "arguments": json.dumps(args), "status": "completed"}


class FakePost:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.payloads = []
        self.urls = []

    def __call__(self, payload, *, timeout, error_cls, url=None):
        self.payloads.append(copy.deepcopy(payload))
        self.urls.append(url)
        if not self.antworten:
            raise AssertionError("mehr Aufrufe als aufgezeichnet")
        a = self.antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class FakeWerkzeuge:
    def __init__(self):
        self.aufrufe = []

    def aufruf(self, name, args):
        self.aufrufe.append((name, args))
        return {"abfrage": f"suche {args.get('q')}", "treffer_gesamt": 0, "treffer": []}


def laufzeit(post):
    return lo.OpenAILaufzeit(post_chat=post, modell="gpt-6-sol", effort="high", log=lambda *a: None)


def test_stelle_steht_in_llm_mit_preis():
    assert llm.STELLEN["storyalarm_recherche"] == ("gpt-6-sol", "high")
    assert "gpt-6-sol" in llm.PREISE_JE_M


def test_modell_ueber_env_ueberschreibbar(monkeypatch):
    monkeypatch.setattr(s3util, "_ENV", {"OPENAI_MODEL_STORYALARM_RECHERCHE": "gpt-6-luna",
                                         "OPENAI_EFFORT_STORYALARM_RECHERCHE": "medium"})
    lz = lo.OpenAILaufzeit(post_chat=FakePost([]))
    assert (lz.modell, lz.effort) == ("gpt-6-luna", "medium")


def test_budget_aus_env():
    assert lo.budget_aus_env({}) == {"max_aufrufe": 25, "max_input_tokens": 150000}
    assert lo.budget_aus_env({"STORYALARM_RECHERCHE_MAX_AUFRUFE": "5",
                              "STORYALARM_RECHERCHE_MAX_INPUT_TOKENS": "9000"}) == \
        {"max_aufrufe": 5, "max_input_tokens": 9000}


def test_post_chat_nimmt_die_responses_url_mit_failover():
    gesehen = []

    class R:
        status_code = 200
        text = "{}"

        def json(self):
            return {"ok": True}

    def post(url, **kw):
        gesehen.append(url)
        return R()
    openai_client.post_chat({}, timeout=5, error_cls=RuntimeError, keys=["k"], post=post,
                            url=openai_client.RESPONSES_URL)
    openai_client.post_chat({}, timeout=5, error_cls=RuntimeError, keys=["k"], post=post)
    assert gesehen == [openai_client.RESPONSES_URL, openai_client.API_URL]


def test_kosten_aus_usage_und_preisliste():
    # gpt-6-sol: 2 $ je 1M Eingabe, 10 $ je 1M Ausgabe
    assert lo.kosten_usd("gpt-6-sol", {"prompt_tokens": 100000, "completion_tokens": 10000}) == pytest.approx(0.3)
    assert lo.kosten_usd("gpt-6-sol-2026-08-01", {"prompt_tokens": 1_000_000, "completion_tokens": 0}) == 2.0


def test_werkzeugschleife_bis_zum_dossier():
    post = FakePost([antwort(tool_calls=[werkzeugruf(1), werkzeugruf(2, "lies", docid="d", von=None, bis=None)]),
                     antwort(content=json.dumps(DOSSIER))])
    w = FakeWerkzeuge()
    r = laufzeit(post).fuehre_aus(AUFTRAG, w, {"max_aufrufe": 25, "max_input_tokens": 150000})
    assert r["dossier"] == DOSSIER and r["abbruch"] is None
    assert [n for n, _ in w.aufrufe] == ["suche", "lies"]
    assert w.aufrufe[1][1] == {"docid": "d", "von": None, "bis": None}
    erster, zweiter = post.payloads
    assert post.urls == [openai_client.RESPONSES_URL] * 2
    assert erster["model"] == "gpt-6-sol" and erster["reasoning"] == {"effort": "high"}
    assert erster["text"]["format"]["type"] == "json_schema" and erster["text"]["format"]["strict"] is True
    assert {t["name"] for t in erster["tools"]} == {"suche", "lies", "vorlage", "beschluss", "personen"}
    assert all(t["type"] == "function" and t["strict"] is True for t in erster["tools"])
    assert erster["instructions"] == "SYS" and erster["input"] == [{"role": "user", "content": "USER"}]
    # Zustandslos: Reasoning wird verschlüsselt mitgegeben, nichts bleibt bei OpenAI liegen.
    assert erster["store"] is False and "reasoning.encrypted_content" in erster["include"]
    assert [i["type"] for i in zweiter["input"][1:4]] == ["reasoning", "function_call", "function_call"]
    ausgaben = [i for i in zweiter["input"] if i.get("type") == "function_call_output"]
    assert [i["call_id"] for i in ausgaben] == ["call_1", "call_2"]
    assert r["aufrufe"] == 2 and r["usage"]["prompt_tokens"] == 2000
    assert r["kosten_usd"] == pytest.approx(lo.kosten_usd("gpt-6-sol", r["usage"]))
    assert r["laufzeit"] == "openai" and r["modell"] == "gpt-6-sol"
    assert len(r["runden"]) == 2 and r["runden"][0]["werkzeuge"] == ["suche", "lies"]


def test_werkzeugdeckel_erzwingt_den_abschluss():
    post = FakePost([antwort(tool_calls=[werkzeugruf(1), werkzeugruf(2), werkzeugruf(3)]),
                     antwort(content=json.dumps(DOSSIER))])
    w = FakeWerkzeuge()
    r = laufzeit(post).fuehre_aus(AUFTRAG, w, {"max_aufrufe": 2, "max_input_tokens": 150000})
    assert len(w.aufrufe) == 2
    antworten = [i for i in post.payloads[1]["input"] if i.get("type") == "function_call_output"]
    assert len(antworten) == 3 and "deckel" in json.loads(antworten[2]["output"])["fehler"]
    assert post.payloads[1]["tool_choice"] == "none"
    assert r["dossier"] == DOSSIER and r["abbruch"] is None and r["erzwungen"] is True


def test_tokenbudget_erzwingt_abschluss_und_bricht_ohne_dossier_ab():
    post = FakePost([antwort(tool_calls=[werkzeugruf(1)], prompt=600),
                     antwort(content="Ich bräuchte noch mehr Zeit.", prompt=700)])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {"max_aufrufe": 25, "max_input_tokens": 1500})
    assert post.payloads[1]["tool_choice"] == "none"
    assert r["dossier"] is None and r["abbruch"] == "budget"
    assert len(post.payloads) == 2
    assert r["kosten_usd"] > 0


def test_ueberzogenes_budget_bekommt_genau_einen_abschluss():
    # Probelauf Nr. 1: 25 Werkzeugaufrufe und 120.000 Tokens bezahlt, dann ohne
    # Abschluss abgebrochen. Ein Abschluss läuft deshalb immer.
    post = FakePost([antwort(tool_calls=[werkzeugruf(1)], prompt=2000),
                     antwort(content=json.dumps(DOSSIER), prompt=2100)])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {"max_aufrufe": 25, "max_input_tokens": 1500})
    assert post.payloads[1]["tool_choice"] == "none"
    assert r["dossier"] == DOSSIER and r["abbruch"] is None


def test_nach_gescheitertem_abschluss_ueber_budget_ist_schluss():
    post = FakePost([antwort(tool_calls=[werkzeugruf(1)], prompt=2000),
                     antwort(content="Prosa", prompt=2100)])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {"max_aufrufe": 25, "max_input_tokens": 1500})
    assert len(post.payloads) == 2 and r["dossier"] is None and r["abbruch"] == "budget"


def test_wachsende_eingabe_erzwingt_den_abschluss_rechtzeitig():
    # 10k, 40k: die nächste Runde läge bei 70k, 50k + 70k + 100k > 150k -> Abschluss jetzt.
    post = FakePost([antwort(tool_calls=[werkzeugruf(1)], prompt=10000),
                     antwort(tool_calls=[werkzeugruf(2)], prompt=40000),
                     antwort(content=json.dumps(DOSSIER), prompt=70000)])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {"max_aufrufe": 25, "max_input_tokens": 150000})
    assert [p["tool_choice"] for p in post.payloads] == ["auto", "auto", "none"]
    assert r["dossier"] == DOSSIER and r["usage"]["prompt_tokens"] <= 150000


def test_abschlusszwang_bei_prosa_statt_json():
    post = FakePost([antwort(content="Hier ist meine Einschätzung in Worten."),
                     antwort(content=json.dumps(DOSSIER))])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {})
    assert r["dossier"] == DOSSIER
    zweiter = post.payloads[1]
    assert zweiter["tool_choice"] == "none"
    assert zweiter["input"][-1]["role"] == "user" and "JSON" in zweiter["input"][-1]["content"]


def test_abgeschnittene_antwort_zaehlt_als_ohne_dossier():
    post = FakePost([antwort(content='{"titel": "T", "bel', status="incomplete"),
                     antwort(content='{"titel": ', status="incomplete")])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {})
    assert r["dossier"] is None and r["abbruch"] == "kein Dossier"


def test_api_fehler_wird_abbruch_nicht_ausnahme():
    post = FakePost([llm.LLMError("alle OpenAI-Keys erschoepft; letzter: HTTP 500")])
    r = laufzeit(post).fuehre_aus(AUFTRAG, FakeWerkzeuge(), {})
    assert r["dossier"] is None and r["abbruch"].startswith("fehler")
