// Reiner Parser des von build_sitzungs_summaries.py publizierten Prompt-/
// Modell-Artefakts (data/sitzungs-prompt.json). Ohne I/O und ohne weitere
// Imports (Vitest-getestet); das Laden/Cachen liegt in sitzungs-prompt-data.ts
// — derselbe Pure/Impure-Split wie summary-prompt-artifact.ts.
//
// Warum ein EIGENES Artefakt neben data/summary-prompt.json: der
// Einladungs-Prompt steht nicht in der Vorlagen-Registry `PROMPTS` (eine
// Einladung hat keine `vorlagenart`), er trägt seine eigene Version, und zwei
// Jobs sollen nicht dieselbe Datei schreiben.

// Defaults = die Konstanten aus openai_summary.py / summary_prompt.py — sie
// greifen nur, falls ein (älteres) Artefakt die Felder noch nicht trägt.
const DEFAULT_MODEL = "gpt-6-luna";
const DEFAULT_REASONING_EFFORT = "medium";
const DEFAULT_MAX_COMPLETION_TOKENS = 16000;
const DEFAULT_MAX_EINLADUNGEN = 3;
const DEFAULT_INPUT_PREFIX = "\n\n=== EINLADUNGEN START ===\n";
const DEFAULT_INPUT_SUFFIX = "\n=== EINLADUNGEN ENDE ===";
const DEFAULT_GEBIET_PLATZHALTER = "{GEBIET}";
const DEFAULT_GEBIET_UNBEKANNT = "deiner Region";

export type SitzungsPromptArtifact = {
  promptVersion: string;
  /** Fertig gefüllt (abwärtskompatibel) — ohne Platzhalter. */
  prompt: string;
  /** Mit `{GEBIET}`; leer bei einem Alt-Artefakt, dann gilt `prompt`. */
  promptTemplate: string;
  gebiete: Record<string, string>;
  gebietUnbekannt: string;
  gebietPlatzhalter: string;
  /** Rahmen um die Einladungsblöcke (summary_prompt.EINLADUNG_PREFIX/SUFFIX). */
  inputPrefix: string;
  inputSuffix: string;
  /** Wie viele Einladungs-Dokumente höchstens in den Input gehen. */
  maxEinladungen: number;
  model: string;
  reasoningEffort: string;
  maxCompletionTokens: number;
};

function textMap(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object") return {};
  const out: Record<string, string> = {};
  for (const [key, wert] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof wert === "string" && wert.trim()) out[key] = wert;
  }
  return out;
}

function text(raw: unknown, fallback: string): string {
  return typeof raw === "string" && raw ? raw : fallback;
}

/** Unbekanntes JSON -> validiertes Artefakt oder null. */
export function parseSitzungsPromptArtifact(
  data: unknown,
): SitzungsPromptArtifact | null {
  if (!data || typeof data !== "object") return null;
  const raw = data as Record<string, unknown>;
  const prompt = text(raw.prompt, "");
  const promptTemplate = text(raw.prompt_template, "");
  // Ohne Prompt gibt es nichts zu erzeugen. Lieber gar kein Knopf als einer,
  // der am Server in einen 400er läuft (dieselbe Regel wie beim Vorlagen-
  // Artefakt).
  if (!prompt.trim() && !promptTemplate.trim()) return null;
  return {
    promptVersion: text(raw.prompt_version, ""),
    prompt,
    promptTemplate,
    gebiete: textMap(raw.gebiete),
    gebietUnbekannt: text(raw.gebiet_unbekannt, DEFAULT_GEBIET_UNBEKANNT),
    gebietPlatzhalter: text(raw.gebiet_platzhalter, DEFAULT_GEBIET_PLATZHALTER),
    inputPrefix: text(raw.input_prefix, DEFAULT_INPUT_PREFIX),
    inputSuffix: text(raw.input_suffix, DEFAULT_INPUT_SUFFIX),
    maxEinladungen:
      typeof raw.max_einladungen === "number" && raw.max_einladungen > 0
        ? raw.max_einladungen
        : DEFAULT_MAX_EINLADUNGEN,
    model: text(raw.model, DEFAULT_MODEL),
    reasoningEffort: text(raw.reasoning_effort, DEFAULT_REASONING_EFFORT),
    maxCompletionTokens:
      typeof raw.max_completion_tokens === "number" && raw.max_completion_tokens > 0
        ? raw.max_completion_tokens
        : DEFAULT_MAX_COMPLETION_TOKENS,
  };
}

/**
 * Der Rollentext für DIESE Kommune — Spiegel von `summary_prompt.mit_gebiet`.
 *
 * Die Gebietskarte kommt als Daten aus der Pipeline, nicht als TS-Kopie: sonst
 * liefe „Neu erstellen" in den Kommunen eines zweiten Gebiets unter der
 * Rolle des Standard-Gebiets. Trägt das Artefakt keine Vorlage (Alt-Stand), gilt der
 * bereits gefüllte `prompt`.
 */
export function promptFuerSitzung(
  artifact: SitzungsPromptArtifact,
  slug: string | null,
): string {
  if (!artifact.promptTemplate) return artifact.prompt;
  const gebiet =
    (slug && artifact.gebiete[slug]) || artifact.gebietUnbekannt;
  return artifact.promptTemplate.split(artifact.gebietPlatzhalter).join(gebiet);
}
