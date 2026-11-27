// Pfeiltasten-Führung für Menüs mit role="menu" (`AktionsMenue`). Ein Menü in
// dieser Rolle verspricht Screenreadern Pfeiltasten statt Tab; ohne sie wäre
// die Rolle eine falsche Ansage.

/**
 * Index des Menüpunkts, der nach `taste` den Fokus bekommt, oder `null`, wenn
 * die Taste nicht dem Menü gehört. `aktuell` ist -1, solange noch kein Punkt
 * den Fokus hat.
 */
export function naechsterMenuePunkt(taste: string, aktuell: number, anzahl: number): number | null {
  if (anzahl <= 0) return null;
  switch (taste) {
    case "ArrowDown":
      return aktuell < 0 ? 0 : (aktuell + 1) % anzahl;
    case "ArrowUp":
      return aktuell < 0 ? anzahl - 1 : (aktuell - 1 + anzahl) % anzahl;
    case "Home":
      return 0;
    case "End":
      return anzahl - 1;
    default:
      return null;
  }
}
