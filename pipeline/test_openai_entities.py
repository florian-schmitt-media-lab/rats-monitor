"""Tests für den Entitäten-Extraktions-Client (openai_entities.py).

Kein Netz: _parse_response/_build_payload laufen gegen nachgebaute
Chat-Completions-Antwort-Dicts (Muster test_openai_summary); der HTTP-Pfad
(Happy Path, HTTP 500) gegen ein gemocktes requests.post.
"""
import json

import pytest

import entities_prompt
import openai_entities as oe
import s3util


_ENTS = [{"typ": "bauprojekt", "text": "Neubau einer Grundschule Nordheide",
          "kanonisch": "Grundschule Nordheide", "rolle": None}]


def _resp(entities=None, finish="stop", refusal=None, content=None, usage=None):
    msg = {"content": json.dumps({"entities": _ENTS if entities is None
                                  else entities})}
    if content is not None:
        msg = {"content": content}
    if refusal is not None:
        msg = {"content": None, "refusal": refusal}
    return {"choices": [{"finish_reason": finish, "message": msg}],
            "usage": usage or {"prompt_tokens": 2237, "completion_tokens": 689}}


def test_build_payload_sets_json_schema_strict_and_reasoning_effort():
    payload = oe._build_payload("MODELL-INPUT", model="gpt-5.4-mini",
                                max_completion_tokens=16000,
                                reasoning_effort="low")
    assert payload["model"] == "gpt-5.4-mini"
    assert payload["messages"] == [{"role": "user", "content": "MODELL-INPUT"}]
    assert payload["max_completion_tokens"] == 16000
    assert payload["reasoning_effort"] == "low"
    # Structured Outputs: strenges JSON-Schema statt freier Text.
    assert payload["response_format"] == {"type": "json_schema",
                                          "json_schema": entities_prompt.SCHEMA}
    assert entities_prompt.SCHEMA["strict"] is True
    # Reasoning-Modelle lehnen abweichende Temperatur ab -> darf nicht gesetzt sein.
    assert "temperature" not in payload


def test_parse_response_returns_entities_and_usage():
    ents, usage = oe._parse_response(_resp())
    assert ents == _ENTS
    assert usage == {"prompt_tokens": 2237, "completion_tokens": 689}


class _FakeResp:
    def __init__(self, status_code=200, payload=None, text="boom"):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def test_extract_entities_sends_stadt_context_and_caps_volltext(monkeypatch):
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "test-key")
    seen = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, payload=json, headers=headers)
        return _FakeResp(payload=_resp())

    monkeypatch.setattr(oe.requests, "post", fake_post)

    volltext = "Neubau einer Grundschule Nordheide. " + "x" * 60000
    ents, usage = oe.extract_entities(volltext, stadt="Eichendorf")

    assert ents == _ENTS
    assert usage == {"prompt_tokens": 2237, "completion_tokens": 689}
    assert seen["url"] == oe.API_URL
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    content = seen["payload"]["messages"][0]["content"]
    assert "Eichendorf" in content                   # Kontextzeile pro Dokument
    assert "Grundschule Nordheide" in content          # Volltext hängt hinten dran
    # Volltext auf 40.000 Zeichen gekappt (der Prompt-Anteil kommt obendrauf).
    assert len(content) == len(entities_prompt.build_input("", stadt="Eichendorf")) \
        + oe.MAX_CHARS


def test_parse_response_raises_on_truncation_refusal_and_bad_json():
    # 'length' = Token-Budget aufgebraucht -> abgeschnitten, nichts cachen.
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response(_resp(finish="length"))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response(_resp(refusal="Ich kann das nicht."))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response({"choices": []})
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response(_resp(content="kein json"))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response(_resp(content=""))                # leerer Inhalt
    with pytest.raises(oe.OpenAIEntitiesError):
        oe._parse_response(_resp(content=json.dumps({"foo": 1})))  # ohne entities


def test_extract_entities_wraps_non_json_200_body(monkeypatch):
    # Eine 200er-Antwort mit Nicht-JSON-Body (z.B. HTML-Fehlerseite eines
    # Proxys) muss als OpenAIEntitiesError ankommen — sonst hebelt der rohe
    # requests-JSONDecodeError die Fehlertoleranz des Aufrufers aus.
    import requests

    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "test-key")

    class _NonJsonResp(_FakeResp):
        def json(self):
            raise requests.exceptions.JSONDecodeError(
                "Expecting value", "<html>Gateway Timeout</html>", 0)

    monkeypatch.setattr(
        oe.requests, "post",
        lambda *a, **k: _NonJsonResp(status_code=200,
                                     text="<html>Gateway Timeout</html>"))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe.extract_entities("text", stadt="Melle")


def test_extract_entities_raises_on_http_500(monkeypatch):
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(oe.requests, "post",
                        lambda *a, **k: _FakeResp(status_code=500))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe.extract_entities("text", stadt="Melle")


def test_extract_entities_fails_over_to_backup_key(monkeypatch):
    # Primär-Key läuft ins Monats-Budget (429), Backup liefert 200.
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "prim")
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY_BACKUP", "back")
    seen = []

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.append(headers["Authorization"])
        if headers["Authorization"] == "Bearer prim":
            return _FakeResp(status_code=429, text="monthly budget exceeded")
        return _FakeResp(payload=_resp())

    monkeypatch.setattr(oe.requests, "post", fake_post)
    ents, usage = oe.extract_entities("text", stadt="Melle")
    assert ents == _ENTS
    assert seen == ["Bearer prim", "Bearer back"]


def test_extract_entities_raises_when_all_keys_exhausted(monkeypatch):
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "prim")
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY_BACKUP", "back")
    monkeypatch.setattr(oe.requests, "post",
                        lambda *a, **k: _FakeResp(status_code=429, text="quota"))
    with pytest.raises(oe.OpenAIEntitiesError):
        oe.extract_entities("text", stadt="Melle")


def test_extract_entities_raises_without_api_key(monkeypatch):
    # KEIN Key konfiguriert (auch kein Backup) -> Fehler mit exakter Meldung.
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "")
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY_BACKUP", "")
    with pytest.raises(oe.OpenAIEntitiesError, match="OPENAI_API_KEY not set"):
        oe.extract_entities("text")


# --- Modell und Denk-Tiefe (Messung 2026-09-24) ------------------------------

def _entities_payload(monkeypatch, env: dict) -> dict:
    monkeypatch.setattr(s3util, "_ENV", {"OPENAI_API_KEY": "test-key", **env})
    seen = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(json)
        return _FakeResp(payload=_resp())

    monkeypatch.setattr(oe.requests, "post", fake_post)
    oe.extract_entities("Neubau einer Grundschule.", stadt="Melle")
    return seen


def test_entitaeten_laufen_auf_luna_mit_mittlerem_denken(monkeypatch):
    """Messung: 2 statt 8 schwere Fehler gegen mini, ein Sechstel der Kosten."""
    p = _entities_payload(monkeypatch, {})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")


def test_env_der_zusammenfassungen_reisst_die_entitaeten_nicht_mit(monkeypatch):
    p = _entities_payload(monkeypatch, {"OPENAI_MODEL": "gpt-5.4-mini",
                                        "OPENAI_REASONING_EFFORT": "low"})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")


def test_entitaeten_eigene_env_schlaegt_default(monkeypatch):
    p = _entities_payload(monkeypatch, {"OPENAI_MODEL_ENTITAETEN": "gpt-5.4-mini",
                                        "OPENAI_EFFORT_ENTITAETEN": "low"})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-5.4-mini", "low")
