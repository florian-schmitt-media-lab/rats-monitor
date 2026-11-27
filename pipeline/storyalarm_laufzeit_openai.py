"""OpenAI-Laufzeit des Recherche-Agenten (Storyalarm Stufe 2, Nachtlauf).

Responses-API (`/v1/responses`) mit Function Calling über
`openai_client.post_chat(url=RESPONSES_URL)`, das Key-Failover bleibt damit
erhalten. **Warum nicht Chat Completions:** gpt-6-sol lehnt dort Function Tools
zusammen mit `reasoning_effort` ab (HTTP 400, Probelauf 2026-10-12: „use
/v1/responses or set reasoning_effort to 'none'“), und ohne Denken taugt das
Modell nicht für die Recherche.

Zustandslos: `store: false`, das Reasoning kommt verschlüsselt zurück
(`include: reasoning.encrypted_content`) und wird mit allen Ausgaben wieder
eingespielt. Kein `previous_response_id`, damit ein Failover auf den zweiten
Key mitten in der Schleife funktioniert und nichts bei OpenAI liegen bleibt.

Die Werkzeuge sind `storyalarm_recherche.WERKZEUGE`, ausgeführt über
`werkzeuge.aufruf`; der Abschluss kommt als Structured Output nach dem Schema
des Auftrags.

Drei Bremsen, alle in einem Lauf wirksam:
- **Werkzeugdeckel** `max_aufrufe` (`STORYALARM_RECHERCHE_MAX_AUFRUFE`, 25):
  danach bekommt jeder weitere Werkzeugruf eine Fehlermeldung als Antwort und
  der nächste Aufruf läuft mit `tool_choice: none`, also als Abschluss.
- **Tokenbudget** `max_input_tokens` (`STORYALARM_RECHERCHE_MAX_INPUT_TOKENS`,
  150000) über alle Aufrufe: reicht es absehbar nur noch für einen Aufruf, ist
  er der Abschluss. Reicht es für keinen mehr, läuft trotzdem genau ein
  Abschluss (das Budget kann also um einen Aufruf überschritten werden);
  liefert auch der nichts, endet der Lauf mit `budget`.
- **Abschlusszwang**: antwortet das Modell ohne Werkzeugruf, aber ohne
  brauchbares JSON (Prosa, abgeschnitten), folgt genau eine Aufforderung mit
  `tool_choice: none`; danach endet der Lauf ohne Dossier.

Die Kosten sind Listenpreis ohne Cache-Rabatt (`llm.PREISE_JE_M`), also eine
Obergrenze; die gecachten Tokens stehen getrennt in `usage`.
"""
import json
import time

import llm
import openai_client
import s3util
import storyalarm_recherche

STELLE = "storyalarm_recherche"
MAX_AUFRUFE = 25
MAX_INPUT_TOKENS = 150000
# Reasoning-Tokens zählen mit; high denkt lang, das Dossier selbst hat einige
# tausend Tokens. Ein zu knappes Limit endet an `length` und kostet einen
# Abschlusszwang.
MAX_COMPLETION_TOKENS = 32000
TIMEOUT = 600
AUFFORDERUNG = ("Gib jetzt das Dossier als ein JSON-Objekt nach dem vorgegebenen Schema zurück, "
                "mit dem, was du bis hierher belegt hast.")


def _int(env, name, default):
    try:
        return int(str(env.get(name) or "").strip() or default)
    except ValueError:
        return default


def budget_aus_env(env=None) -> dict:
    env = s3util._ENV if env is None else env
    return {"max_aufrufe": _int(env, "STORYALARM_RECHERCHE_MAX_AUFRUFE", MAX_AUFRUFE),
            "max_input_tokens": _int(env, "STORYALARM_RECHERCHE_MAX_INPUT_TOKENS", MAX_INPUT_TOKENS)}


def _preis(modell):
    if modell in llm.PREISE_JE_M:
        return llm.PREISE_JE_M[modell]
    passend = [k for k in llm.PREISE_JE_M if str(modell or "").startswith(k)]
    if passend:
        return llm.PREISE_JE_M[max(passend, key=len)]
    # Unbekanntes Modell: der höchste bekannte Preis, damit das Budget eher zu früh greift.
    return max(llm.PREISE_JE_M.values())


def kosten_usd(modell, usage) -> float:
    ein, aus = _preis(modell)
    return ((usage.get("prompt_tokens") or 0) * ein + (usage.get("completion_tokens") or 0) * aus) / 1e6


def _werkzeuge_responses():
    """`storyalarm_recherche.WERKZEUGE` im flachen Format der Responses-API."""
    return [{"type": "function", **w["function"]} for w in storyalarm_recherche.WERKZEUGE]


def _text_format(schema):
    rf = llm.openai_response_format(schema)["json_schema"]
    return {"format": {"type": "json_schema", "name": rf["name"], "schema": rf["schema"],
                       "strict": rf.get("strict", True)}}


def _ausgabetext(data):
    teile = []
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for c in item.get("content") or []:
                if c.get("type") == "output_text":
                    teile.append(c.get("text") or "")
                elif c.get("type") == "refusal":
                    return None
    return "".join(teile) or None


def _parse(data):
    """Dossier aus einer Abschlussantwort oder None (abgeschnitten, Prosa, Verweigerung)."""
    if (data.get("status") or "completed") != "completed":
        return None
    text = _ausgabetext(data)
    if not text:
        return None
    try:
        d = llm.extract_json(text)
    except llm.LLMError:
        return None
    return d or None


