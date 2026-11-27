import { describe, it, expect } from "vitest";
import { buildEinladungInput } from "./sitzungs-summary-input";

const RAHMEN = {
  prompt: "ROLLE",
  inputPrefix: "\n\n=== P ===\n",
  inputSuffix: "\n=== S ===",
  maxEinladungen: 3,
};

describe("buildEinladungInput", () => {
  it("setzt Kopf, Rahmen und einen benannten Block je Einladung", () => {
    const input = buildEinladungInput({
      ...RAHMEN,
      kommune: "Musterstadt",
      gremium: "Ausschuss für Stadtentwicklung und Umwelt",
      sitzungsdatum: "2026-09-24",
      texte: [{ label: "Bekanntmachung", text: "TOP 1 …" }],
    });
    expect(input.startsWith("ROLLE")).toBe(true);
    expect(input).toContain("Gremium: Ausschuss für Stadtentwicklung und Umwelt");
    expect(input).toContain("Kommune: Musterstadt");
    // Ausgeschrieben, weil der Prompt numerische Datumsangaben verbietet.
    expect(input).toContain("Sitzungstermin: 24. September 2026");
    expect(input).toContain("=== EINLADUNG (Bekanntmachung) START ===");
    expect(input.endsWith("\n=== S ===")).toBe(true);
  });

  it("gibt jedem Dokument einen eigenen Block", () => {
    // Sonst liest das Modell einen Nachtrag als Fortsetzung der ersten
    // Tagesordnung.
    const input = buildEinladungInput({
      ...RAHMEN,
      texte: [{ label: "Einladung", text: "A" }, { label: "Nachtrag", text: "B" }],
    });
    expect(input.match(/=== EINLADUNG/g)?.length).toBe(2);
  });

  it("kappt bei der Obergrenze aus dem Artefakt", () => {
    const input = buildEinladungInput({
      ...RAHMEN,
      maxEinladungen: 2,
      texte: [
        { label: "1", text: "A" },
        { label: "2", text: "B" },
        { label: "3", text: "C" },
      ],
    });
    expect(input).not.toContain("=== EINLADUNG (3) START ===");
  });

  it("lässt fehlende Kopf-Angaben weg, statt sie zu raten", () => {
    const input = buildEinladungInput({ ...RAHMEN, texte: [{ label: "", text: "A" }] });
    expect(input).not.toContain("Gremium:");
    expect(input).not.toContain("Kommune:");
    expect(input).not.toContain("Sitzungstermin:");
    // Ohne Label auch kein leeres Klammerpaar.
    expect(input).toContain("=== EINLADUNG START ===");
  });

  it("lässt ein unbrauchbares Datum stehen, statt es zu erfinden", () => {
    const input = buildEinladungInput({
      ...RAHMEN,
      sitzungsdatum: "unklar",
      texte: [{ label: "", text: "A" }],
    });
    expect(input).toContain("Sitzungstermin: unklar");
  });
});
