import { describe, expect, it } from "vitest";
import { LEER, freigabeFuer, fuegeHinzu, parseFreigaben } from "./zugang-freigaben";

const jetzt = new Date().toISOString();
const durch = "admin@example.org";

describe("Freigaben aus der Mail", () => {
  it("schaltet eine Domain frei, und jede Adresse darauf kommt herein", () => {
    const { freigaben, neu } = fuegeHinzu(LEER, { art: "domain", wert: "kreisblatt.example", durch, jetzt });
    expect(neu).toBe(true);
    expect(freigabeFuer(freigaben, " Wer@Kreisblatt.example ")).toBe("domain");
    expect(freigabeFuer(freigaben, "wer@kreisblatt.example.angreifer.com")).toBeNull();
  });

  it("schaltet eine einzelne Adresse frei", () => {
    const { freigaben } = fuegeHinzu(LEER, { art: "adresse", wert: "Max@gmail.com", durch, jetzt });
    expect(freigabeFuer(freigaben, "max@gmail.com")).toBe("adresse");
    expect(freigabeFuer(freigaben, "moritz@gmail.com")).toBeNull();
  });

  it("ist idempotent: eine zweite Freischaltung ändert nichts", () => {
    const erst = fuegeHinzu(LEER, { art: "domain", wert: "kreisblatt.example", durch, jetzt }).freigaben;
    const zweit = fuegeHinzu(erst, { art: "domain", wert: "kreisblatt.example", durch: "x@y.de", jetzt: "später" });
    expect(zweit.neu).toBe(false);
    expect(zweit.freigaben).toEqual(erst);
  });

  it("schaltet nie eine Freemail-Domain oder Unform frei", () => {
    expect(() => fuegeHinzu(LEER, { art: "domain", wert: "gmail.com", durch, jetzt })).toThrow();
    expect(() => fuegeHinzu(LEER, { art: "domain", wert: "<x>.de", durch, jetzt })).toThrow();
    expect(() => fuegeHinzu(LEER, { art: "adresse", wert: "ohne-at", durch, jetzt })).toThrow();
  });

  it("liest einen fehlenden Stand als leer und wirft bei fremder Form", () => {
    expect(parseFreigaben(undefined)).toEqual(LEER);
    expect(() => parseFreigaben({ v: 1, domains: [] })).toThrow();
  });
});
