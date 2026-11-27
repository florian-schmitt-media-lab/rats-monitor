import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { stationsErgebnis, LABEL_ZU_ERGEBNIS } from "./beratungsergebnis";

// Gemeldet aus der Redaktion: die Beratungsfolge einer Vorlage zeigte zweimal
// „Entscheidung", das RIS „vertagt" und „ungeändert beschlossen". Das Ergebnis
// einer Station bekommt deshalb eine eigene Pille, eingefärbt wie das
// Status-Etikett im Kartenkopf.
describe("stationsErgebnis", () => {
  it("ordnet den Ergebnis-Vermerk des RIS einem Ergebnis zu", () => {
    expect(stationsErgebnis("ungeändert beschlossen")).toBe("angenommen");
    expect(stationsErgebnis("vertagt")).toBe("vertagt");
    expect(stationsErgebnis("ungeänderte Empfehlung")).toBe("empfohlen");
  });

  it("vergleicht wie die Pipeline: Leerraum und Groß-/Kleinschreibung zählen nicht", () => {
    expect(stationsErgebnis("  Ungeändert   beschlossen ")).toBe("angenommen");
  });

  it("kennt keinen Wert außerhalb der Allowlist — dort steht z. B. der Link-Text eines Dokuments", () => {
    expect(stationsErgebnis("Vorlage DS/2026/412 (PDF, öffentlich)")).toBeNull();
    expect(stationsErgebnis("Abstimmung: 9 dafür, 2 dagegen")).toBeNull();
    expect(stationsErgebnis(null)).toBeNull();
  });
});

describe("Kopplung an beschluss_prompt.LABEL_ZU_ERGEBNIS", () => {
  it("führt genau die Zuordnung der Pipeline", () => {
    // Die Fachlogik liegt in Python; das hier ist nur ihr Spiegel für die
    // Anzeige (kein Byte im Explorer-Payload). Driftet einer, bricht dieser Test.
    const py = readFileSync(new URL("../../pipeline/beschluss_prompt.py", import.meta.url), "utf8");
    const block = py.split("LABEL_ZU_ERGEBNIS = {")[1].split("}")[0];
    const paare = Object.fromEntries(
      [...block.matchAll(/"([^"]+)":\s*"([^"]+)"/g)].map((m) => [m[1], m[2]])
    );
    expect(Object.keys(paare).length).toBeGreaterThan(5);
    expect(LABEL_ZU_ERGEBNIS).toEqual(paare);
  });
});
