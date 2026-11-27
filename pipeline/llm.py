"""Backend-Abstraktion für LLM-Aufrufe mit JSON-Antwort (Themen-Abo).

Zwei Backends hinter EINER Funktion (`complete_json`), umgeschaltet über die
Env-Var `ABO_LLM`:

* **claude** (Default, lokal) — ruft das installierte `claude`-CLI im Headless-
  Modus (`claude -p … --output-format json`) auf. Grund: beim lokalen
  Entwickeln/Simulieren über viele Dokumente sollen KEINE OpenAI-Kosten
  entstehen; die vorhandene Claude-Code-Subscription bezahlt den Aufruf bereits.
* **openai** (Produktion) — geht über den bestehenden `openai_client.post_chat`
  (inkl. Key-Failover) und folgt exakt dem Muster von openai_summary.py /
  openai_entities.py: Reasoning-Modell, `max_completion_tokens`,
  `reasoning_effort` je Stelle (s. `STELLEN`), KEIN `temperature`.

Warum das CLI und keine Anthropic-REST-API: die REST-API bräuchte einen eigenen
(kostenpflichtigen) API-Key. Das CLI nutzt die bestehende OAuth-Subscription —
für Entwicklungs-/Simulationsläufe der einzige kostenneutrale Weg.

Warum `extract_json` und nicht blind `json.loads`: Sprachmodelle rahmen JSON
gern in ```-Fences oder Fließtext ein ("Klar, hier das Ergebnis: …"). Das ist
KEIN Fehlerfall, sondern der Normalfall — verifiziert am echten CLI, das auf
`Antworte nur mit JSON` mit '```json\\n{"ok":true}\\n```' antwortete. Ein
Fehlschlag hier würde einen ganzen Simulationslauf wegwerfen, deshalb ist das
Herausschneiden robust (Fences, umgebende Prosa, Klammern innerhalb von Strings)
und als reine Funktion getestet.
"""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import openai_client
import s3util

# --- Backends -------------------------------------------------------------
BACKENDS = ("claude", "openai")
DEFAULT_BACKEND = "claude"  # lokal ist der kostenneutrale Pfad der richtige

# --- Claude-CLI -----------------------------------------------------------
CLI_BIN = "claude"
# Großzügig: ein Reasoning-Turn über einen langen Volltext kann eine Minute
# und mehr brauchen; der Timeout ist Notbremse gegen ein hängendes CLI, keine
# Latenz-Erwartung.
CLI_TIMEOUT = 180
# `--system-prompt` ERSETZT den Claude-Code-Default-Systemprompt (statt
# `--append-system-prompt`, das ihn nur ergänzt): wir wollen einen puren
# LLM-Aufruf mit genau unserer Rolle, ohne Coding-Agent-Persona. `--tools ""`
# und `--no-session-persistence` aus demselben Grund — kein Werkzeuggebrauch,
# keine Session-Dateien für einen Einweg-Call.
CLI_BASE_ARGS = ("--output-format", "json", "--tools", "",
                 "--no-session-persistence")

# --- OpenAI ---------------------------------------------------------------
DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
DEFAULT_REASONING_EFFORT = "low"
OPENAI_TIMEOUT = 180

