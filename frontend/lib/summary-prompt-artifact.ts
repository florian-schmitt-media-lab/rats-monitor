// Reiner Parser des von build_summaries.py publizierten Prompt-/Modell-
// Artefakts (data/summary-prompt.json). Bewusst ohne I/O und ohne weitere
// Imports (Vitest-getestet); das Laden/Cachen liegt in summary-prompt-data.ts
// (Pure/Impure-Split wie feedback-record.ts / feedback-store.ts).

// Defaults = die Konstanten aus openai_summary.py / summary_prompt.py —
// greifen nur, falls ein (älteres) Artefakt die Felder noch nicht trägt.
const DEFAULT_MODEL = "gpt-6-luna";
const DEFAULT_REASONING_EFFORT = "medium";
const DEFAULT_MAX_COMPLETION_TOKENS = 16000;
const DEFAULT_INPUT_PREFIX =
  "\n\n---\n\nHier der vollstaendige Volltext GENAU EINER Ratsvorlage " +
  "(automatische PDF-Extraktion, inkl. Kopf- und Unterschriftenzeilen). " +
  "Lies ihn vollstaendig und erzeuge ausschliesslich die Kurzzusammenfassung " +
  "streng nach den obigen Regeln, ohne Vorrede und ohne Anfuehrungszeichen um " +
  "den ganzen Text.\n\n=== VOLLTEXT START ===\n";
const DEFAULT_INPUT_SUFFIX = "\n=== VOLLTEXT ENDE ===";
const DEFAULT_GEBIET_PLATZHALTER = "{GEBIET}";
const DEFAULT_GEBIET_UNBEKANNT = "deiner Region";

export type SummaryPromptArtifact = {
  promptVersion: string;
  prompts: Record<string, string>; // Vorlagenart -> Rollen-/Regel-Prompt
  // Zweite Registry: der Prompt, sobald das Beratungsergebnis protokolliert
  // ist (summary_prompt.PROMPTS_PROTOKOLL). Leer bei einem Alt-Artefakt —
  // dann regeneriert die Route wie bisher mit `prompts`.
  promptsProtokoll: Record<string, string>;
  // Seit v8: dieselben Prompts, aber mit dem Platzhalter {GEBIET} im
  // Rollentext, plus die Karte Slug -> Gebiet. Leer bei einem Alt-Artefakt —
  // dann gelten die fertig gefüllten `prompts` von oben.
  promptTemplates: Record<string, string>;
  promptsProtokollTemplates: Record<string, string>;
  gebiete: Record<string, string>;
  gebietUnbekannt: string;
  gebietPlatzhalter: string;
  // Slug -> amtlicher Kommunenname fuer die Kopfzeile (summary_prompt.
  // KOMMUNEN_AMTLICH, s. lib/summary-input.vorlagenKopf). Leer bei einem
  // Alt-Artefakt — dann gilt der Index-Wert `kommune`.
  kommunenAmtlich: Record<string, string>;
  // Rahmen um den Volltext (summary_prompt.INPUT_PREFIX/INPUT_SUFFIX) — auch
  // der Verbindungstext kommt als Daten aus der Pipeline, nicht als TS-Kopie.
  inputPrefix: string;
  inputSuffix: string;
  model: string;
  reasoningEffort: string;
  maxCompletionTokens: number;
};

/** {key: nicht-leerer String} aus unbekanntem JSON, sonst {}. */
function textMap(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object") return {};
  const out: Record<string, string> = {};
  for (const [key, wert] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof wert === "string" && wert.trim()) out[key] = wert;
  }
  return out;
}

