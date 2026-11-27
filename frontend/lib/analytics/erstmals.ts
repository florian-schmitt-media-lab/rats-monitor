// „Geöffnet" einmal je Öffnen, nicht je Mount.
//
// Dossier und Ratsansicht der Mandatsträger-Seite montieren neu, sobald die
// Seite zwischen Liste, Dossier und Übersicht umschaltet: wer fünf Mitglieder
// eines Rats nacheinander ansieht und jedes Mal zurückkehrt, öffnet den Rat
// einmal, nicht sechsmal. Gemerkt wird je Kanal nur das zuletzt gemeldete
// Ziel; ein anderes Ziel dazwischen oder ein abgelaufenes Fenster zählt neu.

export const ERSTMALS_FENSTER_MS = 30 * 60_000;

const zuletzt = new Map<string, { schluessel: string; zeit: number }>();

export function erstmals(kanal: string, schluessel: string, jetzt: number = Date.now()): boolean {
  const vorher = zuletzt.get(kanal);
  zuletzt.set(kanal, { schluessel, zeit: jetzt });
  return !(vorher && vorher.schluessel === schluessel && jetzt - vorher.zeit <= ERSTMALS_FENSTER_MS);
}
