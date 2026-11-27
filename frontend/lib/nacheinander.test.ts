import { describe, expect, it } from "vitest";
import { nacheinander, sammelnderVersand } from "./nacheinander";

/** Ein Auftrag, der erst endet, wenn der Test ihn freigibt. */
function auftrag(name: string, log: string[]) {
  let fertig!: () => void;
  const lauf = () => {
    log.push(`start ${name}`);
    return new Promise<void>((r) => (fertig = () => (log.push(`ende ${name}`), r())));
  };
  return { lauf, fertig: () => fertig() };
}

describe("nacheinander: ein späterer Auftrag startet erst nach dem früheren", () => {
  it("ein schneller zweiter Auftrag überholt den langsamen ersten nicht", async () => {
    // Ausblenden, dann Rückgängig: der zweite Speichervorgang darf nicht vor
    // dem ersten ankommen, sonst gewänne der ältere Stand.
    const log: string[] = [];
    const reihe = nacheinander();
    const a = auftrag("A", log);
    const b = auftrag("B", log);
    reihe(a.lauf);
    const zweiter = reihe(b.lauf);
    await Promise.resolve();
    expect(log).toEqual(["start A"]);
    a.fertig();
    await new Promise((r) => setTimeout(r, 0));
    expect(log).toEqual(["start A", "ende A", "start B"]);
    b.fertig();
    await zweiter;
    expect(log).toEqual(["start A", "ende A", "start B", "ende B"]);
  });

  it("ein gescheiterter Auftrag hält die Reihe nicht an", async () => {
    const reihe = nacheinander();
    const erster = reihe(() => Promise.reject(new Error("503")));
    await expect(erster).rejects.toThrow("503");
    await expect(reihe(() => Promise.resolve("ok"))).resolves.toBe("ok");
  });
});

const tick = () => new Promise((r) => setTimeout(r, 0));

describe("sammelnderVersand: der Reihe nach, aber nichts geht beim Verlassen verloren", () => {
  function aufbau() {
    const gesendet: { body: Record<string, unknown>; sofort: boolean }[] = [];
    let fertig: (() => void)[] = [];
    const versand = sammelnderVersand((body: Record<string, unknown>, sofort: boolean) => {
      gesendet.push({ body, sofort });
      return new Promise<string>((r) => fertig.push(() => r("ok")));
    });
    const gibFrei = async () => {
      const f = fertig;
      fertig = [];
      f.forEach((x) => x());
      await new Promise((r) => setTimeout(r, 0));
    };
    return { versand, gesendet, gibFrei };
  }

  it("ein wartender Stand geht beim Verlassen sofort mit", async () => {
    // Ausblenden ist unterwegs, Rückgängig wartet dahinter, dann lädt jemand
    // neu: der wartende Stand darf nicht mit der Seite verschwinden.
    const { versand, gesendet, gibFrei } = aufbau();
    versand.spaeter({ heuteSpalte: "aus" });
    await tick();
    versand.spaeter({ heuteSpalte: "zurueck" });
    await tick();
    versand.jetzt({});
    expect(gesendet).toEqual([
      { body: { heuteSpalte: "aus" }, sofort: false },
      { body: { heuteSpalte: "zurueck" }, sofort: true },
    ]);
    await gibFrei();
    await gibFrei();
    // Der wartende Auftrag schickt danach nichts mehr hinterher.
    expect(gesendet).toHaveLength(2);
  });

  it("mehrere wartende Stände gehen zusammen, der neueste Wert je Feld gewinnt", async () => {
    const { versand, gesendet, gibFrei } = aufbau();
    versand.spaeter({ theme: "dark" });
    await tick();
    versand.spaeter({ heuteSpalte: "a" });
    versand.spaeter({ heuteSpalte: "b", textgroesse: "gross" });
    await gibFrei();
    await gibFrei();
    expect(gesendet.map((g) => g.body)).toEqual([
      { theme: "dark" },
      { heuteSpalte: "b", textgroesse: "gross" },
    ]);
  });

  it("ohne Wartendes und ohne Neues schickt das Verlassen nichts", () => {
    const { versand, gesendet } = aufbau();
    expect(versand.jetzt({})).toBeNull();
    expect(gesendet).toEqual([]);
  });
});
