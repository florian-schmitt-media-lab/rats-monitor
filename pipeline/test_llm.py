"""Tests für llm.py — reine Funktionen (extract_json, Prompt-/Argv-Bau,
Backend-Wahl) plus die beiden Backends mit gemocktem CLI/HTTP.

Kein Netz, kein echter `claude`-Prozess: subprocess.run und
openai_client.post_chat werden injiziert bzw. gemonkeypatcht.
"""

import json
import subprocess

import pytest

import abo_prompts
import llm
import s3util


# --------------------------------------------------------------------------
# extract_json — die wichtigste Funktion (Modelle liefern selten nacktes JSON)
# --------------------------------------------------------------------------

def test_extract_json_nacktes_objekt():
    assert llm.extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_mit_umgebendem_whitespace():
    assert llm.extract_json('\n\n  {"a": 1}\n  ') == {"a": 1}


def test_extract_json_umlaute_bleiben_erhalten():
    assert llm.extract_json('{"stadt": "Musterstadt"}') == {"stadt": "Musterstadt"}


def test_extract_json_json_fence():
    text = '```json\n{"ok": true}\n```'
    assert llm.extract_json(text) == {"ok": True}


def test_extract_json_fence_ohne_sprache():
    assert llm.extract_json('```\n{"ok": true}\n```') == {"ok": True}


def test_extract_json_fence_mit_prosa_davor_und_danach():
    text = ('Klar, hier das Ergebnis:\n\n```json\n{"treffer": 2}\n```\n\n'
            'Sag Bescheid, wenn du mehr brauchst.')
    assert llm.extract_json(text) == {"treffer": 2}


def test_extract_json_prosa_ohne_fence():
    text = 'Ergebnis: {"a": 1, "b": [1, 2]} — fertig.'
    assert llm.extract_json(text) == {"a": 1, "b": [1, 2]}


def test_extract_json_verschachtelte_objekte():
    text = 'x {"a": {"b": {"c": 3}}, "d": 4} y'
    assert llm.extract_json(text) == {"a": {"b": {"c": 3}}, "d": 4}


def test_extract_json_geschweifte_klammern_im_string():
    # } im String darf das Objekt NICHT schließen.
    text = 'Antwort: {"text": "Vorlage } mit { Klammern", "n": 1}'
    assert llm.extract_json(text) == {"text": "Vorlage } mit { Klammern", "n": 1}


def test_extract_json_escapte_quotes_im_string():
    text = r'{"zitat": "Er sagte \"nein\" } dazu"}'
    assert llm.extract_json(text) == {"zitat": 'Er sagte "nein" } dazu'}


def test_extract_json_prosa_klammer_die_kein_json_ist():
    # Erster {...}-Kandidat ist kein JSON -> weitersuchen statt aufgeben.
    text = 'Nutze { } als Platzhalter. Ergebnis: {"a": 1}'
    assert llm.extract_json(text) == {"a": 1}


def test_extract_json_leeres_objekt_ist_gueltig_wenn_einziger_fund():
    assert llm.extract_json('{}') == {}


def test_extract_json_befuelltes_objekt_schlaegt_leeren_platzhalter():
    assert llm.extract_json('{} und dann {"a": 1}') == {"a": 1}


def test_extract_json_nimmt_das_erste_gueltige_objekt():
    text = '{"a": 1}\n{"b": 2}'
    assert llm.extract_json(text) == {"a": 1}


def test_extract_json_zeilenumbrueche_im_objekt():
    text = '```json\n{\n  "a": 1,\n  "b": "zwei"\n}\n```'
    assert llm.extract_json(text) == {"a": 1, "b": "zwei"}


def test_extract_json_liste_ist_kein_objekt():
    with pytest.raises(llm.LLMError):
        llm.extract_json('[1, 2, 3]')


def test_extract_json_objektliste_wirft_statt_erstes_element_zu_liefern():
    # Klassischer Fehlmodus: Modell liefert das nackte Array. Still das erste
    # Element zurückzugeben wäre eine stillschweigend gekürzte Antwort.
    with pytest.raises(llm.LLMError):
        llm.extract_json('[{"a": 1}, {"b": 2}]')


def test_extract_json_objektliste_im_fence_wirft():
    with pytest.raises(llm.LLMError):
        llm.extract_json('```json\n[{"a": 1}, {"b": 2}]\n```')


