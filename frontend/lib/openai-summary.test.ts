// Spiegelt test_openai_summary.py aus dem Pipeline-Repo: die reinen Helfer
// (Response-Parsing, Payload-Bau) des OpenAI-Clients müssen sich exakt wie die
// Python-Seite verhalten — nie eine abgeschnittene/leere/verweigerte Antwort
// als Zusammenfassung durchlassen. Der HTTP-Aufruf selbst ist dünner Wrapper
// und wird (wie in Python) nicht getestet.
import { describe, expect, it } from "vitest";
import {
  OpenAIError,
  buildChatPayload,
  generateSummary,
  openAiKeys,
  parseChatCompletion,
} from "./openai-summary";

function resp(
  text: string | null,
  finish: string | null = "stop",
  refusal?: string,
): unknown {
  const message: Record<string, unknown> = { content: text };
  if (refusal !== undefined) message.refusal = refusal;
  return { choices: [{ finish_reason: finish, message }] };
}

describe("parseChatCompletion (Port von openai_summary._parse_response)", () => {
  it("liefert den Text bei finish_reason=stop", () => {
    expect(parseChatCompletion(resp("Das ist die Zusammenfassung."))).toBe(
      "Das ist die Zusammenfassung.",
    );
  });

  it("wirft bei Abschneidung (finish_reason=length)", () => {
    expect(() => parseChatCompletion(resp("halbe Zusammenfa", "length"))).toThrow(OpenAIError);
  });

  it("wirft bei leerem Text", () => {
    expect(() => parseChatCompletion(resp("   "))).toThrow(OpenAIError);
  });

  it("wirft ohne choices", () => {
    expect(() => parseChatCompletion({ choices: [] })).toThrow(OpenAIError);
  });

  // Zwilling zu test_parse_response_raises_on_fremder_schrift: 8 von 6.952
  // gespeicherten Zusammenfassungen trugen ein Wort in fremder Schrift.
  it("wirft bei Wörtern in fremder Schrift", () => {
    for (const text of [
      "Die Straße soll in обе Fahrtrichtungen befahrbar sein.",
      "Die Stadt baut digitale خدمات aus.",
      "Die Stadt plant 数字 Angebote.",
    ]) {
      expect(() => parseChatCompletion(resp(text))).toThrow(OpenAIError);
    }
  });

  it("lässt deutsche Sonderzeichen durch", () => {
    const text = "Für 5.000 € baut die Straße „Am Ölberg“ um – laut § 3 zu 50 %, µ-genau.";
    expect(parseChatCompletion(resp(text))).toBe(text);
  });

  it("wirft bei Refusal", () => {
    expect(() => parseChatCompletion(resp(null, "stop", "Ich kann das nicht."))).toThrow(
      OpenAIError,
    );
  });
});

const CONFIG = { model: "gpt-5.4-mini", maxCompletionTokens: 16000, reasoningEffort: "low" };

// Fake-fetch: liefert die Antworten der Reihe nach, protokolliert die RequestInits.
// Ein Eintrag { throw } simuliert einen Transportfehler (fetch rejected).
type FakeResp = { status: number; body?: unknown } | { throw: string };
function fakeFetch(responses: FakeResp[]) {
  const calls: RequestInit[] = [];
  const impl = (async (_url: string, init: RequestInit) => {
    calls.push(init);
    const r = responses[calls.length - 1];
    if (!r) throw new Error("fakeFetch: unerwarteter Aufruf");
    if ("throw" in r) throw new Error(r.throw);
    return {
      ok: r.status >= 200 && r.status < 300,
      status: r.status,
      // Quelle liest den Body genau EINMAL via .text() und parst selbst.
      text: async () => (typeof r.body === "string" ? r.body : JSON.stringify(r.body ?? "")),
    } as Response;
  }) as unknown as typeof fetch;
  return { impl, calls };
}

function authHeader(init: RequestInit): string {
  return (init.headers as Record<string, string>).Authorization;
}

