// Der Parser des publizierten Prompt-Artefakts (data/summary-prompt.json,
// geschrieben von build_summaries.py). Muss defekte/fremde Inhalte sauber
// ablehnen (null) und fehlende Modell-Felder auf die Pipeline-Defaults setzen.
import { describe, expect, it } from "vitest";
import {
  parseSummaryPromptArtifact,
  promptFuerVorlage,
  zusammenfassbareArten,
} from "./summary-prompt-artifact";

const VALID = {
  prompt_version: "v3-active-lead-2026-07-08",
  prompts: { Antrag: "ROLLE: …" },
  input_prefix: "\n\n---\n<RAHMEN>\n",
  input_suffix: "\n<ENDE>",
  model: "gpt-5.4-mini",
  reasoning_effort: "low",
  max_completion_tokens: 16000,
};

describe("parseSummaryPromptArtifact", () => {
  it("liest ein gültiges Artefakt vollständig ein", () => {
    const a = parseSummaryPromptArtifact(VALID);
    expect(a).not.toBeNull();
    expect(a?.promptVersion).toBe("v3-active-lead-2026-07-08");
    expect(a?.prompts.Antrag).toBe("ROLLE: …");
    expect(a?.inputPrefix).toBe("\n\n---\n<RAHMEN>\n");
    expect(a?.inputSuffix).toBe("\n<ENDE>");
    expect(a?.model).toBe("gpt-5.4-mini");
    expect(a?.reasoningEffort).toBe("low");
    expect(a?.maxCompletionTokens).toBe(16000);
  });

  it("lehnt Nicht-Objekte und Artefakte ohne brauchbare prompts ab", () => {
    expect(parseSummaryPromptArtifact(null)).toBeNull();
    expect(parseSummaryPromptArtifact("kaputt")).toBeNull();
    expect(parseSummaryPromptArtifact({})).toBeNull();
    expect(parseSummaryPromptArtifact({ prompts: {} })).toBeNull();
    expect(parseSummaryPromptArtifact({ prompts: { Antrag: 42 } })).toBeNull();
  });

  it("fällt bei fehlenden Feldern auf die Pipeline-Defaults zurück", () => {
    const a = parseSummaryPromptArtifact({ prompts: { Antrag: "P" } });
    expect(a?.model).toBe("gpt-6-luna");
    expect(a?.reasoningEffort).toBe("medium");
    expect(a?.maxCompletionTokens).toBe(16000);
    expect(a?.promptVersion).toBe("");
    // Der Default-Rahmen muss der Python-Verbindungstext sein (Fallback für
    // ein Artefakt von vor der input_prefix/suffix-Erweiterung).
    expect(a?.inputPrefix).toContain("Hier der vollstaendige Volltext GENAU EINER Ratsvorlage");
    expect(a?.inputPrefix.endsWith("=== VOLLTEXT START ===\n")).toBe(true);
    expect(a?.inputSuffix).toBe("\n=== VOLLTEXT ENDE ===");
  });

  it("ignoriert Nicht-String-Einträge in prompts, behält gültige", () => {
    const a = parseSummaryPromptArtifact({
      prompts: { Antrag: "P", Kaputt: 1 },
    });
    expect(a?.prompts).toEqual({ Antrag: "P" });
  });
});

describe("Protokoll-Prompts (Vorlage mit protokolliertem Ergebnis)", () => {
  it("liest prompts_protokoll als zweite Registry", () => {
    const a = parseSummaryPromptArtifact({
      prompts: { Beschlussvorlage: "ROLLE-BV" },
      prompts_protokoll: { Beschlussvorlage: "ROLLE-BV-PROTOKOLL" },
    })!;
    expect(a.promptsProtokoll.Beschlussvorlage).toBe("ROLLE-BV-PROTOKOLL");
  });

  it("faellt bei einem Alt-Artefakt ohne das Feld auf leer zurueck", () => {
    const a = parseSummaryPromptArtifact({ prompts: { Antrag: "P" } })!;
    expect(a.promptsProtokoll).toEqual({});
  });
});

describe("zusammenfassbareArten", () => {
  it("liefert die Vorlagenarten mit registriertem Prompt, sortiert", () => {
    const a = parseSummaryPromptArtifact({
      prompts: { Beschlussvorlage: "P1", Antrag: "P2", Änderungsantrag: "P3" },
    });
    expect(zusammenfassbareArten(a)).toEqual([
      "Antrag",
      "Beschlussvorlage",
      "Änderungsantrag",
    ]);
  });

  // Spiegel von summary_prompt.prompt_for: das greift auf PROMPTS zu, NICHT auf
  // PROMPTS_PROTOKOLL. Eine Art, die nur dort steht, kann die Pipeline nicht
  // erstmals zusammenfassen — der Button dürfte also nie erscheinen.
  it("zählt eine Art nicht mit, die nur in prompts_protokoll steht", () => {
    const a = parseSummaryPromptArtifact({
      prompts: { Antrag: "P" },
      prompts_protokoll: { Beschlussvorlage: "PP" },
    });
    expect(zusammenfassbareArten(a)).toEqual(["Antrag"]);
  });

  // Faellt das Artefakt aus, liefert der Loader null. Dann lieber gar keinen
  // Knopf als einen, der beim Klick am Server scheitert.
  it("liefert ohne Artefakt eine leere Liste", () => {
    expect(zusammenfassbareArten(null)).toEqual([]);
  });
});

