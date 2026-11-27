// Fund-Ids sind deterministisch `f-` + 12 Hex-Zeichen (docs/storyalarm.md,
// storyalarm_fund.ist_gueltige_fund_id). Eigenes Modul, weil Loader, Routen,
// Nutzerzustand und Token sie prüfen: Schutz gegen Pfad-Tricks im Objekt-Key.

export function isValidFundId(id: unknown): id is string {
  return typeof id === "string" && /^f-[0-9a-f]{12}$/.test(id);
}
