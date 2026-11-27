// Der Modell-Input der Regenerierung: Prompt + Volltext-Rahmen kommen als
// Daten aus dem Prompt-Artefakt (ohne Feedback byte-identisch zum
// Pipeline-Input von summary_prompt.build_input); MIT Feedback kommen alte
// Zusammenfassung + Nutzer-Feedback als klar markierte Blöcke dazu.
import { describe, expect, it } from "vitest";
import { buildSummaryInput, vorlagenKopf } from "./summary-input";
import { parseSummaryPromptArtifact } from "./summary-prompt-artifact";

const PROMPT = "ROLLE-X";
const VOLLTEXT = "DER VOLLTEXT";
const BASE = {
  prompt: PROMPT,
  volltext: VOLLTEXT,
  inputPrefix: "\n\n---\n<RAHMEN>\n=== VOLLTEXT START ===\n",
  inputSuffix: "\n=== VOLLTEXT ENDE ===",
};

describe("buildSummaryInput ohne Feedback", () => {
  it("komponiert Prompt + Prefix + Volltext + Suffix aus den Artefakt-Daten", () => {
    const out = buildSummaryInput(BASE);
    expect(out).toBe(
      "ROLLE-X\n\n---\n<RAHMEN>\n=== VOLLTEXT START ===\nDER VOLLTEXT\n=== VOLLTEXT ENDE ===",
    );
  });

  it("liefert mit den Parser-Defaults den bekannten Pipeline-Rahmen", () => {
    // Fallback-Pfad für ein Artefakt ohne input_prefix/suffix: die Defaults im
    // Parser müssen den Python-Verbindungstext tragen.
    const artifact = parseSummaryPromptArtifact({ prompts: { Antrag: "P" } })!;
    const out = buildSummaryInput({
      prompt: PROMPT,
      volltext: VOLLTEXT,
      inputPrefix: artifact.inputPrefix,
      inputSuffix: artifact.inputSuffix,
    });
    expect(out.startsWith("ROLLE-X\n\n---\n\n")).toBe(true);
    expect(out).toContain("Hier der vollstaendige Volltext GENAU EINER Ratsvorlage");
    expect(out).toContain("\n\n=== VOLLTEXT START ===\nDER VOLLTEXT\n=== VOLLTEXT ENDE ===");
    expect(out.endsWith("=== VOLLTEXT ENDE ===")).toBe(true);
  });
});

describe("buildSummaryInput mit Feedback", () => {
  it("hängt alte Zusammenfassung + Feedback als markierte Blöcke an", () => {
    const out = buildSummaryInput({
      ...BASE,
      oldSummary: "ALTE FASSUNG",
      feedback: "Bitte kürzer.",
    });
    expect(out).toContain("=== ALTE ZUSAMMENFASSUNG START ===\nALTE FASSUNG\n=== ALTE ZUSAMMENFASSUNG ENDE ===");
    expect(out).toContain("=== FEEDBACK START ===\nBitte kürzer.\n=== FEEDBACK ENDE ===");
    // Der Volltext-Teil bleibt unverändert davor.
    expect(out.indexOf("=== VOLLTEXT ENDE ===")).toBeLessThan(
      out.indexOf("=== ALTE ZUSAMMENFASSUNG START ==="),
    );
  });

  it("ohne (leeres) Feedback wird auch die alte Zusammenfassung NICHT angehängt", () => {
    const out = buildSummaryInput({ ...BASE, oldSummary: "ALTE FASSUNG", feedback: "   " });
    expect(out).not.toContain("ALTE ZUSAMMENFASSUNG");
    expect(out.endsWith("=== VOLLTEXT ENDE ===")).toBe(true);
  });
});

describe("buildSummaryInput mit Beratungskontext", () => {
  it("hängt den Kontext hinter den geschlossenen Volltext-Rahmen", () => {
    const out = buildSummaryInput({ ...BASE, kontext: "\n\n=== PROTOKOLLAUSZUG ===\nZu 5.2 ..." });
    expect(out).toBe(
      "ROLLE-X\n\n---\n<RAHMEN>\n=== VOLLTEXT START ===\nDER VOLLTEXT\n=== VOLLTEXT ENDE ===" +
        "\n\n=== PROTOKOLLAUSZUG ===\nZu 5.2 ...",
    );
  });

  it("stellt den Kontext VOR den Feedback-Anhang", () => {
    const out = buildSummaryInput({
      ...BASE,
      kontext: "KONTEXT",
      oldSummary: "alt",
      feedback: "kürzer bitte",
    });
    expect(out.indexOf("KONTEXT")).toBeLessThan(out.indexOf("ALTE ZUSAMMENFASSUNG"));
  });
});

