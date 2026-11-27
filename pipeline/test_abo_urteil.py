"""Modellantworten sind unzuverlässig — das Urteil darf es nicht sein."""

import abo_prompts
import abo_urteil

THEMEN = [{"satz": "Grundschule Bersenbrück"}, {"satz": "Windkraft im Nordkreis"}]


def test_fehlendes_thema_gilt_als_passt_nicht():
    # Das Modell liefert nur zu Thema 1 ein Urteil. Thema 2 darf daraus
    # niemals eine Zustellung ableiten.
    urteile = abo_urteil.parse_urteile(
        {"urteile": [{"thema": 1, "passt": True, "konfidenz": 0.9,
                      "begruendung": "…"}]}, 2)
    assert urteile[0]["passt"] is True
    assert urteile[1]["passt"] is False


def test_unsinnige_themennummern_werden_ignoriert():
    urteile = abo_urteil.parse_urteile(
        {"urteile": [{"thema": 0, "passt": True}, {"thema": 7, "passt": True},
                     {"thema": "zwei", "passt": True},
                     {"thema": 2, "passt": True, "konfidenz": 0.8}]}, 2)
    assert [u["passt"] for u in urteile] == [False, True]


def test_doppelte_nummer_erste_gewinnt():
    urteile = abo_urteil.parse_urteile(
        {"urteile": [{"thema": 1, "passt": True, "konfidenz": 0.9},
                     {"thema": 1, "passt": False}]}, 1)
    assert urteile[0]["passt"] is True


def test_konfidenz_wird_begrenzt_und_fundstelle_gekappt():
    urteile = abo_urteil.parse_urteile(
        {"urteile": [{"thema": 1, "passt": True, "konfidenz": 4.2,
                      "fundstelle": "x" * 500}]}, 1)
    assert urteile[0]["konfidenz"] == 1.0
    assert len(urteile[0]["fundstelle"]) == 200


def test_leere_antwort_kippt_nicht():
    assert [u["passt"] for u in abo_urteil.parse_urteile({}, 2)] == [False, False]
    assert abo_urteil.parse_urteile({"urteile": "kaputt"}, 1)[0]["passt"] is False


def test_prompt_enthaelt_beratungsfolge_und_kappt_volltext():
    kandidat = {"kommune": "Stadt Bersenbrück", "betreff": "Ersatzneubau",
                "vorlagenart": "Beschlussvorlage",
                "beratungen": [{"gremium": "Bauausschuss",
                                "sitzungsdatum": "2026-08-17",
                                "status": "Vorberatung"}]}
    text = abo_prompts.urteil_user(kandidat, THEMEN, "A" * 40000)
    assert "Bauausschuss am 2026-08-17" in text
    assert "gekürzt" in text
    assert len(text) < 30000
    assert '[1] "Grundschule Bersenbrück"' in text
    assert '[2] "Windkraft im Nordkreis"' in text


# --- Modell und Denk-Tiefe (Messung 2026-09-24, themen-abo-plan §12.6) ------

import llm  # noqa: E402
import s3util  # noqa: E402


def _gesendet(monkeypatch, env: dict) -> dict:
    """Payload, den `beurteile` ohne injizierten Aufruf an OpenAI schickt."""
    monkeypatch.setattr(s3util, "_ENV", {"ABO_LLM": "openai", **env})
    seen = {}

    def post_chat(payload, **kw):
        seen.update(payload)
        return {"choices": [{"finish_reason": "stop",
                             "message": {"content": '{"urteile": []}'}}]}

    monkeypatch.setattr(llm.openai_client, "post_chat", post_chat)
    abo_urteil.beurteile({"titel": "Grundschule"}, THEMEN[:1], "Volltext")
    return seen


def test_urteil_laeuft_auf_luna_medium(monkeypatch):
    p = _gesendet(monkeypatch, {})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-6-luna", "medium")


def test_urteil_eigene_env_schlaegt_default(monkeypatch):
    p = _gesendet(monkeypatch, {"OPENAI_MODEL_URTEIL": "gpt-5.4-nano",
                                "OPENAI_EFFORT_URTEIL": "low"})
    assert (p["model"], p["reasoning_effort"]) == ("gpt-5.4-nano", "low")
