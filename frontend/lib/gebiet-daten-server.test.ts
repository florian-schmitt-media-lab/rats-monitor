import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Die beiden Index-Loader sind die Netzgrenze (GCS); alles dahinter läuft echt.
const explorer = vi.fn();
vi.mock("@/lib/explorer-data", () => ({ getExplorerData: () => explorer() }));
// `after` braucht einen Request-Kontext; hier läuft der Rückruf einfach sofort.
vi.mock("next/server", () => ({ after: (fn: () => unknown) => void fn() }));
vi.mock("@/lib/error-reporting/server-reporter", () => ({ reportServerError: vi.fn() }));
vi.mock("@/lib/sitzungen-data", () => ({ getSitzungenData: async () => [] }));

const vorlage = (stadt: string) => ({ id: stadt, slug: stadt.toLowerCase(), stadt });

/** Ein Index-Abruf, den der Test von Hand beendet. */
function haengenderAbruf() {
  let loese!: (v: unknown[]) => void;
  const p = new Promise<unknown[]>((r) => (loese = r));
  return { p, loese };
}

describe("getGebietsDaten", () => {
  beforeEach(() => {
    vi.resetModules();
    explorer.mockReset();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-09-24T10:00:00+02:00"));
  });
  afterEach(() => vi.useRealTimers());

  it("liefert nach Ablauf der Frist sofort den alten Stand und rechnet im Hintergrund nach", async () => {
    const { getGebietsDaten } = await import("./gebiet-daten-server");
    explorer.mockResolvedValueOnce([vorlage("Bramsche")]);
    expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Bramsche"]);

    // Frist abgelaufen, derselbe Tag: der Index-Abruf hängt (kalter GCS-Download).
    vi.setSystemTime(new Date("2026-09-24T11:00:00+02:00"));
    const abruf = haengenderAbruf();
    explorer.mockReturnValueOnce(abruf.p);

    // Der Aufrufer wartet NICHT auf den hängenden Abruf.
    expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Bramsche"]);

    abruf.loese([vorlage("Bramsche"), vorlage("Melle")]);
    await vi.waitFor(async () =>
      expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Bramsche", "Melle"])
    );
    // Zwei Aufrufe während des Nachrechnens lösen nur EINEN Abruf aus.
    expect(explorer).toHaveBeenCalledTimes(2);
  });

  it("rechnet über Mitternacht neu, statt die Zahlen von gestern zu liefern", async () => {
    const { getGebietsDaten } = await import("./gebiet-daten-server");
    explorer.mockResolvedValueOnce([vorlage("Bramsche")]);
    await getGebietsDaten();

    vi.setSystemTime(new Date("2026-09-25T00:30:00+02:00"));
    explorer.mockResolvedValueOnce([vorlage("Melle")]);
    expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Melle"]);
  });

  it("hängt sich nach Mitternacht nicht an einen Lauf von gestern", async () => {
    const { getGebietsDaten } = await import("./gebiet-daten-server");
    const gestern = haengenderAbruf();
    explorer.mockReturnValueOnce(gestern.p);
    vi.setSystemTime(new Date("2026-09-24T23:59:58+02:00"));
    const alt = getGebietsDaten();

    vi.setSystemTime(new Date("2026-09-25T00:00:01+02:00"));
    explorer.mockResolvedValueOnce([vorlage("Melle")]);
    expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Melle"]);

    // Der späte Lauf von gestern überschreibt den neuen Stand nicht.
    gestern.loese([vorlage("Bramsche")]);
    await alt;
    expect((await getGebietsDaten()).kommunen.map((k) => k.top)).toEqual(["Melle"]);
    expect(explorer).toHaveBeenCalledTimes(2);
  });
});