class OpenAILaufzeit:
    name = "openai"

    def __init__(self, post_chat=None, modell=None, effort=None, uhr=time.monotonic, log=print):
        self._post = post_chat or openai_client.post_chat
        self.modell = modell or llm.modell(STELLE)
        self.effort = effort or llm.effort(STELLE)
        self._uhr = uhr
        self._log = log

    def _payload(self, auftrag, eingabe, zwingen):
        return {"model": self.modell, "instructions": auftrag["system"], "input": eingabe,
                "tools": _werkzeuge_responses(), "tool_choice": "none" if zwingen else "auto",
                "text": _text_format(auftrag["schema"]), "reasoning": {"effort": self.effort},
                "max_output_tokens": MAX_COMPLETION_TOKENS, "store": False,
                "include": ["reasoning.encrypted_content"]}

    def fuehre_aus(self, auftrag, werkzeuge, budget) -> dict:
        b = {**budget_aus_env({}), **{k: v for k, v in (budget or {}).items() if v is not None}}
        max_aufrufe, max_in = int(b["max_aufrufe"]), int(b["max_input_tokens"])
        start = self._uhr()
        eingabe = [{"role": "user", "content": auftrag["user"]}]
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "reasoning_tokens": 0}
        runden, aufrufe, letzter, vorletzter = [], 0, 0, 0
        abschluss_gelaufen = False
        erzwungen = aufgefordert = False
        dossier, abbruch = None, None

        def ergebnis():
            return {"dossier": dossier, "abbruch": abbruch, "laufzeit": self.name, "modell": self.modell,
                    "usage": usage, "kosten_usd": round(kosten_usd(self.modell, usage), 6),
                    "aufrufe": aufrufe, "runden": runden, "erzwungen": erzwungen,
                    "sekunden": round(self._uhr() - start, 1)}

        for _ in range(max_aufrufe + 4):
            # Die Eingabe wächst mit jeder Runde um die Werkzeugergebnisse; die
            # Schätzung der nächsten Runde nimmt das letzte Wachstum mit.
            wachstum = max(0, letzter - vorletzter)
            naechster = letzter + wachstum
            ueber = bool(runden) and usage["prompt_tokens"] + naechster > max_in
            if ueber and abschluss_gelaufen:
                abbruch = "budget"
                return ergebnis()
            # Ein Abschluss läuft immer, notfalls einen Aufruf über dem Budget: sonst
            # wäre die bezahlte Recherche ohne Ergebnis verloren (Probelauf Nr. 1).
            zwingen = bool(erzwungen or aufrufe >= max_aufrufe or ueber
                           or (runden and usage["prompt_tokens"] + 2 * naechster + wachstum > max_in))
            erzwungen = erzwungen or zwingen
            try:
                data = self._post(self._payload(auftrag, eingabe, zwingen), timeout=TIMEOUT,
                                  error_cls=llm.LLMError, url=openai_client.RESPONSES_URL)
            except llm.LLMError as ex:
                abbruch = f"fehler: {ex}"[:300]
                return ergebnis()
            u = data.get("usage") or {}
            vorletzter, letzter = letzter, u.get("input_tokens") or 0
            abschluss_gelaufen = abschluss_gelaufen or zwingen
            usage["prompt_tokens"] += letzter
            usage["completion_tokens"] += u.get("output_tokens") or 0
            usage["cached_tokens"] += (u.get("input_tokens_details") or {}).get("cached_tokens") or 0
            usage["reasoning_tokens"] += (u.get("output_tokens_details") or {}).get("reasoning_tokens") or 0
            ausgabe = data.get("output") or []
            rufe = [i for i in ausgabe if i.get("type") == "function_call"]
            runde = {"prompt_tokens": letzter, "completion_tokens": u.get("output_tokens") or 0,
                     "cached_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens") or 0,
                     "werkzeuge": [r.get("name") for r in rufe], "erzwungen": zwingen,
                     "status": data.get("status")}
            runden.append(runde)
            self._log(f"[storyalarm-recherche] {auftrag.get('id')} Runde {len(runden)}: "
                      f"{runde['prompt_tokens']} ein, {runde['completion_tokens']} aus, "
                      f"Werkzeuge {runde['werkzeuge'] or '-'}{' (Abschluss)' if zwingen else ''}")
            # Alle Ausgaben (Reasoning, Aufrufe, Text) gehen zurück in die Eingabe.
            eingabe.extend(ausgabe)
            if rufe:
                for r in rufe:
                    if aufrufe >= max_aufrufe:
                        antwort = {"fehler": "Werkzeugdeckel erreicht; schließe mit dem Belegten ab."}
                    else:
                        aufrufe += 1
                        try:
                            args = json.loads(r.get("arguments") or "{}")
                        except ValueError:
                            args = None
                        antwort = (werkzeuge.aufruf(r.get("name"), args) if isinstance(args, dict)
                                   else {"fehler": "Argumente sind kein JSON-Objekt"})
                    eingabe.append({"type": "function_call_output", "call_id": r.get("call_id"),
                                    "output": json.dumps(antwort, ensure_ascii=False)})
                continue
            dossier = _parse(data)
            if dossier is not None:
                return ergebnis()
            if aufgefordert:
                abbruch = "budget" if usage["prompt_tokens"] + letzter + max(0, letzter - vorletzter) > max_in \
                    else "kein Dossier"
                return ergebnis()
            aufgefordert = erzwungen = True
            eingabe.append({"role": "user", "content": AUFFORDERUNG})
        abbruch = "zu viele Runden"
        return ergebnis()