// --- Regionalisierung: {GEBIET} ------------------------------------------
// Seit v8 publiziert die Pipeline die Prompt-VORLAGEN mit Platzhalter plus die
// Gebietskarte. Ohne sie liefe die Frontend-Regenerierung für die 11
// Nordfriesland-Kommunen unter einer Osnabrücker Rolle — genau der Defekt, den
// die Pipeline gerade behoben hat.
const V8 = {
  ...VALID,
  prompts: { Antrag: "Rolle in Landkreis Osnabrück." },
  prompts_protokoll: { Beschlussvorlage: "Protokoll in Landkreis Osnabrück." },
  prompt_templates: { Antrag: "Rolle in {GEBIET}." },
  prompts_protokoll_templates: { Beschlussvorlage: "Protokoll in {GEBIET}." },
  gebiete: { lindenstadt: "Nordfriesland", melle: "Landkreis Osnabrück" },
  gebiet_unbekannt: "deiner Region",
  gebiet_platzhalter: "{GEBIET}",
};

describe("Gebiets-Felder", () => {
  it("liest Vorlagen und Gebietskarte ein", () => {
    const a = parseSummaryPromptArtifact(V8);
    expect(a?.promptTemplates.Antrag).toBe("Rolle in {GEBIET}.");
    expect(a?.promptsProtokollTemplates.Beschlussvorlage).toBe("Protokoll in {GEBIET}.");
    expect(a?.gebiete.lindenstadt).toBe("Nordfriesland");
    expect(a?.gebietUnbekannt).toBe("deiner Region");
    expect(a?.gebietPlatzhalter).toBe("{GEBIET}");
  });

  it("fällt bei einem Alt-Artefakt auf die fertigen prompts zurück", () => {
    const a = parseSummaryPromptArtifact(VALID);
    expect(a?.promptTemplates).toEqual({});
    expect(a?.gebiete).toEqual({});
  });
});

describe("promptFuerVorlage", () => {
  const a8 = parseSummaryPromptArtifact(V8)!;

  it("setzt das Gebiet der Kommune ein", () => {
    expect(promptFuerVorlage(a8, { vorlagenart: "Antrag", slug: "lindenstadt", mitKontext: false }))
      .toBe("Rolle in Nordfriesland.");
    expect(promptFuerVorlage(a8, { vorlagenart: "Antrag", slug: "melle", mitKontext: false }))
      .toBe("Rolle in Landkreis Osnabrück.");
  });

  it("nimmt für einen unbekannten Slug den neutralen Text, nie Osnabrück", () => {
    expect(promptFuerVorlage(a8, { vorlagenart: "Antrag", slug: "neu", mitKontext: false }))
      .toBe("Rolle in deiner Region.");
    expect(promptFuerVorlage(a8, { vorlagenart: "Antrag", slug: null, mitKontext: false }))
      .toBe("Rolle in deiner Region.");
  });

  it("nimmt den Protokoll-Prompt, sobald ein Beratungsstand vorliegt", () => {
    expect(promptFuerVorlage(a8, { vorlagenart: "Beschlussvorlage", slug: "lindenstadt", mitKontext: true }))
      .toBe("Protokoll in Nordfriesland.");
    // Ohne Protokoll-Eintrag für die Art bleibt es beim Vorlagen-Prompt.
    expect(promptFuerVorlage(a8, { vorlagenart: "Antrag", slug: "lindenstadt", mitKontext: true }))
      .toBe("Rolle in Nordfriesland.");
  });

  it("trimmt die Vorlagenart wie die Python-Seite", () => {
    // summary_prompt.prompt_for macht .strip(); ohne das hier fiele ein
    // Index-Wert mit Leerzeichen still auf 400 statt zu regenerieren.
    expect(promptFuerVorlage(a8, { vorlagenart: " Antrag ", slug: "lindenstadt", mitKontext: false }))
      .toBe("Rolle in Nordfriesland.");
  });

  it("nutzt bei einem Alt-Artefakt die fertig gefüllten prompts", () => {
    const alt = parseSummaryPromptArtifact(VALID)!;
    expect(promptFuerVorlage(alt, { vorlagenart: "Antrag", slug: "lindenstadt", mitKontext: false }))
      .toBe("ROLLE: …");
  });

  it("gibt null für eine Vorlagenart ohne Prompt", () => {
    expect(promptFuerVorlage(a8, { vorlagenart: "Sitzungsvorlage", slug: "lindenstadt", mitKontext: false }))
      .toBeNull();
  });
});

describe("kommunenAmtlich", () => {
  it("liest die Karte für die Kopfzeile und fällt ohne sie auf {} zurück", () => {
    const mit = parseSummaryPromptArtifact({
      prompts: { Antrag: "P" },
      kommunen_amtlich: { beispielhausen: "Gemeinde Beispielhausen" },
    });
    expect(mit?.kommunenAmtlich).toEqual({ beispielhausen: "Gemeinde Beispielhausen" });
    expect(parseSummaryPromptArtifact({ prompts: { Antrag: "P" } })?.kommunenAmtlich).toEqual({});
  });
});
