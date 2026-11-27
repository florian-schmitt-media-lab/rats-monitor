// Der Schreibpfad "als behandelt markieren" auf feedback/<id>.json: Read-
// Modify-Write MIT GCS-Generation-Precondition, damit zwei Admins, die
// gleichzeitig klicken, sich nicht gegenseitig spurlos überschreiben.
// Getestet gegen ein Fake-File-Doppel (wie summaries-store.test.ts).
import { describe, expect, it } from "vitest";
import { setHandledInFile, type FeedbackFileLike } from "./feedback-store";

class Fake412 extends Error {
  code = 412;
}

class Fake404 extends Error {
  code = 404;
}

class FakeFile implements FeedbackFileLike {
  data: string | null;
  generation = 1;
  saves = 0;
  parallelWriter: (() => void) | null = null;

  constructor(initial: Record<string, unknown> | null) {
    this.data = initial === null ? null : JSON.stringify(initial);
  }

  async getMetadata(): Promise<[{ generation?: number }]> {
    if (this.data === null) throw new Fake404("no such object");
    return [{ generation: this.generation }];
  }

  async download(): Promise<[Buffer]> {
    if (this.data === null) throw new Fake404("no such object");
    return [Buffer.from(this.data, "utf8")];
  }

  async save(data: string, options: { preconditionOpts?: { ifGenerationMatch?: number } }) {
    if (this.parallelWriter) {
      const w = this.parallelWriter;
      this.parallelWriter = null;
      w();
    }
    const expected = options.preconditionOpts?.ifGenerationMatch;
    // Wie GCS: ein gelöschtes Objekt legt nur ifGenerationMatch 0 neu an.
    if (this.data === null && expected !== 0) {
      throw new Fake412("object gone");
    }
    if (expected !== undefined && this.data !== null && expected !== this.generation) {
      throw new Fake412(`generation mismatch: erwartet ${expected}, ist ${this.generation}`);
    }
    this.data = data;
    this.generation += 1;
    this.saves += 1;
  }

  record(): Record<string, unknown> {
    return JSON.parse(this.data ?? "null");
  }
}

const REC = { id: "abc-1", receivedAt: "2026-09-20T10:00:00.000Z", message: "Filter kaputt" };
const NOW = "2026-09-23T08:30:00.000Z";

describe("setHandledInFile", () => {
  it("markiert ein offenes Feedback als behandelt und lässt den Rest stehen", async () => {
    const file = new FakeFile(REC);
    const out = await setHandledInFile(file, true, NOW);
    expect(file.record()).toEqual({ ...REC, handledAt: NOW });
    expect(out).toEqual({ ...REC, handledAt: NOW });
  });

  it("nimmt die Markierung wieder zurück", async () => {
    const file = new FakeFile({ ...REC, handledAt: "2026-09-21T09:00:00.000Z" });
    const out = await setHandledInFile(file, false, NOW);
    expect(file.record()).toEqual(REC);
    expect(out).toEqual(REC);
  });

  it("behält den ersten Zeitpunkt, wenn schon behandelt (kein Schreiben)", async () => {
    const first = "2026-09-21T09:00:00.000Z";
    const file = new FakeFile({ ...REC, handledAt: first });
    const out = await setHandledInFile(file, true, NOW);
    expect(out?.handledAt).toBe(first);
    expect(file.saves).toBe(0);
  });

  it("liefert null für ein nicht (mehr) vorhandenes Feedback und legt nichts an", async () => {
    const file = new FakeFile(null);
    expect(await setHandledInFile(file, true, NOW)).toBeNull();
    expect(file.data).toBeNull();
  });

  it("legt ein zwischen Lesen und Schreiben gelöschtes Feedback nicht wieder an", async () => {
    const file = new FakeFile(REC);
    file.parallelWriter = () => {
      file.data = null;
    };
    expect(await setHandledInFile(file, true, NOW)).toBeNull();
    expect(file.data).toBeNull();
  });

  it("liest bei parallelem Schreiber neu und verliert dessen Änderung nicht", async () => {
    const file = new FakeFile(REC);
    file.parallelWriter = () => {
      file.data = JSON.stringify({ ...REC, message: "Filter kaputt (ergänzt)" });
      file.generation += 1;
    };
    await setHandledInFile(file, true, NOW);
    expect(file.record()).toEqual({ ...REC, message: "Filter kaputt (ergänzt)", handledAt: NOW });
  });
});
