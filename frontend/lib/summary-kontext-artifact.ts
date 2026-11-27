// Reiner Parser des von build_summaries.py publizierten Kontext-Artefakts
// (data/summary-kontext.json). Bewusst ohne I/O und ohne weitere Imports
// (Vitest-getestet); das Laden/Cachen liegt in summary-kontext-data.ts
// (Pure/Impure-Split wie summary-prompt-artifact.ts / summary-prompt-data.ts).

export type SummaryKontext = {
  // "protokoll" = Protokollauszug vorhanden, "beratungsfolge" = nur das
  // Ergebnis-Label aus der Beratungsfolge.
  stufe: string;
  // Wiedererkennung des Beratungsstands. Die Regenerierungs-Route schreibt sie
  // unverändert in den summaries-Eintrag zurück — sonst hielte der nächste
  // Pipeline-Lauf die Regenerierung des Nutzers für veraltet und ersetzte sie.
  fingerprint: string;
  // Der FERTIGE Zusatzblock hinter dem Volltext. Zusammengesetzt hat ihn die
  // Pipeline (summary_prompt.ergebnis_kontext), damit es hier keine zweite,
  // driftende Fassung der Regeln gibt.
  kontext: string;
};

export type SummaryKontextMap = Record<string, SummaryKontext>;

/** Unbekanntes JSON -> validierte Map (leer bei fehlendem/kaputtem Artefakt). */
export function parseSummaryKontext(data: unknown): SummaryKontextMap {
  if (!data || typeof data !== "object") return {};
  const out: SummaryKontextMap = {};
  for (const [id, roh] of Object.entries(data as Record<string, unknown>)) {
    if (!roh || typeof roh !== "object") continue;
    const e = roh as Record<string, unknown>;
    if (typeof e.kontext !== "string" || !e.kontext.trim()) continue;
    out[id] = {
      stufe: typeof e.stufe === "string" ? e.stufe : "",
      fingerprint: typeof e.fingerprint === "string" ? e.fingerprint : "",
      kontext: e.kontext,
    };
  }
  return out;
}
