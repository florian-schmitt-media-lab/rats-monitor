// Die Ansicht im Fenster „Mein Gebiet": Karte und Liste, nur Karte, nur Liste.
// Gespeichert wird sie im Konto (lib/preferences `gebietAnsicht`); ohne Wahl
// startet das Fenster mit der Liste, weil die meisten ihre Kommunen beim Namen
// kennen und die Liste dazu eine kleine Karte zeigt.

export const GEBIET_ANSICHTEN = ["beides", "karte", "liste"] as const;
export type GebietAnsicht = (typeof GEBIET_ANSICHTEN)[number];

export const STANDARD_ANSICHT: GebietAnsicht = "liste";

export function istGebietAnsicht(w: unknown): w is GebietAnsicht {
  return typeof w === "string" && (GEBIET_ANSICHTEN as readonly string[]).includes(w);
}

/** Die Ansicht beim Öffnen: die gespeicherte, sonst die Liste. */
export function startAnsicht(gespeichert: unknown): GebietAnsicht {
  return istGebietAnsicht(gespeichert) ? gespeichert : STANDARD_ANSICHT;
}