# Jede Stelle hat ihr eigenes Paar aus Modell und Denk-Tiefe — gemessen, nicht
# geraten (2026-09-24, echte Calls, Streitfälle blind entschieden;
# docs/themen-abo-plan.md §12.6, docs/zusammenfassungen.md Beschluss-Status):
#
# * REGEL (Satz -> Filterregel): `gpt-6-luna`/medium. Die Regel ist der
#   Vorfilter des ganzen Abos; eine schlechte Regel verliert Dokumente LAUTLOS
#   (sie kommen nie vors Urteil, niemand sieht ihr Fehlen). medium war bei
#   Tippfehlern und Kürzeln am robustesten (90 von 93 Soll-Treffern, mini 83);
#   der Preis sind rund 9 s Wartezeit einmal je Vorschau.
# * URTEIL (Dokument -> passt/passt nicht): `gpt-6-luna`/medium (seit
#   2026-09-25, vorher none). Nachmessung (themen-abo-plan §12.7): none war zu
#   streng und verpasste 9-13 von 89 echten Treffern, medium 4; dafür rund
#   2 Fehlalarme mehr je 116 Nicht-Treffer, am stabilsten zwischen zwei
#   Läufen, +13 % Kosten. high war nicht besser, nur langsamer.
# * BESCHLUSS (Protokollauszug -> Ergebnis, build_beschluss_status):
#   `gpt-6-luna`/medium. 2 statt 29 falsche Ergebnisse in 441 Urteilen gegen
#   nano. Eigenes Paar, damit ein Umstellen des Abo-Urteils den Beschluss-
#   Status nicht mitreißt.
#
# * ENTITAETEN (Volltext -> Entitäten-Register, openai_entities):
#   `gpt-6-luna`/medium. Gegen mini 2 statt 8 schwere Fehler, halb so viel
#   Übersehenes, ein Sechstel der Kosten; low und none waren nur billiger,
#   nicht besser. Eigenes Paar, damit `OPENAI_MODEL` der Kurzzusammenfassungen
#   die Entitäten nicht mitreißt.
#
# * WORTMELDUNG (Personen-Abo: was hat die Person im Dokument eingebracht,
#   abo_wortmeldung): `gpt-6-luna`/medium, noch NICHT gegengemessen. Die
#   Aufgabe gleicht dem Beschluss-Status (Urteil plus wörtlicher Beleg, der
#   maschinell geprüft wird), dort war medium die verlässliche Stufe. Wenige
#   Aufrufe am Tag (Deckel ABO_WORTMELDUNG_DECKEL), rund 0,1 ct je Aufruf.
#
# * STORYALARM_RECHERCHE (Recherche-Agent Stufe 2, storyalarm_laufzeit_openai):
#   `gpt-6-sol`/high. Designziel Storyalarm: „Recherche-Agent immer mit starkem
#   Modell“; das Modell sucht über viele Werkzeugaufrufe, führt Vorlagen über
#   Jahre zusammen und schreibt Text, der unter dem Namen der Redaktion an sie geht.
#   Gedeckelt über STORYALARM_RECHERCHE_MAX_INPUT_TOKENS und das Monatsbudget.
#
# Überschreibbar je Stelle per `OPENAI_MODEL_<STELLE>` / `OPENAI_EFFORT_<STELLE>`;
# `OPENAI_MODEL`/`OPENAI_REASONING_EFFORT` bleiben der Fallback für Aufrufer
# ohne eigene Stelle.
STELLEN = {
    "regel": ("gpt-6-luna", "medium"),
    "urteil": ("gpt-6-luna", "medium"),
    "beschluss": ("gpt-6-luna", "medium"),
    "entitaeten": ("gpt-6-luna", "medium"),
    "wortmeldung": ("gpt-6-luna", "medium"),
    "inhalt": ("gpt-6-luna", "medium"),
    "storyalarm_recherche": ("gpt-6-sol", "high"),
}
# Listenpreise in USD je 1M Tokens (Eingabe, Ausgabe inkl. Reasoning), ohne
# Cache-Rabatt; Quelle developers.openai.com/api/docs/pricing, Stand 2026-09.
PREISE_JE_M = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6-sol": (2.00, 10.00),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5.4-nano": (0.20, 1.25),
}

_FENCE_RE = re.compile(r"```[a-zA-Z0-9_+-]*\s*\n?(.*?)```", re.DOTALL)


class LLMError(RuntimeError):
    """LLM-Aufruf fehlgeschlagen (unbekanntes Backend, CLI-Fehler/Timeout,
    HTTP-Fehler, abgeschnittene Antwort, Refusal, unparsebares JSON)."""


# --------------------------------------------------------------------------
# Reine Funktionen
# --------------------------------------------------------------------------

def _env(name: str) -> str:
    """Env nach Projektmuster: echte Umgebung schlägt .env.local (s3util._ENV
    wird bewusst zur Aufrufzeit gelesen, damit Tests ihn ersetzen können)."""
    return (s3util._ENV.get(name) or "").strip()


