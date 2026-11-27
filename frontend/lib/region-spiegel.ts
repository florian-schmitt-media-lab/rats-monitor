// Das Gebiet des Nutzers, auf dem Gerät gespiegelt — damit der Explorer seinen
// Bestand laden kann, bevor das Profil da ist.
//
// Seit 2026-09-23 lädt der Explorer nur das Gebiet des Nutzers
// (lib/explorer-teile.gebietsTeil). Welches das ist, steht im Profil
// (`preferences.region`), und das kommt erst nach /api/auth/me und
// /api/preferences — zwei Umläufe, in denen die Leitung sonst brachläge. Der
// Spiegel ist wie der von lib/darstellung.ts nur eine Vorwegnahme: er steuert
// den DOWNLOAD, nie die Anzeige — der Explorer zeigt erst, wenn das Profil
// feststeht (explorer-laden.tsx). Ein falsch vorweggenommenes Gebiet kostet
// also einen zweiten Download, nie eine falsche Anzeige.
//
// Die try/catch fangen eine ERWARTETE Umgebungsbedingung (Safari privat,
// blockierte Site-Daten): ohne Speicher startet der Explorer eben mit der
// Vorbelegung. Deshalb kein reportError — es ist nichts kaputt (Muster
// lib/besuch.ts).

import type { EinfacherSpeicher } from "./besuch";
import { istGebietKey, type GebietKey } from "./regionen";

export const REGION_STORAGE_KEY = "ratsmonitor-region";

// Aufgelöst INNERHALB der try-Blöcke: bei blockierten Site-Daten wirft schon
// der Zugriff auf `window.localStorage`.
const fenster = (): EinfacherSpeicher | null =>
  typeof window === "undefined" ? null : window.localStorage;

/** Das gespiegelte Gebiet, oder `null` ohne (gültigen) Spiegel. */
export function leseGespiegelteRegion(speicher?: EinfacherSpeicher | null): GebietKey | null {
  try {
    const wert = (speicher === undefined ? fenster() : speicher)?.getItem(REGION_STORAGE_KEY);
    return istGebietKey(wert) ? wert : null;
  } catch {
    // Speicher gesperrt: kein Spiegel (s. Kopf).
    return null;
  }
}

export function spiegleRegion(region: GebietKey, speicher?: EinfacherSpeicher | null): void {
  try {
    (speicher === undefined ? fenster() : speicher)?.setItem(REGION_STORAGE_KEY, region);
  } catch {
    // Speicher gesperrt: der nächste Aufruf wartet eben aufs Profil (s. Kopf).
  }
}

/**
 * Welches Gebiet der Explorer laden soll.
 *
 * Steht das Profil fest, sein Gebiet. Vorher meldet die App-Schale nur die
 * Vorbelegung (`STANDARD_GEBIET`); dann gewinnt der Spiegel dieses Geräts —
 * bei einem Nordfriesen sonst erst ein Osnabrücker Download, dann der
 * richtige.
 */
export function ladeGebiet({
  profilGeladen,
  region,
  gespiegelt,
}: {
  profilGeladen: boolean;
  region: GebietKey;
  gespiegelt: GebietKey | null;
}): GebietKey {
  if (profilGeladen) return region;
  return gespiegelt ?? region;
}
