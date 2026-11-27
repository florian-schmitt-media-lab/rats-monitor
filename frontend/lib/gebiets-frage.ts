// Die einmalige Frage „In welchem Gebiet arbeitest du?" — reine Regeln.
//
// Bis zum Anschluss von Nordfriesland gab es genau ein Gebiet, und niemand
// musste eines wählen. Mit dem zweiten Gebiet wird die Frage nötig: Ein
// Bestandsprofil trägt kein `region`, und die App zeigt bis zur Antwort
// Osnabrück (`STANDARD_GEBIET`). Genau EINMAL soll sie deshalb fragen.
//
// Kein React, kein localStorage — der Speicher-Teil liegt in `lib/besuch.ts`
// (`gebietsFrageWeg`/`merkeGebietsFrageWeg`), die Darstellung im Band auf der
// Heute-Ansicht.

import { GEBIETE, GEBIETS_LABEL, type GebietKey } from "./regionen";

export type GebietsFrageOption = { key: GebietKey; label: string };

/**
 * Soll die Frage gestellt werden?
 *
 * Fünf Bedingungen. Die vorletzte ist die, die man vergisst: Solange nur EIN
 * Gebiet erfasst ist, hat die Frage genau eine mögliche Antwort und ist keine
 * Frage. Das Band bleibt dann weg und erscheint von selbst an dem Tag, an dem
 * die zweite Region Daten liefert — datengetrieben, ohne Code-Änderung.
 *
 * Die letzte ist die Ladezeit: Bis das Profil da ist, steht `regionGewaehlt`
 * auf der Vorbelegung false. Ohne `profilGeladen` blitzte die Frage deshalb
 * bei jedem Aufruf auf, auch bei allen, die längst geantwortet haben.
 */
export function zeigeGebietsFrage({
  angemeldet,
  regionGewaehlt,
  erfassteGebiete,
  weggeklickt,
  profilGeladen,
}: {
  angemeldet: boolean;
  /** Steht im Profil bereits ein Gebiet? Dann nie wieder fragen. */
  regionGewaehlt: boolean;
  erfassteGebiete: readonly GebietKey[];
  weggeklickt: boolean;
  /** Steht der gespeicherte Profilstand fest (s. AppChrome)? */
  profilGeladen: boolean;
}): boolean {
  if (!angemeldet) return false;
  if (!profilGeladen) return false;
  if (regionGewaehlt) return false;
  if (weggeklickt) return false;
  return erfassteGebiete.length >= 2;
}

/**
 * Die anzubietenden Antworten, in der Reihenfolge der Reiter.
 *
 * Nur erfasste Gebiete: ein geplantes als Antwort anzubieten hieße, jemanden
 * auf eine leere App zu schicken.
 */
export function gebietsFrageOptionen(
  erfassteGebiete: readonly GebietKey[]
): GebietsFrageOption[] {
  return GEBIETE.filter((k) => erfassteGebiete.includes(k)).map((key) => ({
    key,
    label: GEBIETS_LABEL[key],
  }));
}