def resolve_backend(backend: str = None, env_name: str = "ABO_LLM") -> str:
    """Wählt das Backend: explizites Argument schlägt Env, Env schlägt Default.

    Unbekannte Werte werfen sofort, statt still auf ein Backend zu fallen — ein
    Tippfehler in `ABO_LLM=opemai` würde sonst unbemerkt echte OpenAI-Kosten
    (oder umgekehrt einen falschen Prod-Pfad) erzeugen.
    """
    raw = (backend or "").strip() or _env(env_name) or DEFAULT_BACKEND
    name = raw.lower()
    if name not in BACKENDS:
        raise LLMError(f"unbekanntes Backend {raw!r} (erlaubt: {', '.join(BACKENDS)})")
    return name


def _iter_objects(text: str):
    """Liefert alle Kandidaten für ein balanciertes {…}-Objekt im Text.

    Klammer-Zählung mit String-/Escape-Bewusstsein: ein `}` innerhalb eines
    JSON-Strings ("Vorlage } XY") darf das Objekt nicht schließen. Es wird ab
    JEDER öffnenden Klammer gesucht, weil die erste im Text oft Prosa ist
    ("nutze { } als Platzhalter").
    """
    for start in (i for i, c in enumerate(text) if c == "{"):
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    yield text[start:i + 1]
                    break


def extract_json(text: str) -> dict:
    """Schneidet das JSON-Objekt aus einer Modellantwort und parst es.

    Drei Stufen, in dieser Reihenfolge: (a) direktes json.loads, (b) Inhalt
    aus ```-Fences, (c) erstes balanciertes {…}-Objekt im Fließtext. Wirft
    LLMError, wenn nichts davon ein **Objekt** ergibt (eine Liste oder ein
    Skalar ist für unsere Aufrufer genauso unbrauchbar wie Prosa).

    Ein LEERES Objekt zählt nur als Notnagel: Prosa enthält gern ein "{ }" als
    Platzhalter ("nutze { } dafür"), das sonst die eigentliche Antwort weiter
    hinten im Text verdecken würde. Ein befülltes Objekt gewinnt daher immer;
    `{}` wird nur zurückgegeben, wenn es der einzige Fund ist.

    Parst die GANZE Antwort (oder ein Fence) sauber zu etwas anderem als einem
    Objekt — typisch das nackte Array `[{…}, {…}]` statt `{"items": [...]}` —,
    wird sofort geworfen, statt weiterzusuchen: die Klammer-Suche fände dort
    das erste Listenelement und lieferte eine plausibel aussehende, aber
    stillschweigend auf einen Eintrag gekürzte Antwort. Lauter Fehler (Item ->
    None, nächster Versuch) ist besser als stille Datenverfälschung.
    """
    if not text or not str(text).strip():
        raise LLMError("leere Modellantwort")
    text = str(text)

    ganze = [text.strip()] + [m.group(1).strip()
                              for m in _FENCE_RE.finditer(text)]
    for cand in ganze:
        try:
            data = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            raise LLMError(
                f"JSON, aber kein Objekt ({type(data).__name__}): {cand[:200]!r}")

    candidates = ganze + list(_iter_objects(text))
    leer = None
    for cand in candidates:
        try:
            data = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict):
            if data:
                return data
            if leer is None:
                leer = data
    if leer is not None:
        return leer

    raise LLMError(f"kein JSON-Objekt in der Antwort: {text[:200]!r}")


def build_user_prompt(user: str, schema: dict = None) -> str:
    """User-Prompt für das CLI; hängt bei gesetztem `schema` die Klartext-
    Anweisung an. Klartext, weil das CLI kein Structured-Output-Äquivalent zu
    OpenAIs response_format über den Nachrichten-Body kennt — `--json-schema`
    kommt zusätzlich obendrauf (s. cli_argv), doppelt hält besser."""
    user = user or ""
    if not schema:
        return user
    body = json.dumps(cli_schema(schema), ensure_ascii=False, indent=2)
    return (f"{user}\n\n"
            "Antworte AUSSCHLIESSLICH mit einem JSON-Objekt nach diesem Schema "
            "(kein Vorspann, keine Erklärung):\n"
            f"{body}")


