// Welcher Gebiets-Hinweis oben auf Heute steht: die ruhige Zeile „Dein
// Gebiet: …", das Band „Noch kein Gebiet gewählt" oder die einmalige Frage
// nach dem Gebiet.
//
// Das entscheidet erst das Profil (/api/preferences), also nach dem Mount.
// Bis dahin hält ein unsichtbarer Platzhalter den Platz. Weil Band und Frage
// höher sind als die Zeile (und gut die Hälfte der Profile kein Gebiet hat,
// gezählt 2026-10-01: 15 von 34), merkt sich das Gerät, was beim letzten
// Besuch stand, und ein Head-Script setzt es vor dem ersten Paint als
// `data-heute-kopf` auf <html>. Das CSS zeigt dann den passenden Platzhalter,
// und der echte Hinweis erscheint ohne Sprung (Layout Shift).
//
// Stimmt der gemerkte Wert nicht mehr (Gebiet auf einem anderen Gerät oder
// abseits von Heute gewählt, etwa im Explorer), springt es genau einmal;
// danach steht der neue Wert.

import type { EinfacherSpeicher } from "./besuch";

export const HEUTE_KOPF_KEY = "ratsmonitor-heute-kopf";

export type HeuteKopf = "zeile" | "band" | "frage";

/**
 * Der Storyalarm-Kasten auf Heute (app/storyalarm/components/StoryalarmHinweis)
 * hängt am Gebiet aus dem Profil. Bis es da ist, gilt die Vorbelegung
 * Osnabrück, und der Kasten steht im Server-HTML. Wer ihn beim letzten Besuch
 * nicht hatte (anderes Gebiet), bekommt `data-heute-sa="aus"` vor dem ersten
 * Paint, und das CSS blendet ihn bis zum Profil aus: so blitzt er nicht kurz
 * auf und reißt die Seite nicht nach oben.
 */
export const HEUTE_SA_KEY = "ratsmonitor-heute-storyalarm";

/** Was tatsächlich angezeigt wird; die Frage hat Vorrang (heute-client). */
export function heuteKopf({ frage, band }: { frage: boolean; band: boolean }): HeuteKopf {
  if (frage) return "frage";
  if (band) return "band";
  return "zeile";
}

/**
 * Nur Band und Frage werden zum Attribut: die Zeile ist der Standard-
 * Platzhalter. Das leere `catch` folgt `kopfScript` (lib/darstellung): das
 * Script läuft vor dem Fehler-Reporting, und ein gesperrter localStorage heißt
 * nur „Standard".
 */
export function heuteKopfScript(): string {
  return (
    `(function(){try{var v=localStorage.getItem(${JSON.stringify(HEUTE_KOPF_KEY)});` +
    `if(v==="band"||v==="frage")document.documentElement.setAttribute("data-heute-kopf",v);` +
    `if(localStorage.getItem(${JSON.stringify(HEUTE_SA_KEY)})==="aus")` +
    `document.documentElement.setAttribute("data-heute-sa","aus");` +
    `}catch(e){}})()`
  );
}

/** Merkt den angezeigten Hinweis für den nächsten Aufruf. */
export function merkeHeuteKopf(
  speicher: Pick<EinfacherSpeicher, "setItem"> | null | undefined,
  kopf: HeuteKopf
): void {
  if (!speicher) return;
  try {
    speicher.setItem(HEUTE_KOPF_KEY, kopf);
  } catch {
    // Gesperrter Speicher ist eine erwartete Umgebung (s. lib/besuch), kein
    // Fehler: dann bleibt es beim Standard-Platzhalter.
  }
}

/** Merkt, ob der Storyalarm-Kasten stand (Gebiet mit Storyalarm), für den nächsten Aufruf. */
export function merkeHeuteStoryalarm(
  speicher: Pick<EinfacherSpeicher, "setItem"> | null | undefined,
  an: boolean
): void {
  if (!speicher) return;
  try {
    speicher.setItem(HEUTE_SA_KEY, an ? "an" : "aus");
  } catch {
    // Wie oben: gesperrter Speicher heißt Standard (Kasten steht bis zum Profil).
  }
}
