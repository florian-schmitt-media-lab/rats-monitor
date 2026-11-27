import { describe, it, expect } from "vitest";
import { personKey } from "./person-match";

describe("personKey", () => {
  it("dreht die Komma-Form (Nachname, Vorname)", () => {
    expect(personKey("Weber, Anna")).toBe(personKey("Anna Weber"));
  });

  it("strippt Titel/Anreden (dr, prof, herr, frau, herrn)", () => {
    const base = personKey("Anna Weber");
    expect(personKey("Dr. Anna Weber")).toBe(base);
    expect(personKey("Prof. Dr. Anna Weber")).toBe(base);
    expect(personKey("Frau Anna Weber")).toBe(base);
    expect(personKey("Herr Jens Klar")).toBe(personKey("Jens Klar"));
  });

  it("normalisiert Satzzeichen zu Space + kollabiert Whitespace", () => {
    expect(personKey("Müller-Lüdenscheidt")).toBe(personKey("Müller Lüdenscheidt"));
    expect(personKey("  Anna   Weber  ")).toBe(personKey("Anna Weber"));
  });

  it("ist stabil ueber NFKD (gleiche Schreibweise -> gleicher Key)", () => {
    expect(personKey("Jörg Müller, ")).toBe(personKey("Jörg Müller"));
    expect(personKey("Müller, Jörg")).toBe(personKey("Jörg Müller"));
  });

  it("leerer/leerer-nach-Strip Name -> leerer Key", () => {
    expect(personKey("")).toBe("");
    expect(personKey("Dr.")).toBe("");
  });
});
