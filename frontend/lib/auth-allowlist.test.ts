import { describe, it, expect } from "vitest";
import { isAllowedIdentity, splitList, type AllowRules } from "./auth-allowlist";

const RULES: AllowRules = {
  domains: ["redaktion.example", "digital.example"],
  emails: ["admin@example.org"],
};

describe("isAllowedIdentity", () => {
  it("lässt eine Adresse auf einer erlaubten Workspace-Domain rein", () => {
    expect(isAllowedIdentity("redakteur@redaktion.example", RULES)).toBe(true);
  });

  it("lässt auch die zweite erlaubte Domain rein", () => {
    expect(isAllowedIdentity("someone@digital.example", RULES)).toBe(true);
  });

  it("lässt eine explizit erlaubte Einzel-Adresse rein (Entwickler-Gmail)", () => {
    expect(isAllowedIdentity("admin@example.org", RULES)).toBe(true);
  });

  it("sperrt eine beliebige fremde Gmail-Adresse aus", () => {
    expect(isAllowedIdentity("fremder@gmail.com", RULES)).toBe(false);
  });

  it("ist case- und whitespace-tolerant", () => {
    expect(isAllowedIdentity("  Redakteur@redaktion.example \n", RULES)).toBe(true);
    expect(isAllowedIdentity("Admin@Example.org", RULES)).toBe(true);
  });

  it("lässt sich NICHT durch eine untergeschobene Domain austricksen", () => {
    // Suffix-Angriff: endet zwar auf 'redaktion.example', ist aber eine andere Domain.
    expect(isAllowedIdentity("evil@redaktion.example.angreifer.com", RULES)).toBe(false);
    expect(isAllowedIdentity("evil@xredaktion.example", RULES)).toBe(false);
  });

  it("weist leere oder unvollständige Adressen ab", () => {
    expect(isAllowedIdentity("", RULES)).toBe(false);
    expect(isAllowedIdentity("keinatzeichen", RULES)).toBe(false);
    expect(isAllowedIdentity("@redaktion.example", RULES)).toBe(true); // Domain zählt (Local-Part egal)
    expect(isAllowedIdentity("user@", RULES)).toBe(false);
  });
});

describe("splitList", () => {
  it("zerlegt eine komma-separierte Liste, trimmt und lowercased", () => {
    expect(splitList("redaktion.example, Digital.Example ")).toEqual(["redaktion.example", "digital.example"]);
  });

  it("liefert für leer/undefined eine leere Liste", () => {
    expect(splitList(undefined)).toEqual([]);
    expect(splitList("")).toEqual([]);
    expect(splitList(" , ,")).toEqual([]);
  });
});
