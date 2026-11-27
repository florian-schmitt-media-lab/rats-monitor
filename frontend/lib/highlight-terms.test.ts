import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";

// Der Reporter wird gemockt: er zieht (ueber @/lib/client-context) Browser-
// Globals nach und ist unter Vitest gar nicht ladbar. Der Mock haelt zugleich
// fest, ob wir gemeldet haben — genau das ist hier Teil des Vertrags.
const reportError = vi.fn();
vi.mock("./error-reporting/reporter", () => ({
  reportError: (...args: unknown[]) => reportError(...args),
}));

import { fetchHighlightTerms } from "./highlight-terms";

function mockJson(body: unknown, ok = true, status = 200) {
  const fn = vi.fn(async (_url: string, _init?: unknown) => ({
    ok,
    status,
    json: async () => body,
  }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => {
  reportError.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("fetchHighlightTerms", () => {
  it("leeres/whitespace-q -> [] ohne Netzaufruf", async () => {
    const fn = mockJson({ terms: ["x"] });
    expect(await fetchHighlightTerms("")).toEqual([]);
    expect(await fetchHighlightTerms("   ")).toEqual([]);
    expect(fn).not.toHaveBeenCalled();
    expect(reportError).not.toHaveBeenCalled();
  });

  it("reicht die Varianten des Service durch", async () => {
    const fn = mockJson({
      q: "Ost-viertel",
      terms: ["Ost-viertel", "Ost viertel", "Ostviertel"],
    });
    const terms = await fetchHighlightTerms("Ost-viertel");
    expect(terms).toEqual(["Ost-viertel", "Ost viertel", "Ostviertel"]);
    const url = String(fn.mock.calls[0][0]);
    expect(url).toContain("/terms?q=Ost-viertel");
    expect(reportError).not.toHaveBeenCalled();
  });

  it("kodiert den Suchbegriff in der URL", async () => {
    const fn = mockJson({ terms: ["a b"] });
    await fetchHighlightTerms("  a b&c  ");
    expect(String(fn.mock.calls[0][0])).toContain("/terms?q=a%20b%26c");
  });

  it("HTTP 404 -> Fallback [q], und meldet den Fehler", async () => {
    mockJson(null, false, 404);
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).toHaveBeenCalledTimes(1);
    expect(reportError.mock.calls[0][1]).toEqual({
      action: "highlight-terms",
      q: "klima",
    });
  });

  it("HTTP 500 -> Fallback [q]", async () => {
    mockJson(null, false, 500);
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).toHaveBeenCalledTimes(1);
  });

  it("kaputtes JSON -> Fallback [q]", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => {
          throw new SyntaxError("Unexpected token < in JSON at position 0");
        },
      })),
    );
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).toHaveBeenCalledTimes(1);
  });

  it("terms kein Array -> Fallback [q]", async () => {
    mockJson({ terms: "klima" });
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).toHaveBeenCalledTimes(1);
  });

  it("terms mit Nicht-Strings -> Fallback [q]", async () => {
    mockJson({ terms: ["klima", 42] });
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).toHaveBeenCalledTimes(1);
  });

  it("leeres terms-Array -> Fallback [q] (nie leer bei nichtleerem q)", async () => {
    mockJson({ terms: [] });
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
  });

  it("Antwort ohne terms-Feld -> Fallback [q]", async () => {
    mockJson({ q: "klima" });
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
  });

  it("Timeout (eigener Abort) -> Fallback [q], KEINE Fehlermeldung", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: { signal: AbortSignal }) =>
          new Promise((_res, rej) => {
            init.signal.addEventListener("abort", () => {
              const err = new Error("This operation was aborted");
              err.name = "AbortError";
              rej(err);
            });
          }),
      ),
    );
    const p = fetchHighlightTerms("klima");
    await vi.advanceTimersByTimeAsync(2000);
    expect(await p).toEqual(["klima"]);
    expect(reportError).not.toHaveBeenCalled();
  });

  it("transienter Netzfehler -> Fallback [q], KEINE Fehlermeldung", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    expect(await fetchHighlightTerms("klima")).toEqual(["klima"]);
    expect(reportError).not.toHaveBeenCalled();
  });
});