describe("generateSummary Key-Failover", () => {
  // Widerruf (401), Sperre (403), Budget/Ratelimit (429), Request-Bug (400) und
  // Serverfehler (5xx) schalten ALLE auf den Backup-Key.
  it.each([401, 403, 429, 400, 500, 503])(
    "wechselt bei HTTP %i auf den Backup-Key und liefert dessen Antwort",
    async (status) => {
      const { impl, calls } = fakeFetch([
        { status, body: "boom" },
        { status: 200, body: resp("Backup-Zusammenfassung.") },
      ]);
      const text = await generateSummary("INPUT", CONFIG, {
        keys: ["primary", "backup"],
        fetchImpl: impl,
      });
      expect(text).toBe("Backup-Zusammenfassung.");
      expect(calls).toHaveLength(2);
      expect(authHeader(calls[0])).toBe("Bearer primary");
      expect(authHeader(calls[1])).toBe("Bearer backup");
    },
  );

  it("failovert bei Transportfehler/Timeout auf den Backup-Key", async () => {
    const { impl, calls } = fakeFetch([
      { throw: "network down" },
      { status: 200, body: resp("Nach Transportfehler.") },
    ]);
    const text = await generateSummary("INPUT", CONFIG, {
      keys: ["primary", "backup"],
      fetchImpl: impl,
    });
    expect(text).toBe("Nach Transportfehler.");
    expect(calls).toHaveLength(2);
    expect(authHeader(calls[1])).toBe("Bearer backup");
  });

  it("wirft Erschöpfung, wenn auch der letzte Key nur einen Transportfehler liefert", async () => {
    const { impl } = fakeFetch([{ throw: "conn reset" }]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: ["only"], fetchImpl: impl }),
    ).rejects.toThrow(/exhausted; last Transportfehler/);
  });

  it("probiert bei 500/400 alle Keys, bevor es wirft (letzter Body bleibt sichtbar)", async () => {
    const { impl, calls } = fakeFetch([
      { status: 500, body: "first" },
      { status: 500, body: "cause-detail" },
    ]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: ["primary", "backup"], fetchImpl: impl }),
    ).rejects.toThrow(/exhausted.*cause-detail/);
    expect(calls).toHaveLength(2);
  });

  it("wirft bei allen Keys 429 (Meldung nennt Erschöpfung)", async () => {
    const { impl } = fakeFetch([
      { status: 429, body: "budget" },
      { status: 429, body: "budget" },
    ]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: ["primary", "backup"], fetchImpl: impl }),
    ).rejects.toThrow(/exhausted/);
  });

  it("scrubt Key-Material aus dem Fehler-Body (OpenAIs 401-Echo)", async () => {
    const { impl } = fakeFetch([
      { status: 401, body: "Incorrect API key provided: sk-proj-SECRETmiddle1234ABCD." },
    ]);
    let err: Error | undefined;
    try {
      await generateSummary("INPUT", CONFIG, { keys: ["sk-proj-realkey000"], fetchImpl: impl });
    } catch (e) {
      err = e as Error;
    }
    expect(err?.message).not.toContain("sk-proj-SECRETmiddle1234ABCD");
    expect(err?.message).not.toContain("sk-proj-realkey000");
    expect(err?.message).toContain("sk-***");
  });

  it("wirft OpenAIError bei 200 mit Nicht-JSON-Body", async () => {
    const { impl } = fakeFetch([{ status: 200, body: "<html>oops</html>" }]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: ["only"], fetchImpl: impl }),
    ).rejects.toThrow(/non-JSON response body/);
  });

  it("wirft OPENAI_API_KEY not set ohne Keys", async () => {
    const { impl, calls } = fakeFetch([]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: [], fetchImpl: impl }),
    ).rejects.toThrow("OPENAI_API_KEY not set");
    expect(calls).toHaveLength(0);
  });

  it("liefert die Antwort mit nur einem konfigurierten Key (Backup-only)", async () => {
    const { impl, calls } = fakeFetch([{ status: 200, body: resp("Nur ein Key.") }]);
    const text = await generateSummary("INPUT", CONFIG, { keys: ["only"], fetchImpl: impl });
    expect(text).toBe("Nur ein Key.");
    expect(calls).toHaveLength(1);
  });

  it("wirft bei 200 mit finish_reason=length (Content-Fehler), kein weiterer Aufruf", async () => {
    const { impl, calls } = fakeFetch([{ status: 200, body: resp("halbe Zusammenfa", "length") }]);
    await expect(
      generateSummary("INPUT", CONFIG, { keys: ["primary", "backup"], fetchImpl: impl }),
    ).rejects.toThrow(OpenAIError);
    expect(calls).toHaveLength(1);
  });
});

describe("openAiKeys (geordnete, bereinigte Key-Liste)", () => {
  it("liefert Primär vor Backup", () => {
    expect(
      openAiKeys({ OPENAI_API_KEY: "primary", OPENAI_API_KEY_BACKUP: "backup" }),
    ).toEqual(["primary", "backup"]);
  });

  it("trimmt und lässt leere/whitespace-Keys weg", () => {
    expect(
      openAiKeys({ OPENAI_API_KEY: "  primary  ", OPENAI_API_KEY_BACKUP: "   " }),
    ).toEqual(["primary"]);
  });

  it("dedupliziert unter Erhalt der Reihenfolge", () => {
    expect(
      openAiKeys({ OPENAI_API_KEY: "same", OPENAI_API_KEY_BACKUP: "same" }),
    ).toEqual(["same"]);
  });

  it("liefert [] ohne konfigurierte Keys", () => {
    expect(openAiKeys({})).toEqual([]);
  });
});

describe("buildChatPayload (Port von openai_summary._build_payload)", () => {
  it("baut die REST-Struktur ohne temperature", () => {
    const payload = buildChatPayload("MODELL-INPUT", {
      model: "gpt-5.4-mini",
      maxCompletionTokens: 16000,
      reasoningEffort: "low",
    });
    expect(payload).toEqual({
      model: "gpt-5.4-mini",
      messages: [{ role: "user", content: "MODELL-INPUT" }],
      max_completion_tokens: 16000,
      reasoning_effort: "low",
    });
    expect("temperature" in payload).toBe(false);
  });
});
