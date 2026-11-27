// Schreibvorgänge je Abo nacheinander statt gleichzeitig.
//
// Die Einstellungen eines Gremien-Abos speichern jede Änderung sofort, und
// jede Anfrage trägt die vollständige Liste (Auslöser, Empfänger). Laufen zwei
// schnelle Klicks parallel, kann die ältere Anfrage zuletzt ankommen und eine
// eben entfernte Adresse wieder eintragen. In einer Reihe je Abo kommen sie in
// Klick-Reihenfolge an, und die letzte Antwort ist die des letzten Klicks.
// Verschiedene Abos laufen weiter parallel; ein Fehler hält die Reihe nicht an.

export type SchreibReihe = <T>(schluessel: string, aufgabe: () => Promise<T>) => Promise<T>;

export function schreibReihe(): SchreibReihe {
  const letzte = new Map<string, Promise<unknown>>();
  return <T>(schluessel: string, aufgabe: () => Promise<T>): Promise<T> => {
    const davor = letzte.get(schluessel) ?? Promise.resolve();
    const lauf = davor.catch(() => undefined).then(aufgabe);
    letzte.set(schluessel, lauf);
    void lauf.catch(() => undefined).then(() => {
      if (letzte.get(schluessel) === lauf) letzte.delete(schluessel);
    });
    return lauf;
  };
}