describe("Feedback ohne vorhandene Vorgängerfassung", () => {
  const BASIS = {
    prompt: "P",
    volltext: "VT",
    inputPrefix: "<<",
    inputSuffix: ">>",
  };

  // Erreichbar geworden mit dem On-Demand-Erstellen: data/summaries.json wird
  // mit max-age=300 ausgeliefert, der Server kann eine gerade erst erzeugte
  // Zusammenfassung also bis zu fünf Minuten lang noch nicht sehen. Schickt der
  // Nutzer in diesem Fenster Feedback, stand vorher „Eine vorherige Version
  // dieser Zusammenfassung war:" gefolgt von NICHTS im Modell-Input.
  it("behauptet keine Vorgängerfassung, wenn keine vorliegt", () => {
    const input = buildSummaryInput({ ...BASIS, feedback: "Bitte kürzer." });
    expect(input).not.toContain("Eine vorherige Version");
    expect(input).not.toContain("=== ALTE ZUSAMMENFASSUNG START ===");
  });

  // Das Feedback selbst darf trotzdem nicht verloren gehen — es stillschweigend
  // zu verwerfen wäre schlimmer als der leere Block.
  it("reicht das Feedback trotzdem ans Modell weiter", () => {
    const input = buildSummaryInput({ ...BASIS, feedback: "Bitte kürzer." });
    expect(input).toContain("=== FEEDBACK START ===\nBitte kürzer.");
  });

  it("nimmt bei vorhandener Vorgängerfassung weiterhin beide Blöcke", () => {
    const input = buildSummaryInput({
      ...BASIS,
      oldSummary: "ALT",
      feedback: "Bitte kürzer.",
    });
    expect(input).toContain("=== ALTE ZUSAMMENFASSUNG START ===\nALT");
    expect(input).toContain("=== FEEDBACK START ===\nBitte kürzer.");
  });

  it("behandelt eine leere Vorgängerfassung wie keine", () => {
    const input = buildSummaryInput({ ...BASIS, oldSummary: "   ", feedback: "F" });
    expect(input).not.toContain("=== ALTE ZUSAMMENFASSUNG START ===");
  });
});

// Zwilling zu summary_prompt.kopf_fuer: dieselben Zeichen wie die Pipeline,
// sonst erzeugt "Neu erstellen" etwas anderes als der stündliche Lauf.
describe("vorlagenKopf", () => {
  it("nennt Kommune und ausgeschriebenes Datum", () => {
    expect(
      vorlagenKopf({ kommune: "Gemeinde Beispielhausen", stadt: "Beispielhausen", freigabedatum: "2026-02-04" }),
    ).toBe("\n\nKommune: Gemeinde Beispielhausen\nDatum der Vorlage: 4. Februar 2026");
  });

  it("nimmt den amtlichen Namen aus dem Artefakt vor dem Index-Wert", () => {
    expect(
      vorlagenKopf(
        { slug: "beispielhausen", kommune: "Beispielhausen" },
        { beispielhausen: "Gemeinde Beispielhausen" },
      ),
    ).toBe("\n\nKommune: Gemeinde Beispielhausen");
  });

  it("fällt auf die Stadt zurück und lässt Fehlendes weg", () => {
    expect(vorlagenKopf({ stadt: "Belm" })).toBe("\n\nKommune: Belm");
    expect(vorlagenKopf({})).toBe("");
  });
});

describe("buildSummaryInput mit Kopfzeile", () => {
  it("setzt den Kopf zwischen Prompt und Volltext-Rahmen", () => {
    const out = buildSummaryInput({ ...BASE, kopf: "\n\nKommune: Belm" });
    expect(out.startsWith("ROLLE-X\n\nKommune: Belm\n\n---\n<RAHMEN>")).toBe(true);
  });
});
