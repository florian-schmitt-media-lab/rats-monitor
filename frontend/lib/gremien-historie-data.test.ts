import { afterEach, describe, expect, it, vi } from "vitest";

// Nach Ablauf der TTL darf der Seitenaufbau nicht auf GCS warten (Muster
// lib/modul-cache, 3708a0c): der alte Stand kommt sofort, geladen wird im
// Hintergrund. Das zweite fetch hängt absichtlich, wer darauf wartet, läuft
// in den Test-Timeout.
vi.mock("@/lib/error-reporting/server-reporter", () => ({ reportServerError: vi.fn() }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("getGremienHistorie", () => {
  it("liefert nach Ablauf sofort den alten Stand und lädt im Hintergrund nach", async () => {
    vi.resetModules();
    let jetzt = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => jetzt);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ stand: "alt" })))
      .mockReturnValueOnce(new Promise(() => {}));
    vi.stubGlobal("fetch", fetchMock);
    const { getGremienHistorie, REVALIDATE } = await import("./gremien-historie-data");

    expect(await getGremienHistorie("musterstadt")).toEqual({ stand: "alt" });
    jetzt += REVALIDATE * 1000 + 1;
    expect(await getGremienHistorie("musterstadt")).toEqual({ stand: "alt" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("ein GCS-Fehler beim Nachladen ersetzt eine geladene Historie nicht", async () => {
    vi.resetModules();
    let jetzt = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => jetzt);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ stand: "gut" })))
      .mockResolvedValue(new Response("", { status: 503 }));
    vi.stubGlobal("fetch", fetchMock);
    const { getGremienHistorie, REVALIDATE } = await import("./gremien-historie-data");

    await getGremienHistorie("musterstadt");
    jetzt += REVALIDATE * 1000 + 1;
    await getGremienHistorie("musterstadt");
    await new Promise((r) => setTimeout(r, 0));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(await getGremienHistorie("musterstadt")).toEqual({ stand: "gut" });
  });

  it("cacht je Kommune getrennt, und 404 heißt keine Historie", async () => {
    vi.resetModules();
    const fetchMock = vi.fn(async (url: string) =>
      url.endsWith("/lkos.json")
        ? new Response("", { status: 404 })
        : new Response(JSON.stringify({ stand: url.split("/").pop() })),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { getGremienHistorie } = await import("./gremien-historie-data");

    expect(await getGremienHistorie("musterstadt")).toEqual({ stand: "musterstadt.json" });
    expect(await getGremienHistorie("lkos")).toBeNull();
    expect(await getGremienHistorie("musterstadt")).toEqual({ stand: "musterstadt.json" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("lässt einen Slug, der keiner ist, nie in die URL", async () => {
    vi.resetModules();
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { getGremienHistorie } = await import("./gremien-historie-data");
    expect(await getGremienHistorie("../geheim")).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