def cli_schema(schema: dict) -> dict:
    """Normalisiert das Schema auf reines JSON-Schema.

    Aufrufer dürfen auch den OpenAI-Wrapper {name, strict, schema} übergeben
    (so liegt z.B. entities_prompt.SCHEMA vor) — für Prompt und `--json-schema`
    zählt nur der innere Teil.
    """
    if isinstance(schema, dict) and isinstance(schema.get("schema"), dict):
        return schema["schema"]
    return schema


def strict_schema(schema):
    """Ein JSON-Schema so umbauen, dass OpenAIs strict-Modus es annimmt.

    OpenAI verlangt bei `strict: true` auf JEDER Objekt-Ebene
    `additionalProperties: false` UND alle Properties in `required`. Fehlt das,
    kommt kein Modellfehler, sondern ein hartes HTTP 400
    ("'additionalProperties' is required to be supplied and to be false") —
    also KEINE Antwort, für jeden einzelnen Aufruf. Genau das ist beim ersten
    echten OpenAI-Lauf des Themen-Abos passiert; lokal fällt es nie auf, weil
    das Claude-CLI das Schema nur als Textanweisung bekommt.

    Nebenwirkung, bewusst in Kauf genommen: `required` = ALLE Felder, also auch
    die als optional gedachten (`rueckfrage`, `fundstelle`). Das Modell liefert
    sie dann als leeren String, und beide Auswerter (`normalisiere_regel`,
    `parse_urteile`) behandeln leere Werte ohnehin schon sauber. Die Alternative
    (strict abschalten) hieße, wieder unstrukturierte Antworten zu parsen.
    """
    if not isinstance(schema, dict):
        return schema
    typ = schema.get("type")
    if typ == "object":
        props = schema.get("properties") or {}
        return {**schema,
                "properties": {k: strict_schema(v) for k, v in props.items()},
                "additionalProperties": False,
                "required": list(props)}
    if typ == "array" and isinstance(schema.get("items"), dict):
        return {**schema, "items": strict_schema(schema["items"])}
    return schema


def openai_response_format(schema: dict) -> dict:
    """response_format für die Chat-Completions-API (wie openai_entities).

    Ein bereits gewrapptes Schema behält seinen Namen/Strict-Schalter, ein
    nacktes JSON-Schema wird in {name, strict, schema} gehüllt. In BEIDEN
    Fällen läuft das eigentliche Schema durch `strict_schema` — sonst lehnt
    OpenAI den Aufruf mit HTTP 400 ab (s. dort).
    """
    if isinstance(schema, dict) and isinstance(schema.get("schema"), dict):
        js = {**schema, "schema": strict_schema(schema["schema"])}
    else:
        js = {"name": "antwort", "strict": True, "schema": strict_schema(schema)}
    return {"type": "json_schema", "json_schema": js}


def cli_argv(system: str, user: str, schema: dict = None) -> list:
    """Vollständige Argumentliste für den CLI-Aufruf (rein, damit testbar).

    Der Prompt steckt bewusst NICHT in der Argumentliste, sondern geht über
    stdin (`claude -p` ohne Positional liest stdin — am echten CLI verifiziert).
    Grund: unsere Prompts tragen ganze Dokument-Volltexte, und ein einzelnes
    argv-Element ist unter Linux auf ~128 KB begrenzt (macOS: ~1 MB für argv+env
    zusammen). Über argv würden ausgerechnet die längsten Dokumente eines
    Simulationslaufs systematisch scheitern.

    Modell optional über `ABO_CLAUDE_MODEL` (z.B. 'sonnet' für schnelle/günstige
    Simulationsläufe); ohne die Var entscheidet das CLI selbst.
    """
    argv = [CLI_BIN, "-p"]
    argv += list(CLI_BASE_ARGS)
    argv += ["--system-prompt", system or ""]
    model = _env("ABO_CLAUDE_MODEL")
    if model:
        argv += ["--model", model]
    if schema:
        argv += ["--json-schema", json.dumps(cli_schema(schema),
                                             ensure_ascii=False)]
    return argv


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

