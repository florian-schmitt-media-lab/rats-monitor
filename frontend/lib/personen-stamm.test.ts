import { describe, expect, it } from "vitest";
import type { PersonIndexEntry } from "./personen";
import { idsAusQuery, stammAusIndex } from "./personen-stamm";

function eintrag(over: Partial<PersonIndexEntry> = {}): PersonIndexEntry {
  return {
    canonical_id: "p-d9978f991db6",
    name: "Monika Abendroth",
    fraktionen: ["SPD-Fraktion"],
    kommunen: ["Landkreis Osnabrück"],
    hat_foto: true,
    foto: "https://example.test/foto/lkos__31.jpg",
    ...over,
  } as PersonIndexEntry;
}

describe("stammAusIndex", () => {
  it("liefert Foto, Fraktion und Kommune der gefragten Person", () => {
    const stamm = stammAusIndex([eintrag()], ["p-d9978f991db6"]);

    expect(stamm["p-d9978f991db6"]).toEqual({
      foto: "https://example.test/foto/lkos__31.jpg",
      fraktion: "SPD-Fraktion",
      kommune: "Landkreis Osnabrück",
    });
  });
});

describe("stammAusIndex, Fraktion je Kommune", () => {
  it("nimmt die Fraktion der angezeigten Kommune, nicht die erstbeste", () => {
    // Wer in zwei Kommunen sitzt, hat dort verschiedene Fraktionen. Angezeigt
    // wird die Kommune aus `kommunen[0]` — dann muss auch die Fraktion von
    // dort stammen, sonst steht „CDU · Melle" an einer SPD-Meller Person.
    const stamm = stammAusIndex(
      [
        eintrag({
          kommunen: ["Melle", "Beispielfelde"],
          fraktionen: ["CDU"],
          fraktion_je_kommune: { Melle: "SPD", Beispielfelde: "CDU" },
        }),
      ],
      ["p-d9978f991db6"],
    );

    expect(stamm["p-d9978f991db6"].fraktion).toBe("SPD");
    expect(stamm["p-d9978f991db6"].kommune).toBe("Melle");
  });
});

describe("idsAusQuery", () => {
  it("nimmt nur gültige Personen-Ids, ohne Dubletten", () => {
    // Der Parameter kommt aus dem Browser. Alles, was keine canonical_id ist,
    // fliegt raus — nicht wegen der Suche (die läuft über ein Set), sondern
    // damit die Route keine geratenen Zeichenketten in ihre Antwort spiegelt.
    expect(
      idsAusQuery("p-d9978f991db6,../etc/passwd,p-d9978f991db6,,p-251e4f5bd2c0"),
    ).toEqual(["p-d9978f991db6", "p-251e4f5bd2c0"]);
  });
});