/** Unbekanntes JSON -> validiertes Artefakt oder null. */
export function parseSummaryPromptArtifact(data: unknown): SummaryPromptArtifact | null {
  if (!data || typeof data !== "object") return null;
  const raw = data as Record<string, unknown>;
  const rawPrompts = raw.prompts;
  if (!rawPrompts || typeof rawPrompts !== "object") return null;
  const prompts = textMap(rawPrompts);
  if (Object.keys(prompts).length === 0) return null;
  return {
    promptVersion: typeof raw.prompt_version === "string" ? raw.prompt_version : "",
    prompts,
    promptsProtokoll: textMap(raw.prompts_protokoll),
    promptTemplates: textMap(raw.prompt_templates),
    promptsProtokollTemplates: textMap(raw.prompts_protokoll_templates),
    gebiete: textMap(raw.gebiete),
    kommunenAmtlich: textMap(raw.kommunen_amtlich),
    gebietUnbekannt:
      typeof raw.gebiet_unbekannt === "string" && raw.gebiet_unbekannt
        ? raw.gebiet_unbekannt
        : DEFAULT_GEBIET_UNBEKANNT,
    gebietPlatzhalter:
      typeof raw.gebiet_platzhalter === "string" && raw.gebiet_platzhalter
        ? raw.gebiet_platzhalter
        : DEFAULT_GEBIET_PLATZHALTER,
    inputPrefix:
      typeof raw.input_prefix === "string" && raw.input_prefix
        ? raw.input_prefix
        : DEFAULT_INPUT_PREFIX,
    inputSuffix:
      typeof raw.input_suffix === "string" && raw.input_suffix
        ? raw.input_suffix
        : DEFAULT_INPUT_SUFFIX,
    model: typeof raw.model === "string" && raw.model ? raw.model : DEFAULT_MODEL,
    reasoningEffort:
      typeof raw.reasoning_effort === "string" && raw.reasoning_effort
        ? raw.reasoning_effort
        : DEFAULT_REASONING_EFFORT,
    maxCompletionTokens:
      typeof raw.max_completion_tokens === "number" && raw.max_completion_tokens > 0
        ? raw.max_completion_tokens
        : DEFAULT_MAX_COMPLETION_TOKENS,
  };
}

/**
 * Die Vorlagenarten, für die überhaupt eine Kurzzusammenfassung erzeugt werden
 * kann — Spiegel von `summary_prompt.prompt_for`, das ebenfalls in `PROMPTS`
 * nachschlägt und NICHT in `PROMPTS_PROTOKOLL` (die zweite Registry greift erst,
 * wenn schon ein Beratungsergebnis vorliegt, ist also immer eine Teilmenge).
 *
 * Damit bleibt die Liste eine einzige Quelle: sie steht in Python, wird als
 * Artefakt publiziert und hier nur gelesen. Eine TS-Kopie der Arten würde beim
 * nächsten Eintrag in `PROMPTS` still auseinanderlaufen.
 *
 * Sortiert, damit derselbe Bestand immer dieselbe Liste ergibt (die Reihenfolge
 * eines JSON-Objekts ist nichts, worauf man sich verlassen sollte); benutzt wird
 * sie ausschließlich als Nachschlage-Menge, nie als Anzeige.
 */
export function zusammenfassbareArten(artifact: SummaryPromptArtifact | null): string[] {
  if (!artifact) return [];
  return Object.keys(artifact.prompts).sort();
}

/**
 * Der Prompt fuer EINE Vorlage — Registry-Treffer plus eingesetztes Gebiet.
 *
 * Spiegel von `summary_prompt.prompt_for` + `mit_gebiet` + der Prompt-Wahl in
 * `build_summaries.run`. Die Regel steht damit an EINER Stelle vor beiden
 * Ausgabewegen (Pipeline und "Neu erstellen"), statt in der Route zu leben.
 *
 * Zwei Dinge, die man leicht falsch macht:
 * - **Die Vorlagenart wird getrimmt.** Python macht `.strip()`; ohne das hier
 *   faellt ein Index-Wert mit Leerzeichen still auf 400 statt zu regenerieren.
 * - **Ein unbekannter Slug bekommt NIE den Osnabrueck-Text**, sondern
 *   `gebietUnbekannt`. Eine neu angeschlossene Kommune soll unspezifisch
 *   klingen, nicht falsch.
 *
 * Alt-Artefakt ohne `prompt_templates`: dann gelten die fertig gefuellten
 * `prompts`, und das Ergebnis ist byte-genau das Verhalten bis v7.
 */
export function promptFuerVorlage(
  artifact: SummaryPromptArtifact,
  opts: { vorlagenart: string | null; slug: string | null; mitKontext: boolean },
): string | null {
  const art = (opts.vorlagenart ?? "").trim();
  if (!art) return null;
  const vorlage =
    (opts.mitKontext && artifact.promptsProtokollTemplates[art]) ||
    artifact.promptTemplates[art];
  if (vorlage) {
    const gebiet = artifact.gebiete[(opts.slug ?? "").trim()] ?? artifact.gebietUnbekannt;
    return vorlage.split(artifact.gebietPlatzhalter).join(gebiet);
  }
  return (opts.mitKontext && artifact.promptsProtokoll[art]) || artifact.prompts[art] || null;
}
