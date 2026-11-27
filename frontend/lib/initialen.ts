/**
 * Initialen für den Avatar in der Kopfleiste — „Alex Muster" → „AM".
 *
 * Bei mehr als zwei Namensteilen zählen erster und LETZTER Teil: „Anna Maria
 * van Dijk" ist eine Anna Dijk, keine Anna Maria. Ein leerer Name darf hier
 * nicht werfen (der Anzeigename kommt aus einem fremden Google-Profil) —
 * deshalb das Fragezeichen als sichtbarer, harmloser Rückfall.
 */
export function initialen(name: string): string {
  const teile = name.trim().split(/\s+/).filter(Boolean);
  if (teile.length === 0) return "?";
  const erste = teile[0][0] ?? "";
  const letzte = teile.length > 1 ? (teile[teile.length - 1][0] ?? "") : "";
  return (erste + letzte).toUpperCase();
}
