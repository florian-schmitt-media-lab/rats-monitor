"""Dünner Client für die Entitäten-Extraktion (Chat-Completions-REST-API).

Analog zu openai_summary.py: liest OPENAI_API_KEY aus der Umgebung, Modell und
Denk-Tiefe über `llm.modell/effort("entitaeten")`, baut den Modell-Input aus
entities_prompt (Prompt v2 + Kommune-Kontextzeile) und liefert die extrahierten
Entitäten samt Token-Usage zurück (Usage -> Kostenreport in build_entities).

Structured Outputs: response_format json_schema (strict, entities_prompt.SCHEMA)
— das Modell KANN nur das vereinbarte JSON liefern. Fehler werden als
OpenAIEntitiesError geworfen, damit der aufrufende Pass (build_entities) sie
zählen/melden und den text_key beim nächsten Lauf erneut versuchen kann (nie
eine leere/halbe Extraktion cachen).
"""

import json

import requests  # noqa: F401 — Tests monkeypatchen requests.post (shared via openai_client)

import entities_prompt
import llm
import openai_client

# Wie openai_summary: Reasoning-Modell, Denk-Tokens zählen auf
# max_completion_tokens; temperature bewusst NICHT gesetzt. Modell und
# Denk-Tiefe kommen aus `llm.STELLEN["entitaeten"]` (dort die Messung), mit
# eigener Env `OPENAI_MODEL_ENTITAETEN`/`OPENAI_EFFORT_ENTITAETEN`, nicht der
# `OPENAI_MODEL` der Kurzzusammenfassungen.
MAX_COMPLETION_TOKENS = 16000
# Volltext-Kappe (Zeichen): hält den Prompt-Anteil pro Dokument im Budget;
# längere Protokolle verlieren nur den Schwanz (Prototyp-Wert).
MAX_CHARS = 40000
API_URL = openai_client.API_URL


class OpenAIEntitiesError(RuntimeError):
    """OpenAI-Aufruf fehlgeschlagen (kein Key, HTTP-Fehler, abgeschnittene
    Antwort, Refusal, leerer/unparsebarer Inhalt)."""


def _parse_response(data: dict):
    """(entities, usage) aus der Chat-Completions-Antwort.

    Wirft OpenAIEntitiesError, wenn kein Kandidat kam, die Antwort nicht sauber
    mit finish_reason='stop' endete (z. B. 'length' = Token-Budget aufgebraucht),
    das Modell verweigerte oder der Inhalt kein {"entities": [...]}-JSON ist —
    in all diesen Fällen darf keine (Teil-)Extraktion gecacht werden.
    """
    ch = (data.get("choices") or [None])[0]
    if not ch:
        raise OpenAIEntitiesError("no choices in response")
    finish = ch.get("finish_reason")
    if finish not in (None, "stop"):
        raise OpenAIEntitiesError(f"unexpected finish_reason: {finish}")
    msg = (ch or {}).get("message") or {}
    if msg.get("refusal"):
        raise OpenAIEntitiesError(f"model refusal: {msg['refusal']}")
    content = msg.get("content") or ""
    try:
        entities = json.loads(content).get("entities")
    except (json.JSONDecodeError, AttributeError) as exc:
        raise OpenAIEntitiesError(
            f"unparseable response: {content[:200]!r}") from exc
    if not isinstance(entities, list):
        raise OpenAIEntitiesError("response without entities list")
    usage = data.get("usage") or {}
    return entities, {"prompt_tokens": usage.get("prompt_tokens"),
                      "completion_tokens": usage.get("completion_tokens")}


def _model() -> str:
    return llm.modell("entitaeten")


def _reasoning_effort() -> str:
    return llm.effort("entitaeten")


def _build_payload(model_input: str, *, model: str, max_completion_tokens: int,
                   reasoning_effort: str) -> dict:
    return {
        "model": model,
        "messages": [{"role": "user", "content": model_input}],
        "max_completion_tokens": max_completion_tokens,
        "reasoning_effort": reasoning_effort,
        "response_format": {"type": "json_schema",
                            "json_schema": entities_prompt.SCHEMA},
    }


def extract_entities(volltext: str, stadt: str = None, *, model: str = None,
                     timeout: int = 180):
    """Extrahiert die Entitäten EINES Dokuments aus seinem (Sidecar-)Volltext.

    stadt = Herkunfts-Kommune für die Prompt-Kontextzeile. Rückgabe
    (list[dict], dict usage); wirft OpenAIEntitiesError bei fehlendem Key,
    HTTP-/Transportfehler oder unbrauchbarer Antwort — der Aufrufer cacht dann
    nichts und versucht es beim nächsten Lauf erneut.
    """
    model = model or _model()
    payload = _build_payload(
        entities_prompt.build_input((volltext or "")[:MAX_CHARS], stadt=stadt),
        model=model,
        max_completion_tokens=MAX_COMPLETION_TOKENS,
        reasoning_effort=_reasoning_effort(),
    )
    data = openai_client.post_chat(payload, timeout=timeout,
                                   error_cls=OpenAIEntitiesError)
    return _parse_response(data)
