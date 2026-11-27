// Was „Heute" braucht, seit die Seite ISR ist (2026-09-24).
//
// Vorher war „/" still dynamisch (die Seite las `searchParams`) und rechnete
// bei jedem Aufruf frisch. Jetzt kommt sie aus dem CDN, und ihr Stand kann
// älter sein als der Aufruf: Vercel liefert nach Ablauf der Frist erst die
// alte Fassung aus und rendert im Hintergrund neu. Der erste Besucher am
// Morgen sähe sonst den Feed vom Vorabend und das Datum von gestern — auf der
// Seite, deren Zweck „was ist neu" ist.

import { isoDatumInBerlin } from "./format-date";

/**
 * Ab welchem Alter des Server-Stands der Browser einmal nachfragt. Die Seite
 * revalidiert nach 300 s; eine Minute Luft, damit ein normal gealterter Stand
 * keinen Nachzug auslöst.
 */
export const NACHZUG_AB_MS = 6 * 60 * 1000;

/** Der Kalendertag in Berlin — vor dem Mount der des Servers. */
export function heuteImBrowser(heuteServer: string, jetzt: Date | null): string {
  return jetzt ? isoDatumInBerlin(jetzt) : heuteServer;
}

/** Nur Sitzungen ab heute; ein eingefrorener Stand führt sonst die von gestern. */
export function nochAnstehend<T extends { datum: string }>(sitzungen: T[], heute: string): T[] {
  return sitzungen.filter((s) => s.datum >= heute);
}

/** Ist der ausgelieferte Stand so alt, dass der Browser nachfragen soll? */
export function standVeraltet(erzeugt: string, jetzt: Date): boolean {
  const t = Date.parse(erzeugt);
  if (Number.isNaN(t)) return false;
  return jetzt.getTime() - t > NACHZUG_AB_MS;
}

/**
 * Was als gesehener Stand festgehalten wird (lib/besuch.STAND_KEY): der Stand
 * der Seite, nicht die Uhrzeit. Ein Eintrag, den ein eingefrorener Stand noch
 * nicht kannte, muss beim nächsten Besuch als neu gelten (istUngelesen).
 */
export function besuchsStempel(erzeugt: string, jetzt: Date): string {
  const t = Date.parse(erzeugt);
  if (Number.isNaN(t) || t > jetzt.getTime()) return jetzt.toISOString();
  return new Date(t).toISOString();
}