def test_extract_json_skalar_ist_kein_objekt():
    with pytest.raises(llm.LLMError):
        llm.extract_json('42')


def test_extract_json_abgeschnittenes_objekt():
    with pytest.raises(llm.LLMError):
        llm.extract_json('{"a": 1, "b":')


def test_extract_json_reiner_fliesstext():
    with pytest.raises(llm.LLMError):
        llm.extract_json('Dazu kann ich nichts sagen.')


def test_extract_json_leer():
    with pytest.raises(llm.LLMError):
        llm.extract_json('')


def test_extract_json_none():
    with pytest.raises(llm.LLMError):
        llm.extract_json(None)


# --------------------------------------------------------------------------
# Backend-Wahl aus Env
# --------------------------------------------------------------------------

def _env(monkeypatch, **kw):
    monkeypatch.setattr(s3util, "_ENV", dict(kw))


def test_resolve_backend_default_ist_claude(monkeypatch):
    _env(monkeypatch)
    assert llm.resolve_backend() == "claude"


def test_resolve_backend_aus_env_openai(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai")
    assert llm.resolve_backend() == "openai"


def test_resolve_backend_env_leer_ist_default(monkeypatch):
    _env(monkeypatch, ABO_LLM="   ")
    assert llm.resolve_backend() == "claude"


def test_resolve_backend_normalisiert(monkeypatch):
    _env(monkeypatch, ABO_LLM=" OpenAI ")
    assert llm.resolve_backend() == "openai"


def test_resolve_backend_argument_schlaegt_env(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai")
    assert llm.resolve_backend("claude") == "claude"


def test_resolve_backend_unbekannt_wirft(monkeypatch):
    _env(monkeypatch, ABO_LLM="gemini")
    with pytest.raises(llm.LLMError):
        llm.resolve_backend()


# --------------------------------------------------------------------------
# Prompt-/Argv-Bau (Claude-CLI)
# --------------------------------------------------------------------------

def test_build_user_prompt_ohne_schema():
    assert llm.build_user_prompt("Fasse zusammen.") == "Fasse zusammen."


def test_build_user_prompt_mit_schema_haengt_klartext_anweisung_an():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    out = llm.build_user_prompt("Fasse zusammen.", schema=schema)
    assert out.startswith("Fasse zusammen.")
    assert "AUSSCHLIESSLICH" in out
    assert '"properties"' in out
    # Schema muss als gültiges JSON eingebettet sein (Umlaut-safe, nicht \uXXXX).
    assert json.dumps(schema, ensure_ascii=False, indent=2) in out


def test_cli_schema_entpackt_openai_wrapper():
    inner = {"type": "object", "properties": {"a": {"type": "string"}}}
    wrapper = {"name": "antwort", "strict": True, "schema": inner}
    assert llm.cli_schema(wrapper) == inner
    assert llm.cli_schema(inner) == inner


def test_cli_argv_grundgeruest(monkeypatch):
    _env(monkeypatch)
    argv = llm.cli_argv("Du bist Helfer.", "Was ist 1+1?")
    assert argv[0] == "claude"
    assert argv[1] == "-p"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--system-prompt") + 1] == "Du bist Helfer."
    assert "--json-schema" not in argv


def test_cli_argv_enthaelt_den_prompt_nicht(monkeypatch):
    # Prompt geht über stdin — sonst reißt ein Volltext das argv-Limit.
    _env(monkeypatch)
    langer_text = "Ratsvorlage " * 20000
    argv = llm.cli_argv("sys", langer_text)
    assert langer_text not in argv
    assert max(len(a) for a in argv) < 1000


def test_cli_argv_mit_schema_setzt_json_schema_flag(monkeypatch):
    _env(monkeypatch)
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    argv = llm.cli_argv("sys", "user", schema=schema)
    assert json.loads(argv[argv.index("--json-schema") + 1]) == schema


def test_cli_argv_modell_aus_env(monkeypatch):
    _env(monkeypatch, ABO_CLAUDE_MODEL="sonnet")
    argv = llm.cli_argv("sys", "user")
    assert argv[argv.index("--model") + 1] == "sonnet"


def test_cli_argv_ohne_modell_env_kein_model_flag(monkeypatch):
    _env(monkeypatch)
    assert "--model" not in llm.cli_argv("sys", "user")


# --------------------------------------------------------------------------
# Claude-CLI-Backend (subprocess injiziert)
# --------------------------------------------------------------------------

class _Proc:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout = stdout
        self.returncode = returncode
        self.stderr = stderr


def _cli_payload(result, **kw):
    data = {"type": "result", "subtype": "success", "is_error": False,
            "result": result}
    data.update(kw)
    return json.dumps(data)


def _run_ok(result, **kw):
    def run(argv, **_):
        return _Proc(_cli_payload(result, **kw))
    return run


def test_claude_backend_liest_result_feld(monkeypatch):
    _env(monkeypatch)
    out = llm.complete_json("sys", "user", backend="claude",
                            run=_run_ok('{"stadt": "Musterstadt"}'))
    assert out == {"stadt": "Musterstadt"}


def test_claude_backend_result_mit_fences(monkeypatch):
    _env(monkeypatch)
    out = llm.complete_json("sys", "user", backend="claude",
                            run=_run_ok('```json\n{"ok": true}\n```'))
    assert out == {"ok": True}


def test_claude_backend_nutzt_structured_output_wenn_vorhanden(monkeypatch):
    _env(monkeypatch)
    run = _run_ok("egal, kein JSON", structured_output={"a": 1})
    assert llm.complete_json("sys", "user", backend="claude", run=run) == {"a": 1}


def test_claude_backend_reicht_argv_und_stdin_durch(monkeypatch):
    _env(monkeypatch)
    seen = {}

    def run(argv, **kw):
        seen["argv"] = argv
        seen["kw"] = kw
        return _Proc(_cli_payload('{"a": 1}'))

    llm.complete_json("Du bist Helfer.", "Frage?", backend="claude", run=run)
    assert seen["argv"][0] == "claude"
    assert seen["kw"]["input"] == "Frage?"
    assert seen["kw"]["timeout"] == llm.CLI_TIMEOUT
    assert seen["kw"]["capture_output"] is True
    assert seen["kw"]["text"] is True


def test_claude_backend_schema_anweisung_geht_ueber_stdin(monkeypatch):
    _env(monkeypatch)
    seen = {}

    def run(argv, **kw):
        seen.update(kw)
        return _Proc(_cli_payload('{"a": 1}'))

    schema = {"type": "object", "properties": {"a": {"type": "number"}}}
    llm.complete_json("sys", "Frage?", backend="claude", schema=schema, run=run)
    assert "AUSSCHLIESSLICH" in seen["input"]
    assert '"properties"' in seen["input"]


def test_claude_backend_os_error_wirft(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        raise OSError("Argument list too long")

    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="claude", run=run)


def test_claude_backend_leeres_structured_output_faellt_auf_result(monkeypatch):
    _env(monkeypatch)
    run = _run_ok('{"a": 1}', structured_output={})
    assert llm.complete_json("sys", "user", backend="claude", run=run) == {"a": 1}


def test_claude_backend_nonzero_exit_wirft(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        return _Proc("", returncode=1, stderr="boom")

    with pytest.raises(llm.LLMError) as exc:
        llm.complete_json("sys", "user", backend="claude", run=run)
    assert "boom" in str(exc.value)


def test_claude_backend_timeout_wirft(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        raise subprocess.TimeoutExpired(cmd="claude", timeout=180)

    with pytest.raises(llm.LLMError) as exc:
        llm.complete_json("sys", "user", backend="claude", run=run)
    assert "Timeout" in str(exc.value)


def test_claude_backend_cli_fehlt_wirft(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        raise FileNotFoundError("claude")

    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="claude", run=run)


def test_claude_backend_unparsebare_cli_ausgabe_wirft(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        return _Proc("kein JSON")

    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="claude", run=run)


def test_claude_backend_is_error_wirft(monkeypatch):
    _env(monkeypatch)
    payload = json.dumps({"is_error": True, "subtype": "error_during_execution",
                          "result": "rate limit"})

    def run(argv, **kw):
        return _Proc(payload)

    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="claude", run=run)


def test_claude_backend_leeres_result_wirft(monkeypatch):
    _env(monkeypatch)
    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="claude", run=_run_ok(""))


def test_backend_default_ist_claude_ohne_env(monkeypatch):
    # Kein backend-Argument, kein ABO_LLM -> CLI-Pfad (nicht OpenAI).
    _env(monkeypatch)
    assert llm.complete_json("sys", "user", run=_run_ok('{"a": 1}')) == {"a": 1}


# --------------------------------------------------------------------------
# OpenAI-Backend (post_chat gemonkeypatcht)
# --------------------------------------------------------------------------

def _chat(content, finish_reason="stop", **msg_extra):
    msg = {"content": content}
    msg.update(msg_extra)
    return {"choices": [{"finish_reason": finish_reason, "message": msg}]}


def _patch_post(monkeypatch, response, seen=None):
    def post_chat(payload, *, timeout, error_cls, **kw):
        if seen is not None:
            seen["payload"] = payload
            seen["timeout"] = timeout
            seen["error_cls"] = error_cls
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(llm.openai_client, "post_chat", post_chat)


def test_openai_backend_parst_content(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai")
    _patch_post(monkeypatch, _chat('{"a": 1}'))
    assert llm.complete_json("sys", "user") == {"a": 1}


def test_openai_backend_content_mit_fences(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai")
    _patch_post(monkeypatch, _chat('```json\n{"a": 1}\n```'))
    assert llm.complete_json("sys", "user") == {"a": 1}


def test_openai_payload_folgt_projektmuster(monkeypatch):
    _env(monkeypatch)
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("Du bist Helfer.", "Frage?", backend="openai",
                      max_tokens=1234)
    p = seen["payload"]
    assert p["model"] == llm.DEFAULT_OPENAI_MODEL == "gpt-5.4-mini"
    assert p["reasoning_effort"] == "low"
    assert p["max_completion_tokens"] == 1234
    assert "temperature" not in p
    assert p["messages"] == [{"role": "system", "content": "Du bist Helfer."},
                             {"role": "user", "content": "Frage?"}]
    assert "response_format" not in p


def test_openai_modell_aus_env(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai", OPENAI_MODEL="gpt-5.4")
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("sys", "user")
    assert seen["payload"]["model"] == "gpt-5.4"


def test_openai_reasoning_effort_aus_env(monkeypatch):
    _env(monkeypatch, ABO_LLM="openai", OPENAI_REASONING_EFFORT="medium")
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("sys", "user")
    assert seen["payload"]["reasoning_effort"] == "medium"


def test_openai_schema_wird_json_schema_response_format(monkeypatch):
    _env(monkeypatch)
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": "x"}'), seen)
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    llm.complete_json("sys", "user", backend="openai", schema=schema)
    rf = seen["payload"]["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["schema"] == {
        "type": "object", "properties": {"a": {"type": "string"}},
        "additionalProperties": False, "required": ["a"]}
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["name"]


def test_openai_schema_wrapper_behaelt_namen_wird_aber_strikt(monkeypatch):
    _env(monkeypatch)
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": "x"}'), seen)
    inner = {"type": "object", "properties": {"a": {"type": "string"}}}
    wrapper = {"name": "entities", "strict": True, "schema": inner}
    llm.complete_json("sys", "user", backend="openai", schema=wrapper)
    js = seen["payload"]["response_format"]["json_schema"]
    assert js["name"] == "entities" and js["strict"] is True
    assert js["schema"]["additionalProperties"] is False


def _objekte(knoten):
    """Alle Objekt-Ebenen eines Schemas (für die strict-Prüfung)."""
    if isinstance(knoten, dict):
        if knoten.get("type") == "object":
            yield knoten
        for wert in list((knoten.get("properties") or {}).values()) + [
                knoten.get("items")]:
            yield from _objekte(wert)


@pytest.mark.parametrize("schema", [abo_prompts.REGEL_SCHEMA,
                                    abo_prompts.URTEIL_SCHEMA])
def test_echte_abo_schemas_gehen_strikt_raus(monkeypatch, schema):
    """OpenAI antwortet im strict-Modus mit HTTP 400 statt mit einer schlechten
    Antwort, wenn EINE Objekt-Ebene `additionalProperties: false` oder ein
    vollständiges `required` vermissen lässt. Das trifft dann jeden einzelnen
    Aufruf des Themen-Abos, nicht nur schwierige Fälle."""
    _env(monkeypatch)
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("sys", "user", backend="openai", schema=schema)
    raus = seen["payload"]["response_format"]["json_schema"]["schema"]
    ebenen = list(_objekte(raus))
    assert ebenen, "kein Objekt im Schema gefunden"
    for ebene in ebenen:
        assert ebene["additionalProperties"] is False
        assert sorted(ebene["required"]) == sorted(ebene["properties"])
    # Die Quelle bleibt unangetastet (sie geht so auch ans Claude-CLI).
    assert "additionalProperties" not in schema


def test_openai_abgeschnittene_antwort_wirft(monkeypatch):
    _env(monkeypatch)
    _patch_post(monkeypatch, _chat('{"a": 1}', finish_reason="length"))
    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="openai")


def test_openai_refusal_wirft(monkeypatch):
    _env(monkeypatch)
    _patch_post(monkeypatch, _chat("", refusal="nein"))
    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="openai")


def test_openai_ohne_choices_wirft(monkeypatch):
    _env(monkeypatch)
    _patch_post(monkeypatch, {"choices": []})
    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="openai")


def test_openai_fehler_propagiert_als_llmerror(monkeypatch):
    _env(monkeypatch)
    _patch_post(monkeypatch, llm.LLMError("keine Keys"))
    with pytest.raises(llm.LLMError):
        llm.complete_json("sys", "user", backend="openai")


def test_openai_bekommt_llmerror_als_error_cls(monkeypatch):
    _env(monkeypatch)
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("sys", "user", backend="openai")
    assert seen["error_cls"] is llm.LLMError


# --------------------------------------------------------------------------
# Batch
# --------------------------------------------------------------------------

def _echo_run(argv, **kw):
    return _Proc(_cli_payload(json.dumps({"echo": kw["input"]})))


def test_batch_haelt_reihenfolge(monkeypatch):
    _env(monkeypatch)
    items = [("sys", f"frage-{i}") for i in range(6)]
    out = llm.complete_json_batch(items, workers=3, run=_echo_run)
    assert [o["echo"] for o in out] == [f"frage-{i}" for i in range(6)]


def test_batch_akzeptiert_dicts(monkeypatch):
    _env(monkeypatch)
    out = llm.complete_json_batch([{"system": "s", "user": "a"},
                                   {"system": "s", "user": "b"}],
                                  run=_echo_run)
    assert [o["echo"] for o in out] == ["a", "b"]


def test_batch_item_schema_ueberschreibt_default(monkeypatch):
    _env(monkeypatch)
    seen = []

    def run(argv, **kw):
        seen.append(argv)
        return _Proc(_cli_payload('{"a": 1}'))

    schema = {"type": "object", "properties": {"a": {"type": "number"}}}
    llm.complete_json_batch([{"system": "s", "user": "a", "schema": schema}],
                            run=run)
    assert "--json-schema" in seen[0]


def test_batch_fehler_wird_none_und_bricht_nicht_ab(monkeypatch):
    _env(monkeypatch)

    def run(argv, **kw):
        if kw["input"] == "b":
            return _Proc("", returncode=1, stderr="kaputt")
        return _echo_run(argv, **kw)

    out = llm.complete_json_batch([("s", "a"), ("s", "b"), ("s", "c")], run=run)
    assert out[0] == {"echo": "a"}
    assert out[1] is None
    assert out[2] == {"echo": "c"}


def test_batch_leere_liste(monkeypatch):
    _env(monkeypatch)
    assert llm.complete_json_batch([]) == []


def test_batch_ungueltiges_item_wird_none(monkeypatch):
    _env(monkeypatch)
    assert llm.complete_json_batch([42], run=_run_ok('{"a": 1}')) == [None]


# --------------------------------------------------------------------------
# Modell und Denk-Tiefe je Stelle (Messung 2026-09-24, docs/themen-abo-plan.md
# §12.6): jede Stelle hat ihr eigenes Paar, per eigener Env überschreibbar.
# --------------------------------------------------------------------------

def test_expliziter_effort_schlaegt_die_globale_env(monkeypatch):
    _env(monkeypatch, OPENAI_REASONING_EFFORT="low")
    seen = {}
    _patch_post(monkeypatch, _chat('{"a": 1}'), seen)
    llm.complete_json("sys", "user", backend="openai", reasoning_effort="none")
    assert seen["payload"]["reasoning_effort"] == "none"
