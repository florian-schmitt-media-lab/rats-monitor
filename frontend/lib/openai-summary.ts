// Dünner Client für die OpenAI-Kurzzusammenfassung (Chat-Completions-REST-API),
// TS-Port von openai_summary.py aus dem Pipeline-Repo. Modell/Reasoning/Token-
// Budget kommen NICHT von hier, sondern aus dem publizierten Prompt-Artefakt
// (lib/summary-prompt-data.ts) — die Python-Seite bleibt die Quelle. Fehler
// werden als OpenAIError geworfen (nie eine abgeschnittene/leere/verweigerte
// Antwort speichern); die reinen Helfer spiegeln test_openai_summary.py.
// NUR aus Server-Code aufrufen (OPENAI_API_KEY).

const API_URL = "https://api.openai.com/v1/chat/completions";

export class OpenAIError extends Error {}

export type ChatConfig = {
  model: string;
  maxCompletionTokens: number;
  reasoningEffort: string;
};

// Reasoning-Modelle akzeptieren nur die Default-Temperatur -> temperature wird
// bewusst NICHT gesetzt (wie openai_summary._build_payload).
export function buildChatPayload(modelInput: string, config: ChatConfig): Record<string, unknown> {
  return {
    model: config.model,
    messages: [{ role: "user", content: modelInput }],
    max_completion_tokens: config.maxCompletionTokens,
    reasoning_effort: config.reasoningEffort,
  };
}

// Schriften, die in einer deutschen Kurzzusammenfassung nie vorkommen
// (Kyrillisch, Armenisch, Hebräisch, Arabisch, indische Schriften bis Thai,
// Hangul, CJK). gpt-5.4-mini streut selten ein Wort daraus ein (8 von 6.952
// Einträgen am 2026-09-23). Griechisch bleibt erlaubt. Zwilling:
// openai_summary.FREMDE_SCHRIFT.
const FREMDE_SCHRIFT =
  /[\u0400-\u052F\u0530-\u05FF\u0600-\u06FF\u0750-\u077F\u0900-\u0E7F\u1100-\u11FF\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF]/;

/**
 * Extrahiert den Zusammenfassungstext aus der Chat-Completions-Antwort.
 * Wirft OpenAIError, wenn kein Kandidat kam, die Antwort nicht sauber mit
 * finish_reason='stop' endete (z. B. 'length' = Token-Budget aufgebraucht)
 * oder der Text leer ist (Port von openai_summary._parse_response).
 */
export function parseChatCompletion(data: unknown): string {
  const choices = (data as { choices?: unknown[] } | null)?.choices;
  const ch = (Array.isArray(choices) ? choices[0] : null) as {
    finish_reason?: unknown;
    message?: { refusal?: unknown; content?: unknown };
  } | null;
  if (!ch) throw new OpenAIError("no choices in response");
  const finish = ch.finish_reason;
  if (finish !== null && finish !== undefined && finish !== "stop") {
    throw new OpenAIError(`unexpected finish_reason: ${finish}`);
  }
  const msg = ch.message ?? {};
  if (msg.refusal) throw new OpenAIError(`model refusal: ${msg.refusal}`);
  const text = typeof msg.content === "string" ? msg.content.trim() : "";
  if (!text) throw new OpenAIError("empty response text");
  const fremd = FREMDE_SCHRIFT.exec(text);
  if (fremd) {
    const i = fremd.index;
    throw new OpenAIError(`fremde Schrift im Text: ${JSON.stringify(text.slice(Math.max(0, i - 30), i + 11))}`);
  }
  return text;
}

/**
 * Geordnete, bereinigte OpenAI-Key-Liste für das Failover: Primär
 * (OPENAI_API_KEY) vor Backup (OPENAI_API_KEY_BACKUP), getrimmt, leere
 * weggelassen, unter Erhalt der Reihenfolge dedupliziert. Kein Key konfiguriert
 * -> []. Match zur Python-Seite (openai_client.api_keys).
 */
