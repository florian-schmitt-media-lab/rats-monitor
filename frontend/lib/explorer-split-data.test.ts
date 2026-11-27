import { afterEach, describe, expect, it, vi } from "vitest";

// Der Archiv-Loader speist die force-static Archiv-Route. Liefert er bei
// einem GCS-Fehler `[]`, cacht ISR einen leeren Teil fuer fuenf Minuten und
// der Explorer meldet ein vollstaendiges Archiv. Er muss deshalb werfen —
// ausser die Datei fehlt wirklich (halber Rollout).
vi.mock("@/lib/error-reporting/server-reporter", () => ({ reportServerError: vi.fn() }));

async function ladeMit(status: number, body: unknown = { records: [] }) {
  vi.resetModules();
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
  const mod = await import("./explorer-split-data");
  return mod.getExplorerArchiv();
}

afterEach(() => vi.unstubAllGlobals());

describe("getExplorerArchiv", () => {
  it("liefert die Records", async () => {
    await expect(ladeMit(200, { records: [{ id: "a" }] })).resolves.toEqual([{ id: "a" }]);
  });

  it("liefert nichts, wenn die Datei fehlt", async () => {
    await expect(ladeMit(404)).resolves.toEqual([]);
  });

  it("wirft bei einem Serverfehler", async () => {
    await expect(ladeMit(503)).rejects.toThrow("HTTP 503");
  });

  it("wirft bei unbrauchbarem Inhalt", async () => {
    await expect(ladeMit(200, { etwas: 1 })).rejects.toThrow("keine records");
  });
});

// Nach Ablauf der TTL wartet der Seitenaufbau nicht auf GCS (lib/modul-cache,
// 3708a0c): alter Stand sofort, Nachladen im Hintergrund. Das zweite fetch
// hängt absichtlich, wer darauf wartet, läuft in den Test-Timeout.
describe("Modul-Cache der geteilten Indexe", () => {
  const AKTUELL = { records: [{ id: "alt" }], schnitt: "2026-03-01", archiv: [] };

  async function ladeZweimal<T>(abruf: (mod: typeof import("./explorer-split-data")) => Promise<T>, body: unknown) {
    vi.resetModules();
    let jetzt = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => jetzt);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(body)))
      .mockReturnValueOnce(new Promise(() => {}));
    vi.stubGlobal("fetch", fetchMock);
    const mod = await import("./explorer-split-data");
    const { REVALIDATE } = await import("./explorer-data");
    const erst = await abruf(mod);
    jetzt += REVALIDATE * 1000 + 1;
    const dann = await abruf(mod);
    return { erst, dann, fetchMock };
  }

  afterEach(() => vi.restoreAllMocks());

  it("Aktuell-Teil: nach Ablauf alter Stand sofort", async () => {
    const { erst, dann, fetchMock } = await ladeZweimal((m) => m.getExplorerAktuell(), AKTUELL);
    expect(dann).toEqual(erst);
    expect(dann.records).toEqual([{ id: "alt" }]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("Archiv-Teil: nach Ablauf alter Stand sofort", async () => {
    const { dann, fetchMock } = await ladeZweimal((m) => m.getExplorerArchiv(), { records: [{ id: "alt" }] });
    expect(dann).toEqual([{ id: "alt" }]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("bustSplitCache lässt den nächsten Abruf auf frische Daten warten", async () => {
    vi.resetModules();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ records: [{ id: "alt" }] })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ records: [{ id: "neu" }] })));
    vi.stubGlobal("fetch", fetchMock);
    const mod = await import("./explorer-split-data");
    expect(await mod.getExplorerArchiv()).toEqual([{ id: "alt" }]);
    mod.bustSplitCache();
    expect(await mod.getExplorerArchiv()).toEqual([{ id: "neu" }]);
  });
});
