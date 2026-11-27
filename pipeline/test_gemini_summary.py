"""Tests für die reinen Helfer des Gemini-Clients (gemini_summary.py).

Kein Netz: _parse_response wird gegen nachgebaute Gemini-Antwort-Dicts geprüft,
_build_payload gegen die erwartete REST-Struktur. Der HTTP-Aufruf selbst ist ein
dünner Wrapper und wird nicht getestet.
"""
import pytest

import gemini_summary as gs


def _resp(text, finish="STOP"):
    return {"candidates": [{"finishReason": finish,
                            "content": {"parts": [{"text": text}]}}]}


def test_parse_response_returns_text_on_stop():
    assert gs._parse_response(_resp("Das ist die Zusammenfassung.")) == \
        "Das ist die Zusammenfassung."


def test_parse_response_raises_on_truncation():
    # Thinking-Modelle können das Token-Budget aufbrauchen -> abgeschnitten.
    with pytest.raises(gs.GeminiError):
        gs._parse_response(_resp("", finish="MAX_TOKENS"))


def test_parse_response_raises_on_empty_text():
    with pytest.raises(gs.GeminiError):
        gs._parse_response(_resp("   "))


def test_parse_response_raises_on_no_candidates():
    with pytest.raises(gs.GeminiError):
        gs._parse_response({"candidates": []})


def test_parse_response_raises_on_prompt_block():
    with pytest.raises(gs.GeminiError):
        gs._parse_response({"promptFeedback": {"blockReason": "SAFETY"}})


def test_build_payload_wraps_text_and_sets_generation_config():
    payload = gs._build_payload("MODELL-INPUT", max_output_tokens=12345,
                                temperature=0.4)
    assert payload["contents"][0]["parts"][0]["text"] == "MODELL-INPUT"
    assert payload["generationConfig"]["maxOutputTokens"] == 12345
    assert payload["generationConfig"]["temperature"] == 0.4
