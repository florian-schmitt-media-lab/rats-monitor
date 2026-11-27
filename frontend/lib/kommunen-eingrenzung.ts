// Der Kommunen-Block der Explorer-Seitenleiste: eingeklappt, bis jemand ihn
// braucht.
//
// Warum das überhaupt eine eigene Regel ist: Die Seitenleiste zeigte bis
// 2026-08-12 jede Kommune des Gebiets als Chip — dieselbe Menge, die das
// Vollbild-Modal „Mein Gebiet" verwaltet. Zwei Listen derselben Kommunen lesen
// sich wie zwei Einstellungen, obwohl sie Verschiedenes meinen: Das GEBIET ist
// dauerhaft und gilt auch auf Heute, bei den Mandatsträgern und im Kalender;
// die CHIPS gelten nur für die laufende Suche und stehen in der URL.
//
// Also steht dort im Ruhezustand nur noch die Zusammenfassung, und die Chips
// kommen auf Wunsch. Die drei Fälle, in denen sie trotzdem von selbst
// erscheinen müssen, sind der eigentliche Inhalt dieses Moduls.

export type Eingrenzung = {
  /** Wie viele Kommunen des Gebiets die laufende Suche zeigt. */
  aktiv: number;
  /** Nimmt der Nutzer gerade Kommunen aus der laufenden Suche heraus? */
  eingegrenzt: boolean;
  /** Soll die Chipliste sichtbar sein? */
  zeigtChips: boolean;
};

export function kommunenEingrenzung({
  gebietChips,
  staedte,
  offen,
  linkAusserhalb = false,
}: {
  /** Die Chips der Spalte: die Kommunen des Gebiets — oder die eines fremden Links. */
  gebietChips: readonly string[];
  /** Der `stadt`-Parameter. Leer heißt „alle Chips aktiv" (s. `waehleKommuneTemporaer`). */
  staedte: ReadonlySet<string>;
  /** Hat der Nutzer die Liste selbst aufgeklappt? */
  offen: boolean;
  /** Zeigt der Link Kommunen außerhalb des eigenen Gebiets? */
  linkAusserhalb?: boolean;
}): Eingrenzung {
  const aktiv =
    staedte.size === 0
      ? gebietChips.length
      : gebietChips.filter((k) => staedte.has(k)).length;

  // Ein Link darf alle Kommunen des Gebiets einzeln aufzählen — das ist keine
  // Einschränkung, sonst stünde dort dauerhaft „3 von 3 · zurücksetzen".
  const eingegrenzt = staedte.size > 0 && aktiv < gebietChips.length;

  return {
    aktiv,
    eingegrenzt,
    // Bei einem fremden Link sind die Chips die Kommunen DES LINKS. Sie
    // einzuklappen versteckte genau das, was der Hinweis darüber ankündigt.
    zeigtChips: offen || eingegrenzt || linkAusserhalb,
  };
}
