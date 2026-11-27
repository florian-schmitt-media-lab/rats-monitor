import { describe, expect, it } from "vitest";
import { startAnsicht } from "./gebiet-ansicht";

describe("Ansicht im Fenster „Mein Gebiet“", () => {
  it("startet ohne gespeicherte Wahl mit der Liste", () => {
    expect(startAnsicht(null)).toBe("liste");
  });

  it("übernimmt die im Konto gespeicherte Wahl", () => {
    expect(startAnsicht("karte")).toBe("karte");
    expect(startAnsicht("beides")).toBe("beides");
    expect(startAnsicht("liste")).toBe("liste");
  });

  it("fällt bei unbekanntem Wert auf die Liste zurück", () => {
    expect(startAnsicht("tabelle")).toBe("liste");
    expect(startAnsicht(3)).toBe("liste");
  });
});
