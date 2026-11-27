import { describe, expect, it } from "vitest";
import { initialen } from "./initialen";

describe("initialen", () => {
  it("nimmt Anfangsbuchstaben von Vor- und Nachname", () => {
    expect(initialen("Alex Muster")).toBe("AM");
  });

  it("nimmt bei mehreren Vornamen den ersten und den letzten Namen", () => {
    expect(initialen("Anna Maria van Dijk")).toBe("AD");
  });

  it("kommt mit einem einzelnen Namen aus", () => {
    expect(initialen("Cher")).toBe("C");
  });

  it("liefert ein Fragezeichen statt zu werfen, wenn nichts da ist", () => {
    expect(initialen("")).toBe("?");
    expect(initialen("   ")).toBe("?");
  });
});
