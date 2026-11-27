import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/error-reporting/server-reporter", () => ({ reportServerError: vi.fn() }));

const F = "f-3a9c1e0b7d42";

function ordner(mitPrefix: boolean): string {
  const dir = mkdtempSync(join(tmpdir(), "storyalarm-"));
  const wurzel = mitPrefix ? join(dir, "storyalarm") : dir;
  mkdirSync(join(wurzel, "index"), { recursive: true });
  mkdirSync(join(wurzel, "funde", "melle"), { recursive: true });
  writeFileSync(
    join(wurzel, "index", "melle.json"),
    JSON.stringify({
      v: 1,
      slug: "melle",
      stand: "2026-10-12T04:12:00Z",
      funde: [
        { id: F, slug: "melle", titel: "Schulneubau", signale: ["kostensprung"] },
        { id: "../kaputt", titel: "x", signale: [] },
      ],
    }),
  );
  writeFileSync(join(wurzel, "funde", "melle", `${F}.json`), JSON.stringify({ id: F, titel: "Schulneubau" }));
  return dir;
}

/**
 * Lädt das Modul neu, mit einer Test-Abdeckung statt der aus dem Katalog
 * (welche Slugs ein Betreiber einträgt, ist Sache des Betriebs).
 */
async function frischesModul(dir: string, abdeckung: Record<string, string[]> = { osnabrueck: ["melle"] }) {
  vi.resetModules();
  const echt = (await vi.importActual<{ default: object }>("./storyalarm-katalog.json")).default;
  vi.doMock("./storyalarm-katalog.json", () => ({ default: { ...echt, abdeckung } }));
  process.env.STORYALARM_LOCAL_DIR = dir;
  return import("./storyalarm-data");
}

describe("storyalarm-data aus einem lokalen Ordner", () => {
  for (const mitPrefix of [true, false]) {
    it(`liest Index und Fund (Layout ${mitPrefix ? "mit" : "ohne"} Ordner storyalarm/)`, async () => {
      const m = await frischesModul(ordner(mitPrefix));
      const idx = await m.getStoryalarmIndex();
      expect(idx.funde.map((f) => f.id)).toEqual([F]);
      expect(idx.stand).toBe("2026-10-12T04:12:00Z");
      expect(idx.fehler).toBe(false);
      expect((await m.getFund(F))?.titel).toBe("Schulneubau");
    });
  }

  it("liefert null für unbekannte und unzulässige Ids, ohne die Datei zu suchen", async () => {
    const m = await frischesModul(ordner(true));
    expect(await m.getFund("f-000000000000")).toBeNull();
    expect(await m.getFund("../../etc/passwd")).toBeNull();
    expect(m.isValidFundId("f-3A9C1E0B7D42")).toBe(false);
  });

  it("liest nichts, solange keine Abdeckung eingetragen ist", async () => {
    const m = await frischesModul(ordner(true), {});
    expect(m.STORYALARM_SLUGS).toEqual([]);
    expect(await m.getStoryalarmIndex()).toEqual({ funde: [], stand: null, fehler: false });
    expect(await m.getFund(F)).toBeNull();
  });

  it("liefert einen leeren Stand, wenn es noch nichts gibt", async () => {
    const m = await frischesModul(mkdtempSync(join(tmpdir(), "storyalarm-leer-")));
    expect(await m.getStoryalarmIndex()).toEqual({ funde: [], stand: null, fehler: false });
    expect(await m.getStoryalarmVerweise()).toEqual({ vorlagen: {}, personen: {}, gremien: {}, sitzungen: {} });
  });
});
