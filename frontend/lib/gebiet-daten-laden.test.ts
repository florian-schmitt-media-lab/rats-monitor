import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const antwort = (kommunen: string[]) =>
  new Response(
    JSON.stringify({ kommunen: kommunen.map((top) => ({ top, mitglieder: [] })), wirkung: {}, erfassung: {} }),
    { status: 200 }
  );

describe("ladeGebietsDaten", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.resetModules();
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("Vorladen und Öffnen teilen sich EINEN Abruf", async () => {
    const { ladeGebietsDaten } = await import("./gebiet-daten-laden");
    fetchMock.mockResolvedValue(antwort(["Melle"]));
    const [a, b] = await Promise.all([ladeGebietsDaten(), ladeGebietsDaten()]);
    expect(a.kommunen[0].top).toBe("Melle");
    expect(b).toBe(a);
    // Und ein späteres Öffnen braucht gar kein Netz mehr.
    await ladeGebietsDaten();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("ein gescheiterter Abruf blockiert den nächsten Versuch nicht", async () => {
    const { ladeGebietsDaten } = await import("./gebiet-daten-laden");
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 500 }));
    await expect(ladeGebietsDaten()).rejects.toThrow("500");
    fetchMock.mockResolvedValueOnce(antwort(["Bramsche"]));
    expect((await ladeGebietsDaten()).kommunen[0].top).toBe("Bramsche");
  });

  it("gemerkteGebietsDaten ist erst nach dem Laden gefüllt", async () => {
    const { ladeGebietsDaten, gemerkteGebietsDaten } = await import("./gebiet-daten-laden");
    expect(gemerkteGebietsDaten()).toBeNull();
    fetchMock.mockResolvedValue(antwort(["Melle"]));
    await ladeGebietsDaten();
    expect(gemerkteGebietsDaten()?.kommunen[0].top).toBe("Melle");
  });
});
