// Stabile Zuordnung eines Schluessels zu einem von `teile` Teilen (FNV-1a).
//
// Speist die zerlegten Explorer-Endpunkte (`/api/explorer-aktuell/[gebiet]/[teil]`,
// `/api/explorer-archiv/[gebiet]/[teil]`). Die Zuordnung haengt NUR am Schluessel, nie
// am Bestand: die Teile revalidieren unabhaengig voneinander, und eine
// Zuordnung per Array-Scheibe verschoebe beim Wachsen Eintraege zwischen
// Teilen — einer mit altem und einer mit neuem Stand liessen sie still fallen.
export function teilVon(schluessel: string, teile: number): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < schluessel.length; i++) {
    h ^= schluessel.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0) % teile;
}
