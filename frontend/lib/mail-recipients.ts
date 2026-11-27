// Parst eine komma-separierte Empfänger-Liste aus einer Env-Var (z.B.
// FEEDBACK_TO="a@x.de,b@y.de") in ein Array für Resends `to`-Feld.
export function parseRecipients(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}
