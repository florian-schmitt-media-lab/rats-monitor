"""Dünner Client für die OpenAI-Kurzzusammenfassung (Chat-Completions-REST-API).

Analog zu gemini_summary.py: liest OPENAI_API_KEY / OPENAI_MODEL /
OPENAI_REASONING_EFFORT aus der Umgebung, baut den Modell-Input aus summary_prompt
und liefert genau den Zusammenfassungstext zurück.

Bewusst über die REST-API (requests) statt eines zusätzlichen SDKs — analog zum
schlanken Stil der übrigen Adapter. Fehler werden als OpenAIError geworfen, damit
der aufrufende Pass (build_summaries) sie zählen/melden und den Eintrag beim
nächsten Lauf erneut versuchen kann (nie eine leere Zusammenfassung speichern).
"""


import re

import requests  # noqa: F401 — Tests monkeypatchen requests.post (shared via openai_client)

import openai_client
import s3util
import summary_prompt

# gpt-6-luna ist ein Reasoning-Modell: die Denk-Tokens zählen mit auf
# max_completion_tokens. Seit 2026-09-23 statt gpt-5.4-mini/low, nach blindem
# Vergleich über 26 Vorlagen: schwere Faktenfehler in 1 statt 9 Vorlagen, rund
# 0,10 statt 0,50 Cent je Zusammenfassung (docs/zusammenfassungen.md).
# 'medium' statt 'low': halbiert die Rangzahl bei Luna noch einmal, kostet aber
# rund 11 statt 4 Sekunden je Aufruf (der Knopf "Neu erstellen" wartet so lange).
# Großzügiges Token-Budget, damit die Antwort nie an 'length' abgeschnitten
# wird. temperature wird bewusst NICHT gesetzt (Reasoning-Modelle akzeptieren
# nur den Default).
DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_REASONING_EFFORT = "medium"
MAX_COMPLETION_TOKENS = 16000
API_URL = openai_client.API_URL


class OpenAIError(RuntimeError):
    """OpenAI-Aufruf fehlgeschlagen (kein Key, HTTP-Fehler, leere/abgeschnittene
    Antwort, Refusal)."""


# Schriften, die in einer deutschen Kurzzusammenfassung nie vorkommen:
# Kyrillisch, Armenisch, Hebräisch, Arabisch (samt Ergänzung), die indischen
# Schriften bis Thai, Hangul und CJK. gpt-5.4-mini streut selten ein Wort daraus
# ein (8 von 6.952 Einträgen am 2026-09-23, etwa „digitale خدمات“). Griechisch
# bleibt erlaubt (µ, Formelzeichen). Zwilling: frontend/lib/openai-summary.ts.
FREMDE_SCHRIFT = re.compile(
    "[\u0400-\u052F\u0530-\u05FF\u0600-\u06FF\u0750-\u077F"
    "\u0900-\u0E7F\u1100-\u11FF\u3040-\u30FF\u3400-\u4DBF"
    "\u4E00-\u9FFF\uAC00-\uD7AF]")


def _parse_response(data: dict) -> str:
    """Extrahiert den Zusammenfassungstext aus der Chat-Completions-Antwort.

    Wirft OpenAIError, wenn kein Kandidat kam, die Antwort nicht sauber mit
    finish_reason='stop' endete (z. B. 'length' = Token-Budget bei Reasoning-
    Modellen aufgebraucht) oder der Text leer ist — in all diesen Fällen darf
    keine (Teil-)Zusammenfassung gespeichert werden.
    """
    ch = (data.get("choices") or [None])[0]
    if not ch:
        raise OpenAIError("no choices in response")
    finish = ch.get("finish_reason")
    if finish not in (None, "stop"):
        raise OpenAIError(f"unexpected finish_reason: {finish}")
    msg = (ch or {}).get("message") or {}
    if msg.get("refusal"):
        raise OpenAIError(f"model refusal: {msg['refusal']}")
    text = msg.get("content") or ""
    text = text.strip()
    if not text:
        raise OpenAIError("empty response text")
    fremd = FREMDE_SCHRIFT.search(text)
    if fremd:
        raise OpenAIError(f"fremde Schrift im Text: {text[max(0, fremd.start() - 30):fremd.end() + 10]!r}")
    return text


def _model() -> str:
    return s3util._ENV.get("OPENAI_MODEL") or DEFAULT_MODEL


def _reasoning_effort() -> str:
    return s3util._ENV.get("OPENAI_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT


def _build_payload(model_input: str, *, model: str, max_completion_tokens: int,
                   reasoning_effort: str) -> dict:
    return {
        "model": model,
        "messages": [{"role": "user", "content": model_input}],
        "max_completion_tokens": max_completion_tokens,
        "reasoning_effort": reasoning_effort,
    }


def generate_from_input(model_input: str, *, model: str = None,
                        timeout: int = 120) -> str:
    """Ein fertig gebauter Modell-Input -> die Antwort des Modells.

    Herausgelöst für die Sitzungsvorschau (build_sitzungs_summaries): deren
    Input entsteht in `summary_prompt.build_einladung_input` mit einem eigenen
    Rahmen — der Vorlagen-Rahmen behauptet "GENAU EINER Ratsvorlage". Modell,
    Deckel und reasoning_effort bleiben damit an EINER Stelle. Wirft OpenAIError
    bei fehlendem Key, HTTP-/Transportfehler oder unbrauchbarer Antwort."""
    payload = _build_payload(
        model_input,
        model=model or _model(),
        max_completion_tokens=MAX_COMPLETION_TOKENS,
        reasoning_effort=_reasoning_effort(),
    )
    data = openai_client.post_chat(payload, timeout=timeout,
                                   error_cls=OpenAIError)
    return _parse_response(data)


def generate_summary(volltext: str, *, prompt: str = None, kontext: str = None,
                     model: str = None, timeout: int = 120,
                     slug: str = None, kopf: str = "") -> str:
    """Erzeugt die Kurzzusammenfassung EINER Ratsvorlage aus ihrem Volltext.

    prompt = der Rollen-/Regel-Teil (aus summary_prompt.prompt_for je Vorlagenart);
    None fällt auf den Antrag-Prompt zurück. kontext = optionaler Zusatzblock
    hinter dem Volltext (Protokollauszüge bzw. Beratungsergebnis, gebaut von
    summary_prompt.ergebnis_kontext). slug = die Kommune, füllt {GEBIET} im
    Rollentext. kopf = Kopfzeile mit Kommune und Datum aus dem Index
    (summary_prompt.kopf_fuer). Wirft OpenAIError bei fehlendem Key, HTTP-/Transportfehler oder
    unbrauchbarer Antwort — der Aufrufer speichert dann nichts und versucht es
    später erneut.
    """
    return generate_from_input(
        summary_prompt.build_input(volltext, prompt=prompt, kontext=kontext,
                                   slug=slug, kopf=kopf),
        model=model, timeout=timeout)
