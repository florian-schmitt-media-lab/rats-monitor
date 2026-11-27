// Der Schreibpfad der Regenerierung auf data/summaries.json: Read-Merge-Write
// MIT GCS-Generation-Precondition (Gegenstück zu build_summaries._write_entry
// auf der Python-Seite) — ein paralleler Pipeline-Write darf nie verloren
// gehen, unser Eintrag auch nicht. Getestet gegen ein Fake-File-Doppel.
import { describe, expect, it } from "vitest";
import { saveSummaryToFile, type SummariesFileLike } from "./summaries-store";

class Fake412 extends Error {
  code = 412;
}

class Fake404 extends Error {
  code = 404;
}

// Fake-GCS-File mit Generationen + ifGenerationMatch-Precondition (Verhalten
// wie test_build_summaries._FakeS3 auf der Python-Seite).
class FakeFile implements SummariesFileLike {
  data: string | null;
  generation = 1;
  saved: { data: string; options: Record<string, unknown> }[] = [];
  // Hook: fremder Schreiber zwischen GET und PUT (einmalig).
  parallelWriter: (() => void) | null = null;

  constructor(initial: Record<string, unknown> | null = {}) {
    this.data = initial === null ? null : JSON.stringify(initial);
    if (initial === null) this.generation = 0;
  }

  async getMetadata(): Promise<[{ generation?: number }]> {
    if (this.data === null) throw new Fake404("no such object");
    return [{ generation: this.generation }];
  }

  async download(): Promise<[Buffer]> {
    return [Buffer.from(this.data ?? "", "utf8")];
  }

  async save(data: string, options: { preconditionOpts?: { ifGenerationMatch?: number } }) {
    if (this.parallelWriter) {
      const w = this.parallelWriter;
      this.parallelWriter = null;
      w();
    }
    const expected = options.preconditionOpts?.ifGenerationMatch;
    if (expected !== undefined && expected !== this.generation) {
      throw new Fake412(`generation mismatch: erwartet ${expected}, ist ${this.generation}`);
    }
    this.data = data;
    this.generation += 1;
    this.saved.push({ data, options: options as Record<string, unknown> });
  }

  store(): Record<string, unknown> {
    return JSON.parse(this.data ?? "{}");
  }

  // Simuliert einen fremden Schreiber (Pipeline): merged dessen Eintrag rein.
  foreignWrite(id: string, entry: unknown) {
    const cur = this.store();
    cur[id] = entry;
    this.data = JSON.stringify(cur);
    this.generation += 1;
  }
}

const ENTRY = {
  text: "Neue Zusammenfassung.",
  model: "gpt-5.4-mini",
  generated_at: "2026-07-10T12:00:00+00:00",
  prompt_version: "v3",
};

describe("saveSummaryToFile", () => {
  it("merged den Eintrag in den bestehenden Store, ohne andere zu verlieren", async () => {
    const file = new FakeFile({ "melle:1": { text: "alt" } });
    await saveSummaryToFile(file, "lkos:9", ENTRY);
    expect(file.store()).toEqual({ "melle:1": { text: "alt" }, "lkos:9": ENTRY });
  });

  it("schreibt mit der gelesenen Generation als Precondition + Pipeline-Headern", async () => {
    const file = new FakeFile({});
    await saveSummaryToFile(file, "lkos:9", ENTRY);
    const opts = file.saved[0].options as {
      preconditionOpts?: { ifGenerationMatch?: number };
      contentType?: string;
      metadata?: { cacheControl?: string };
    };
    expect(opts.preconditionOpts?.ifGenerationMatch).toBe(1);
    expect(opts.contentType).toBe("application/json; charset=utf-8");
    expect(opts.metadata?.cacheControl).toBe("public, max-age=300");
  });

  it("liest bei 412 (paralleler Schreiber) erneut und merged BEIDE Einträge", async () => {
    const file = new FakeFile({});
    file.parallelWriter = () => file.foreignWrite("fremd:1", { text: "fremd" });
    await saveSummaryToFile(file, "lkos:9", ENTRY);
    expect(file.store()["fremd:1"]).toEqual({ text: "fremd" });
    expect(file.store()["lkos:9"]).toEqual(ENTRY);
  });

  it("gibt nach zu vielen Konflikten auf (wirft, statt endlos zu schleifen)", async () => {
    const file = new FakeFile({});
    file.save = async () => {
      // Jeder Versuch kollidiert.
      throw new Fake412("immer Konflikt");
    };
    await expect(saveSummaryToFile(file, "lkos:9", ENTRY)).rejects.toThrow(/Konflikt/);
  });

  it("legt die Datei an, wenn sie noch nicht existiert (404 -> Precondition 0)", async () => {
    const file = new FakeFile(null);
    await saveSummaryToFile(file, "lkos:9", ENTRY);
    expect(file.store()).toEqual({ "lkos:9": ENTRY });
    const opts = file.saved[0].options as { preconditionOpts?: { ifGenerationMatch?: number } };
    expect(opts.preconditionOpts?.ifGenerationMatch).toBe(0);
  });
});