def _call_claude(system: str, user: str, schema: dict = None, run=None) -> dict:
    """Ein Headless-CLI-Aufruf; gibt das geparste Antwort-JSON zurück.

    Der Prompt geht über stdin (s. cli_argv), die Rolle über `--system-prompt`.
    Die CLI-Ausgabe von `--output-format json` ist ein Ergebnis-Objekt (u.a.
    `subtype`, `is_error`, `usage`, `session_id`); der Antworttext des Modells
    steht in **`result`**. Bei gesetztem `--json-schema` liefert das CLI
    zusätzlich `structured_output` mit dem bereits geparsten Objekt — das
    nehmen wir bevorzugt, es ist die verlässlichste Quelle.
    """
    run = run or subprocess.run
    argv = cli_argv(system, user, schema)
    try:
        proc = run(argv, input=build_user_prompt(user, schema),
                   capture_output=True, text=True, timeout=CLI_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise LLMError(f"claude-CLI Timeout nach {CLI_TIMEOUT}s") from exc
    except FileNotFoundError as exc:
        raise LLMError(f"claude-CLI nicht gefunden ({CLI_BIN})") from exc
    except OSError as exc:
        raise LLMError(f"claude-CLI nicht startbar: {exc}") from exc

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:300]
        raise LLMError(f"claude-CLI Exit {proc.returncode}: {err!r}")
    try:
        data = json.loads(proc.stdout or "")
    except ValueError as exc:
        raise LLMError(
            f"claude-CLI ohne JSON-Ausgabe: {(proc.stdout or '')[:200]!r}") from exc

    if data.get("is_error") or (data.get("subtype") or "success") != "success":
        raise LLMError(f"claude-CLI meldet Fehler ({data.get('subtype')}): "
                       f"{str(data.get('result'))[:200]!r}")
    structured = data.get("structured_output")
    if isinstance(structured, dict) and structured:
        return structured
    return extract_json(data.get("result"))