export function openAiKeys(env: Record<string, string | undefined>): string[] {
  const out: string[] = [];
  for (const raw of [env.OPENAI_API_KEY, env.OPENAI_API_KEY_BACKUP]) {
    const key = (raw ?? "").trim();
    if (key && !out.includes(key)) out.push(key);
  }
  return out;
}

// Key-Material aus einem (Fehler-)Body entfernen, bevor er in eine Exception
// (und via Error-Reporting-Mail nach außen) wandert: OpenAIs 401-Body echot ein
// maskiertes Key-Fragment ("sk-…***…abcd") zurück. Match zu openai_client._scrub.
function scrubKeys(text: string, keys: string[]): string {
  let out = text;
  for (const k of keys) if (k) out = out.split(k).join("sk-***");
  return out.replace(/sk-[A-Za-z0-9_-]{6,}/g, "sk-***");
}

// Client-seitiger Timeout (ms): ein hängender Primär-Key soll auf den Backup
// failovern statt bis zum Plattform-Limit zu blockieren (Python: 120s/180s).
const DEFAULT_TIMEOUT_MS = 120_000;

/**
 * Erzeugt die Kurzzusammenfassung EINER Ratsvorlage aus dem fertigen
 * Modell-Input (lib/summary-input.ts). Wirft OpenAIError bei fehlendem Key,
 * HTTP-/Transportfehler oder unbrauchbarer Antwort.
 *
 * Failover: JEDER Fehlschlag eines Keys (Transportfehler/Timeout ODER jeder
 * Nicht-2xx-Status, inkl. 401/403/429/400/5xx) probiert den nächsten Key; erst
 * wenn alle durch sind, wird geworfen. Ein 200 mit inhaltlichem Problem
 * (finish_reason/refusal/leer) ist KEIN Key-Problem und failovert nicht. Match
 * zur Python-Seite (openai_client.post_chat).
 */
export async function generateSummary(
  modelInput: string,
  config: ChatConfig,
  opts?: { keys?: string[]; fetchImpl?: typeof fetch; timeoutMs?: number },
): Promise<string> {
  const keys = opts?.keys ?? openAiKeys(process.env);
  const doFetch = opts?.fetchImpl ?? fetch;
  const timeoutMs = opts?.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  if (keys.length === 0) throw new OpenAIError("OPENAI_API_KEY not set");
  const payload = JSON.stringify(buildChatPayload(modelInput, config));
  let last = "kein Versuch";
  for (let i = 0; i < keys.length; i++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let res: Response;
    try {
      res = await doFetch(API_URL, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${keys[i]}`,
          "Content-Type": "application/json",
        },
        body: payload,
        signal: controller.signal,
      });
    } catch (err) {
      last = `Transportfehler: ${err}`;
      continue;
    } finally {
      clearTimeout(timer);
    }
    if (res.ok) {
      // Body genau EINMAL als Text lesen, dann parsen: ein fetch-Stream lässt
      // sich nicht zweimal lesen (kein .json() + .text()-Fallback). Ein
      // Nicht-JSON-200 (z.B. HTML-Fehlerseite eines Proxys) wird als OpenAIError
      // gewrappt (wie openai_client), nicht als roher SyntaxError.
      const raw = await res.text();
      let data: unknown;
      try {
        data = JSON.parse(raw);
      } catch {
        throw new OpenAIError(`non-JSON response body: ${scrubKeys(raw.slice(0, 300), keys)}`);
      }
      return parseChatCompletion(data); // Content-Fehler wirft hier -> kein Failover.
    }
    // Jeder Nicht-2xx = dieser Key/Request ging nicht durch -> nächster Key.
    const body = await res.text().catch(() => "");
    last = `HTTP ${res.status}: ${scrubKeys(body.slice(0, 300), keys)}`;
  }
  throw new OpenAIError(`all API keys exhausted; last ${last}`);
}
