// Progressives Rendern der Vorlagen-Trefferliste.
//
// Die Liste bekommt ALLE gefilterten Vorlagen (die Filterung laeuft im Client
// ueber den kompletten Index), rendert aber nur einen Schwung Karten und legt
// beim Scrollen nach. Vorher standen bis zu KARTEN_MAX Karten sofort im DOM —
// mitsamt Kurzzusammenfassung, Themen-Chips und Beratungsfolge das teuerste
// Stueck der Seite.
//
// Reines Modul, kein React: die Entscheidung "wie viele Karten, Sentinel ja/nein,
// Ueberlauf-Hinweis ja/nein" liegt an EINER Stelle und ist isoliert testbar.
// Der Explorer rendert nur noch, was hier herauskommt.

// Erster Schwung. Deckt einen grossen Bildschirm sicher ab, damit der Sentinel
// nicht schon beim ersten Paint im Viewport steht (das laedt sonst sofort nach).
export const KARTEN_START = 60;
// Nachschlag je Sentinel-Treffer.
export const KARTEN_SCHRITT = 60;
// Harte Obergrenze der Trefferliste — daruber hinaus wird nicht gerendert,
// sondern zum Verfeinern der Filter aufgefordert. Gilt auch fuer die
// Sitzungsdokument-Sektion im Explorer.
export const KARTEN_MAX = 400;

export type ListenStand = {
  /** So viele Karten rendern. */
  karten: number;
  /** Sentinel ans Listenende haengen (es kommen noch Karten). */
  nachladen: boolean;
  /** "… und X weitere" — 0 heisst: kein Hinweis. */
  ueberlauf: number;
};

/**
 * Der komplette Anzeigezustand der Trefferliste aus Trefferzahl und Zaehlerstand.
 *
 * Der Ueberlauf-Hinweis erscheint bewusst ERST, wenn bis KARTEN_MAX alles
 * gerendert ist. Stuende er schon nach dem ersten Schwung, laese er sich wie
 * "mehr gibt es nicht" — obwohl direkt darunter weitere Karten nachkommen.
 */
export function listenStand(gefiltert: number, sichtbar: number): ListenStand {
  const machbar = Math.min(gefiltert, KARTEN_MAX);
  const karten = Math.min(sichtbar, machbar);
  const nachladen = karten < machbar;
  return { karten, nachladen, ueberlauf: nachladen ? 0 : gefiltert - karten };
}

/**
 * Naechster Zaehlerstand. Der Deckel bei KARTEN_MAX haelt den State endlich:
 * der Observer kann mehrfach feuern, ohne dass der Zaehler davonlaeuft.
 */
export function mehrKarten(sichtbar: number): number {
  return Math.min(sichtbar + KARTEN_SCHRITT, KARTEN_MAX);
}
