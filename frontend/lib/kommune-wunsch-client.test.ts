import { describe, expect, it } from "vitest";
import { deuteWunschAntwort, vorschlagText } from "./kommune-wunsch-client";

describe("vorschlagText", () => {
  it("nennt die angeklickte Kommune samt Kreis, die Nachricht darunter", () => {
    expect(vorschlagText({ name: "Damme", unter: "Landkreis Vechta" }, "Gewerbepark")).toBe(
      "Damme (Landkreis Vechta)\n\nGewerbepark"
    );
  });

  it("ohne Nachricht nur die Kommune, ohne Ziel nur der Text", () => {
    expect(vorschlagText({ name: "Damme", unter: "Landkreis Vechta" }, "  ")).toBe("Damme (Landkreis Vechta)");
    expect(vorschlagText(null, " Haselünne ")).toBe("Haselünne");
  });
});

describe("deuteWunschAntwort", () => {
  it("2xx ist angekommen", () => {
    expect(deuteWunschAntwort(200)).toEqual({ ok: true });
  });

  it("Bremse und Doppelklick bekommen je einen eigenen Satz, alles andere den allgemeinen", () => {
    expect(deuteWunschAntwort(429)).toEqual({
      ok: false,
      fehler: "Du hast gerade schon mehrere Vorschläge geschickt. Versuch es in einer Stunde noch einmal.",
      melden: false,
    });
    expect(deuteWunschAntwort(409)).toMatchObject({ ok: false, melden: false });
    expect(deuteWunschAntwort(500)).toEqual({
      ok: false,
      fehler: "Das hat nicht geklappt. Bitte versuch es gleich noch einmal.",
      melden: true,
    });
  });
});
