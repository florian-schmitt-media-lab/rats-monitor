"""Dünner Client für die Gemini-Kurzzusammenfassung (Google Generative Language
REST-API). Liest GEMINI_API_KEY/GEMINI_MODEL aus der Umgebung (wie docai_ocr die
DOCAI_*-Werte), baut den Modell-Input aus summary_prompt und liefert genau den
Zusammenfassungstext zurück.

Bewusst über die REST-API (requests) statt eines zusätzlichen SDKs — analog zum
schlanken Stil der übrigen Adapter. Fehler werden als GeminiError geworfen, damit
der aufrufende Pass (build_summaries) sie zählen/melden und den Eintrag beim
nächsten Lauf erneut versuchen kann (nie eine leere Zusammenfassung speichern).
"""


import requests

import s3util
import summary_prompt

# Gemini 3.5 Flash ist ein Thinking-Modell: die Denk-Tokens zählen mit auf
# maxOutputTokens. Die eigentliche Zusammenfassung ist winzig (~150 Wörter), aber
# das Denken braucht real bis ~8k Tokens -> großzügiges Budget, damit die Antwort
# nie an MAX_TOKENS abgeschnitten wird. temperature niedrig für stabile Regeln.
DEFAULT_MODEL = "gemini-3.5-flash"
MAX_OUTPUT_TOKENS = 16000
TEMPERATURE = 0.4
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiError(RuntimeError):
    """Gemini-Aufruf fehlgeschlagen (kein Key, HTTP-Fehler, leere/abgeschnittene
    Antwort, Safety-Block)."""


def _api_key() -> str:
    key = s3util._ENV.get("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY not set")
    return key


def _model() -> str:
    return s3util._ENV.get("GEMINI_MODEL") or DEFAULT_MODEL


def _build_payload(model_input: str, *, max_output_tokens: int,
                   temperature: float) -> dict:
    return {
        "contents": [{"parts": [{"text": model_input}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }


def _parse_response(data: dict) -> str:
    """Extrahiert den Zusammenfassungstext aus der Gemini-generateContent-Antwort.

    Wirft GeminiError, wenn der Prompt geblockt wurde, kein Kandidat kam, die
    Antwort nicht sauber mit STOP endete (z. B. MAX_TOKENS bei Thinking-Modellen)
    oder der Text leer ist — in all diesen Fällen darf keine (Teil-)Zusammenfassung
    gespeichert werden.
    """
    block = (data.get("promptFeedback") or {}).get("blockReason")
    if block:
        raise GeminiError(f"prompt blocked: {block}")
    cand = (data.get("candidates") or [None])[0]
    if not cand:
        raise GeminiError("no candidates in response")
    finish = cand.get("finishReason")
    if finish not in (None, "STOP"):
        raise GeminiError(f"unexpected finishReason: {finish}")
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise GeminiError("empty response text")
    return text


def generate_summary(volltext: str, *, model: str = None,
                     timeout: int = 120) -> str:
    """Erzeugt die Kurzzusammenfassung EINER Ratsvorlage aus ihrem Volltext.

    Wirft GeminiError bei fehlendem Key, HTTP-/Transportfehler oder unbrauchbarer
    Antwort — der Aufrufer speichert dann nichts und versucht es später erneut.
    """
    model = model or _model()
    payload = _build_payload(
        summary_prompt.build_input(volltext),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        temperature=TEMPERATURE,
    )
    url = f"{API_BASE}/{model}:generateContent"
    try:
        resp = requests.post(  # http-konvention: Gemini-API
            url, json=payload, timeout=timeout,
            headers={"x-goog-api-key": _api_key(),
                     "Content-Type": "application/json"},
        )
    except requests.RequestException as exc:
        raise GeminiError(f"HTTP transport error: {exc}") from exc
    if resp.status_code != 200:
        raise GeminiError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    return _parse_response(resp.json())
