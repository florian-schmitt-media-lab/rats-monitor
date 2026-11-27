import { describe, expect, it } from "vitest";
import { parseRecipients } from "./mail-recipients";

describe("parseRecipients", () => {
  it("liefert eine einzelne Adresse als Ein-Element-Array", () => {
    expect(parseRecipients("admin@example.org")).toEqual([
      "admin@example.org",
    ]);
  });

  it("splittet komma-separierte Adressen", () => {
    expect(parseRecipients("admin@example.org,a.muster@redaktion.example")).toEqual([
      "admin@example.org",
      "a.muster@redaktion.example",
    ]);
  });

  it("trimmt Whitespace um die Adressen", () => {
    expect(parseRecipients(" a@example.com , b@example.com ")).toEqual([
      "a@example.com",
      "b@example.com",
    ]);
  });

  it("ignoriert leere Segmente (Doppel-Komma, trailing Komma)", () => {
    expect(parseRecipients("a@example.com,,b@example.com,")).toEqual([
      "a@example.com",
      "b@example.com",
    ]);
  });

  it("liefert bei leerem/whitespace-only Input ein leeres Array", () => {
    expect(parseRecipients("")).toEqual([]);
    expect(parseRecipients("  ,  ")).toEqual([]);
  });
});