def _openai_model(model: str = None) -> str:
    """Explizites Modell schlägt `OPENAI_MODEL`, das schlägt den Default."""
    return (model or "").strip() or _env("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL


def modell(stelle: str) -> str:
    """Modell einer Stelle (`OPENAI_MODEL_<STELLE>`, s. `STELLEN`)."""
    return _env(f"OPENAI_MODEL_{stelle.upper()}") or STELLEN[stelle][0]


def effort(stelle: str) -> str:
    """Denk-Tiefe einer Stelle (`OPENAI_EFFORT_<STELLE>`, s. `STELLEN`)."""
    return _env(f"OPENAI_EFFORT_{stelle.upper()}") or STELLEN[stelle][1]


def _openai_payload(system: str, user: str, schema: dict, max_tokens: int,
                    model: str = None, reasoning_effort: str = None) -> dict:
    """Chat-Completions-Payload nach Projektmuster (openai_summary/-entities):
    Reasoning-Modell -> `max_completion_tokens` + `reasoning_effort`, KEIN
    `temperature` (Reasoning-Modelle akzeptieren nur den Default)."""
    payload = {
        "model": _openai_model(model),
        "messages": [{"role": "system", "content": system or ""},
                     {"role": "user", "content": user or ""}],
        "max_completion_tokens": max_tokens,
        "reasoning_effort": ((reasoning_effort or "").strip()
                             or _env("OPENAI_REASONING_EFFORT")
                             or DEFAULT_REASONING_EFFORT),
    }
    if schema:
        payload["response_format"] = openai_response_format(schema)
    return payload


def _call_openai(system: str, user: str, schema: dict = None,
                 max_tokens: int = 4000, model: str = None,
                 reasoning_effort: str = None) -> dict:
    """Ein Chat-Completions-Call über openai_client (mit Key-Failover)."""
    data = openai_client.post_chat(
        _openai_payload(system, user, schema, max_tokens, model,
                        reasoning_effort),
        timeout=OPENAI_TIMEOUT, error_cls=LLMError)
    ch = (data.get("choices") or [None])[0]
    if not ch:
        raise LLMError("no choices in response")
    finish = ch.get("finish_reason")
    if finish not in (None, "stop"):
        # 'length' = Token-Budget aufgebraucht -> halbes JSON, nie verwenden.
        raise LLMError(f"unexpected finish_reason: {finish}")
    msg = ch.get("message") or {}
    if msg.get("refusal"):
        raise LLMError(f"model refusal: {msg['refusal']}")
    return extract_json(msg.get("content"))


# --------------------------------------------------------------------------
# Öffentliche API
# --------------------------------------------------------------------------

def complete_json(system: str, user: str, *, schema: dict = None,
                  backend: str = None, max_tokens: int = 4000, run=None,
                  model: str = None, reasoning_effort: str = None) -> dict:
    """Ein LLM-Aufruf, der ein JSON-Objekt zurückgibt.

    `schema` (JSON-Schema oder OpenAI-Wrapper) wird beim OpenAI-Backend als
    Structured Output erzwungen und beim Claude-Backend als Klartext-Anweisung
    plus `--json-schema` mitgegeben. `max_tokens` gilt nur für OpenAI
    (`max_completion_tokens`); das CLI kennt keine solche Stellschraube.
    Achtung beim OpenAI-Backend: bei Reasoning-Modellen zählen die Denk-Tokens
    mit — für lange Volltexte den Default anheben (openai_summary/-entities
    fahren 16000), sonst endet die Antwort an 'length' und wird verworfen.
    `model` wählt das OpenAI-Modell für DIESEN Aufruf (jede Stelle hat ihr
    eigenes Paar, s. `STELLEN`). Beim Claude-Backend wird es ignoriert — dort
    entscheidet `ABO_CLAUDE_MODEL` bzw. das CLI selbst. Dasselbe gilt für
    `reasoning_effort`: explizit schlägt `OPENAI_REASONING_EFFORT`, die Stellen
    holen ihr Paar aus `modell()`/`effort()`.
    `run` ist der Injektionspunkt für subprocess.run (Tests). Wirft LLMError
    bei jedem Fehlschlag — Aufrufer sollen nie eine halbe Antwort speichern.
    """
    name = resolve_backend(backend)
    if name == "openai":
        return _call_openai(system, user, schema=schema, max_tokens=max_tokens,
                            model=model, reasoning_effort=reasoning_effort)
    return _call_claude(system, user, schema=schema, run=run)


def _as_call(item) -> tuple:
    """(system, user, schema) aus einem Batch-Item: (system, user)-Tupel oder
    dict mit den Schlüsseln system/user/schema."""
    if isinstance(item, dict):
        return item.get("system"), item.get("user"), item.get("schema")
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        return item[0], item[1], (item[2] if len(item) > 2 else None)
    raise LLMError(f"unbrauchbares Batch-Item: {item!r}")


def complete_json_batch(items, *, workers: int = 4, **kw) -> list:
    """Mehrere Prompts parallel; Reihenfolge = Eingabereihenfolge.

    Ein gescheitertes Item liefert None statt den ganzen Lauf abzubrechen: bei
    einer Simulation über hunderte Dokumente ist ein einzelner Aussetzer
    (CLI-Timeout, Rate-Limit) normal, und das Teilergebnis ist trotzdem
    auswertbar. Ein per Item übergebenes `schema` schlägt das Default-`schema`
    aus **kw.
    """
    items = list(items)
    if not items:
        return []

    def one(item):
        try:
            system, user, schema = _as_call(item)
            opts = dict(kw)
            if schema is not None:
                opts["schema"] = schema
            return complete_json(system, user, **opts)
        except Exception as exc:  # noqa: BLE001 — pro Item isolieren, s. Docstring
            print(f"[llm] Batch-Item fehlgeschlagen: {exc}")
            return None

    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        return list(pool.map(one, items))
