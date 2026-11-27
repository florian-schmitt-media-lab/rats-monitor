// Was ein Klick auf den Text einer Kurzzusammenfassung tut.
//
// PostHog zeigte (2026-09-29), dass Redakteure den Kurzfassungstext auf den
// Heute- und Explorer-Karten anklicken und nichts passiert: Der Text ist der
// größte Block der Karte, der Titel darüber die einzige Klickfläche. Der Text
// führt deshalb dorthin, wohin der Titel führt.
//
// Ein echtes <a> um den Text geht nicht: Die Kurzfassung trägt selbst Links
// (Personen), und ein Link im Link ist kein gültiges HTML. Also ein Klick-
// Handler, der sich wie ein Link benimmt, und diese Regel entscheidet, wann er
// greift. Sie steht hier und nicht in der Komponente, weil jede Karte sie teilt
// (Summary.tsx ist der einzige Verwender).

export type KurzfassungZiel = { href: string; neuerTab: boolean };

export type KurzfassungKlick = {
  /** Wohin der Titel der Karte führt; `null` = der Text bleibt passiv. */
  ziel: KurzfassungZiel | null;
  /** Der Klick traf einen Link oder Knopf IM Text (Person, Neu erstellen). */
  imInteraktiven: boolean;
  /** Es ist Text markiert: wer markiert, will kopieren, nicht weg. */
  textAusgewaehlt: boolean;
  /**
   * `MouseEvent.detail`: der wievielte Klick in Folge. Ab dem zweiten markiert
   * der Browser ein Wort bzw. einen Absatz; das ist Auswahl, kein Weg.
   */
  klickZahl: number;
  /** `MouseEvent.button`: 0 links, 1 Mitte, 2 rechts. */
  taste: number;
  meta: boolean;
  ctrl: boolean;
  shift: boolean;
  alt: boolean;
};

/**
 * Wie lange ein schlichter Klick wartet, bevor er navigiert. Der erste Klick
 * eines Doppelklicks trägt noch keine Auswahl und ließe sich sonst nicht vom
 * Einzelklick unterscheiden: wer ein Wort per Doppelklick markieren will,
 * landete auf der Detailseite. Folgt binnen dieser Frist ein zweiter Klick,
 * bricht die Komponente ab. Unter der üblichen Doppelklick-Schwelle der
 * Systeme (ca. 400 bis 500 ms), aber kurz genug, um nicht zu stocken.
 */
export const DOPPELKLICK_FRIST_MS = 250;

/**
 * `"hier"` navigiert im selben Tab, `"neuer-tab"` öffnet einen neuen (wie
 * Cmd/Strg-Klick oder Mittelklick auf einen Link), `"nichts"` lässt den Klick
 * dem Browser bzw. dem inneren Element.
 */
export function kurzfassungKlick(k: KurzfassungKlick): "hier" | "neuer-tab" | "nichts" {
  if (!k.ziel || k.imInteraktiven || k.textAusgewaehlt || k.klickZahl > 1) return "nichts";
  // Alt-Klick lädt einen Link im Browser herunter; das ergibt hier keinen Sinn.
  if (k.alt) return "nichts";
  if (k.taste === 1) return "neuer-tab";
  if (k.taste !== 0) return "nichts";
  if (k.meta || k.ctrl || k.shift || k.ziel.neuerTab) return "neuer-tab";
  return "hier";
}
