import { describe, expect, it } from "vitest";
import { schreibReihe } from "./schreib-reihe";

describe("schreibReihe", () => {
  it("startet den zweiten Schreibvorgang desselben Abos erst nach dem ersten", async () => {
    const reihe = schreibReihe();
    const log: string[] = [];
    let loese!: () => void;
    const erster = reihe("abo1", () => {
      log.push("start 1");
      return new Promise<string>((r) => (loese = () => { log.push("ende 1"); r("eins"); }));
    });
    const zweiter = reihe("abo1", async () => {
      log.push("start 2");
      return "zwei";
    });
    await new Promise((r) => setTimeout(r, 0));
    expect(log).toEqual(["start 1"]);
    loese();
    expect(await erster).toBe("eins");
    expect(await zweiter).toBe("zwei");
    expect(log).toEqual(["start 1", "ende 1", "start 2"]);
  });

  it("lässt verschiedene Abos parallel laufen und einen Fehler die Reihe nicht blockieren", async () => {
    const reihe = schreibReihe();
    const log: string[] = [];
    const a = reihe("a", () => new Promise<never>((_, nein) => setTimeout(() => nein(new Error("weg")), 5)));
    const b = reihe("b", async () => { log.push("b"); return 1; });
    const a2 = reihe("a", async () => { log.push("a2"); return 2; });
    expect(await b).toBe(1);
    expect(log).toEqual(["b"]);
    await expect(a).rejects.toThrow("weg");
    expect(await a2).toBe(2);
  });
});
