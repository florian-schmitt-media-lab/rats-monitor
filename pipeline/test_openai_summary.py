"""Tests für die reinen Helfer des OpenAI-Clients (openai_summary.py).

Kein Netz: _parse_response wird gegen nachgebaute Chat-Completions-Antwort-Dicts
geprüft, _build_payload gegen die erwartete REST-Struktur. Der HTTP-Aufruf selbst
ist ein dünner Wrapper und wird nicht getestet.
"""
import pytest

import openai_summary as os_
import summary_prompt
import s3util


def _resp(text, finish="stop", refusal=None):
    msg = {"content": text}
    if refusal is not None:
        msg["refusal"] = refusal
    return {"choices": [{"finish_reason": finish, "message": msg}]}


def test_parse_response_returns_text_on_stop():
    assert os_._parse_response(_resp("Das ist die Zusammenfassung.")) == \
        "Das ist die Zusammenfassung."


def test_parse_response_raises_on_truncation():
    # Reasoning-Modelle können das Token-Budget aufbrauchen -> abgeschnitten.
    with pytest.raises(os_.OpenAIError):
        os_._parse_response(_resp("halbe Zusammenfa", finish="length"))


def test_parse_response_raises_on_empty_text():
    with pytest.raises(os_.OpenAIError):
        os_._parse_response(_resp("   "))


def test_parse_response_raises_on_no_choices():
    with pytest.raises(os_.OpenAIError):
        os_._parse_response({"choices": []})


def test_parse_response_raises_on_refusal():
    with pytest.raises(os_.OpenAIError):
        os_._parse_response(_resp(None, refusal="Ich kann das nicht."))


def test_parse_response_raises_on_fremder_schrift():
    """gpt-5.4-mini streut selten ein Wort in fremder Schrift ein. Gemessen am
    2026-09-23: 8 von 6.952 Einträgen in data/summaries.json (etwa „in обе
    Fahrtrichtungen“, „digitale خدمات“), dazu einer von 24 Läufen der
    Nachstellung. Solch ein Text wird nicht gespeichert; der nächste Lauf
    versucht es neu."""
    for text in ("Die Straße soll in обе Fahrtrichtungen befahrbar sein.",
                 "Die Stadt baut digitale خدمات aus.",
                 "Die Stadt plant 数字 Angebote."):
        with pytest.raises(os_.OpenAIError):
            os_._parse_response(_resp(text))


def test_parse_response_laesst_deutsche_sonderzeichen_durch():
    text = "Für 5.000 € baut die Straße „Am Ölberg“ um – laut § 3 zu 50 %, µ-genau."
    assert os_._parse_response(_resp(text)) == text


def test_build_payload_wraps_input_as_user_message_and_sets_config():
    payload = os_._build_payload("MODELL-INPUT", model="gpt-5.4-mini",
                                 max_completion_tokens=16000,
                                 reasoning_effort="low")
    assert payload["model"] == "gpt-5.4-mini"
    assert payload["messages"] == [{"role": "user", "content": "MODELL-INPUT"}]
    assert payload["max_completion_tokens"] == 16000
    assert payload["reasoning_effort"] == "low"
    # Reasoning-Modelle lehnen abweichende Temperatur ab -> darf nicht gesetzt sein.
    assert "temperature" not in payload


class _FakeResp:
    def __init__(self, status_code=200, payload=None, text="boom"):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def test_generate_summary_fails_over_to_backup_key(monkeypatch):
    # Primär-Key läuft ins Monats-Budget (429), Backup liefert 200.
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "prim")
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY_BACKUP", "back")
    seen = []

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.append(headers["Authorization"])
        if headers["Authorization"] == "Bearer prim":
            return _FakeResp(status_code=429, text="monthly budget exceeded")
        return _FakeResp(payload=_resp("Zusammenfassung via Backup."))

    monkeypatch.setattr(os_.requests, "post", fake_post)
    assert os_.generate_summary("Volltext") == "Zusammenfassung via Backup."
    assert seen == ["Bearer prim", "Bearer back"]


def test_generate_summary_raises_when_all_keys_exhausted(monkeypatch):
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY", "prim")
    monkeypatch.setitem(s3util._ENV, "OPENAI_API_KEY_BACKUP", "back")
    monkeypatch.setattr(os_.requests, "post",
                        lambda *a, **k: _FakeResp(status_code=429, text="quota"))
    with pytest.raises(os_.OpenAIError):
        os_.generate_summary("Volltext")


def test_generate_from_input_baut_dieselbe_payload_wie_generate_summary(monkeypatch):
    """Refactor-Schutz: `generate_summary` ist seit der Sitzungsvorschau nur
    noch `build_input` + `generate_from_input`. Weicht die Payload ab, sind es
    zwei Pipelines mit zwei Ergebnissen."""
    gesehen = []

    def fake_post(payload, timeout=None, error_cls=None):
        gesehen.append(payload)
        return {"choices": [{"finish_reason": "stop",
                             "message": {"content": "ok"}}]}

    monkeypatch.setattr(os_.openai_client, "post_chat", fake_post)
    os_.generate_summary("VOLLTEXT", prompt="ROLLE {GEBIET}", slug="musterhafen")
    os_.generate_from_input(
        summary_prompt.build_input("VOLLTEXT", prompt="ROLLE {GEBIET}", slug="musterhafen"))
    assert len(gesehen) == 2
    assert gesehen[0] == gesehen[1]


def test_default_modell_ist_gpt6_luna_mit_medium():
    """Modellwechsel 2026-09-23 nach blindem Vergleich über 26 Vorlagen
    (docs/zusammenfassungen.md): gpt-6-luna/medium machte in 1 Vorlage einen
    schweren Fehler, gpt-5.4-mini/low in 9, bei einem Fünftel der Kosten. Die
    Frontend-Fallbacks in summary-/sitzungs-prompt-artifact.ts spiegeln das."""
    assert os_.DEFAULT_MODEL == "gpt-6-luna"
    assert os_.DEFAULT_REASONING_EFFORT == "medium"
