import { describe, it, expect } from "vitest";
import {
  parseSitzungsPromptArtifact,
  promptFuerSitzung,
} from "./sitzungs-prompt-artifact";

const ROH = {
  prompt_version: "einladung-v1-2026-09-16",
  prompt: "Du bist ein erfahrener Lokaljournalist in Landkreis Osnabrück.",
  prompt_template: "Du bist ein erfahrener Lokaljournalist in {GEBIET}.",
  gebiete: { beispielweide: "Nordfriesland", melle: "Landkreis Osnabrück" },
  gebiet_unbekannt: "deiner Region",
  gebiet_platzhalter: "{GEBIET}",
  input_prefix: "\n\n=== EINLADUNGEN START ===\n",
  input_suffix: "\n=== EINLADUNGEN ENDE ===",
  max_einladungen: 3,
  model: "gpt-5.4-mini",
  reasoning_effort: "low",
  max_completion_tokens: 16000,
};

describe("parseSitzungsPromptArtifact", () => {
  it("liest Prompt, Rahmen und Modell-Konfig", () => {
    const a = parseSitzungsPromptArtifact(ROH)!;
    expect(a.promptVersion).toBe("einladung-v1-2026-09-16");
    expect(a.model).toBe("gpt-5.4-mini");
    expect(a.maxEinladungen).toBe(3);
    expect(a.inputSuffix).toBe("\n=== EINLADUNGEN ENDE ===");
  });

  it("gibt ohne Prompt null zurück", () => {
    // Lieber gar kein Knopf als einer, der am Server in einen 400er läuft.
    expect(parseSitzungsPromptArtifact({ ...ROH, prompt: "", prompt_template: "" })).toBeNull();
    expect(parseSitzungsPromptArtifact(null)).toBeNull();
    expect(parseSitzungsPromptArtifact("kaputt")).toBeNull();
  });

  it("fällt bei fehlenden Rahmen auf die Python-Konstanten zurück", () => {
    const a = parseSitzungsPromptArtifact({ prompt: "P" })!;
    expect(a.maxEinladungen).toBe(3);
    expect(a.model).toBe("gpt-6-luna");
    expect(a.reasoningEffort).toBe("medium");
    expect(a.gebietPlatzhalter).toBe("{GEBIET}");
  });
});

describe("promptFuerSitzung", () => {
  it("setzt das Gebiet der Kommune in die Vorlage ein", () => {
    const a = parseSitzungsPromptArtifact(ROH)!;
    expect(promptFuerSitzung(a, "beispielweide")).toContain("in Nordfriesland.");
  });

  it("nimmt bei unbekanntem Slug den neutralen Text, nicht den Platzhalter", () => {
    const a = parseSitzungsPromptArtifact(ROH)!;
    const p = promptFuerSitzung(a, "gibtsnicht");
    expect(p).toContain("in deiner Region.");
    expect(p).not.toContain("{GEBIET}");
  });

  it("nimmt den fertig gefüllten Prompt, wenn das Artefakt keine Vorlage trägt", () => {
    // Alt-Artefakt: `prompt` ist bereits mit dem Default gefüllt.
    const a = parseSitzungsPromptArtifact({ ...ROH, prompt_template: "" })!;
    expect(promptFuerSitzung(a, "beispielweide")).toBe(ROH.prompt);
  });
});
