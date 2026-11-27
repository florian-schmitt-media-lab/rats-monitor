// Das Ergebnis EINER Station der Beratungsfolge, für die Pille neben der
// Beratungsart („Entscheidung" + „vertagt").
//
// Spiegel von `beschluss_prompt.LABEL_ZU_ERGEBNIS` (Python). Die Allowlist
// dort entscheidet, was als Ergebnis zählt; hier steht sie nur, damit die
// Beratungsfolge ihre Pillen einfärben kann, ohne dass ein Feld je Station in
// den Explorer-Payload wandert (die erklärte Skalierungswand). Ein
// Kopplungstest liest die Python-Fassung und bricht, sobald beide driften.
//
// Was NICHT in der Allowlist steht, bekommt keine Ergebnis-Pille: manches RIS
// schreibt in dasselbe Feld den Link-Text des Beschlussdokuments, ein anderes
// einen freien Abstimmungsvermerk („Abstimmung: 9 dafür, 2 dagegen").

export const LABEL_ZU_ERGEBNIS: Record<string, string> = {
  "ungeändert beschlossen": "angenommen",
  "geändert beschlossen": "angenommen",
  abgelehnt: "abgelehnt",
  "zur kenntnis genommen": "kenntnisnahme",
  "ungeänderte empfehlung": "empfohlen",
  "geänderte empfehlung": "empfohlen",
  "ohne empfehlung": "unklar",
  "an verwaltung zurück verwiesen": "verwiesen",
  vertagt: "vertagt",
  zurückgestellt: "vertagt",
  zurückgezogen: "zurueckgezogen",
};

/** Ergebnis-Wert zum Vermerk einer Station, oder null (kein RIS-Ergebnis). */
export function stationsErgebnis(beschluss: string | null | undefined): string | null {
  const schluessel = (beschluss ?? "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  return LABEL_ZU_ERGEBNIS[schluessel] ?? null;
}
