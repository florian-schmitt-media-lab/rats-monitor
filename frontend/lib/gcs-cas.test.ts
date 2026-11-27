import { describe, expect, it } from "vitest";
import { casUpdate, leseMitGeneration, type CasFileLike } from "./gcs-cas";

/** Eine Datei im Speicher mit Generationen wie GCS; `konflikte` simuliert fremde Schreiber. */
function speicherDatei(inhalt: unknown | null, konflikte = 0) {
  let daten = inhalt === null ? null : JSON.stringify(inhalt);
  let generation = inhalt === null ? 0 : 1;
  let rest = konflikte;
  const saves: string[] = [];
  const file: CasFileLike = {
    async getMetadata() {
      if (daten === null) throw Object.assign(new Error("nf"), { code: 404 });
      return [{ generation: String(generation) }];
    },
    async download() {
      if (daten === null) throw Object.assign(new Error("nf"), { code: 404 });
      return [Buffer.from(daten)];
    },
    async save(d, opts) {
      if (rest > 0) {
        rest--;
        generation++;
        throw Object.assign(new Error("precondition"), { code: 412 });
      }
      if (opts.preconditionOpts.ifGenerationMatch !== generation) {
        throw Object.assign(new Error("precondition"), { code: 412 });
      }
      daten = d;
      generation++;
      saves.push(d);
    },
  };
  return { file, saves, inhalt: () => (daten === null ? null : JSON.parse(daten)) };
}

const parse = (x: unknown) => (x ?? { n: 0 }) as { n: number };

describe("casUpdate", () => {
  it("legt eine fehlende Datei an", async () => {
    const d = speicherDatei(null);
    expect(await casUpdate(d.file, parse, (s) => ({ n: s.n + 1 }))).toEqual({ n: 1 });
    expect(d.inhalt()).toEqual({ n: 1 });
  });

  it("liest nach einem Schreibkonflikt neu und schreibt auf den neuen Stand", async () => {
    const d = speicherDatei({ n: 5 }, 2);
    expect(await casUpdate(d.file, parse, (s) => ({ n: s.n + 1 }))).toEqual({ n: 6 });
    expect(d.saves).toHaveLength(1);
  });

  it("schreibt nicht, wenn die Änderung null liefert", async () => {
    const d = speicherDatei({ n: 5 });
    expect(await casUpdate(d.file, parse, () => null)).toEqual({ n: 5 });
    expect(d.saves).toHaveLength(0);
  });

  it("gibt nach fünf Konflikten auf", async () => {
    const d = speicherDatei({ n: 5 }, 9);
    await expect(casUpdate(d.file, parse, (s) => ({ n: s.n + 1 }))).rejects.toThrow(/Konflikt/);
  });

  it("liest den Stand samt Generation", async () => {
    expect(await leseMitGeneration(speicherDatei(null).file, parse)).toEqual({ wert: { n: 0 }, generation: 0 });
  });
});
