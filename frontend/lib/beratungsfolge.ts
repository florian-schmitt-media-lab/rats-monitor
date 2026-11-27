import type { Beratung } from "./explorer-data";

/**
 * Bringt die Beratungsfolge in die zeitliche Reihenfolge — und hält dabei den
 * Platz jeder Station frei, für die die Quelle keinen Termin nennt.
 *
 * Warum überhaupt sortieren: OParl liefert `consultation[]` ohne jede Ordnung
 * (das Objekt kennt kein Reihenfolge-Feld). Solange kein Termin angezeigt wurde,
 * fiel das niemandem auf; seit die Termine dastehen, stand im Explorer der Rat
 * vom 19.05. über dem Ausschuss vom 07.05., obwohl er danach tagte.
 *
 * **Warum nicht einfach alles nach Datum sortieren.** Bei den HTML-Quellen
 * (Session, ALLRIS, regisafe) IST die Tabellenreihenfolge die echte
 * Beratungsfolge. Eine noch nicht terminierte Station hat dort ihren Platz in
 * der Kette — ans Ende sortiert wäre sie schlechter aufgehoben als da, wo die
 * Quelle sie nennt.
 *
 * **Warum die frühere Alles-oder-nichts-Regel weg musste.** Fehlte irgendwo ein
 * Termin, blieb die Liste komplett unangetastet. Das traf fast die Hälfte der
 * Vorlagen mit mehr als einer Station, und fast alle davon aus OParl, also
 * ausgerechnet bei der Quelle, deren Reihenfolge nichts wert ist.
 * Ursache dort: der nichtöffentliche Verwaltungsausschuss bekommt strukturell
 * nie einen Termin (der Großteil der leeren Stationen). Die Schutzregel
 * für die HTML-Quellen schaltete die Sortierung also genau dort ab, wo sie
 * gebraucht wurde.
 *
 * **Die Regel jetzt:** die datierten Stationen werden untereinander chronologisch
 * sortiert und füllen die Plätze, auf denen datierte Stationen standen; jede
 * Station ohne Termin behält ihren Platz aus der Quelle. Für eine saubere
 * HTML-Tabelle ist das ein No-Op, für OParl richtet es die Kette, und erfunden
 * wird kein Datum.
 *
 * **Seit dem 17.09.2026 kommt die OParl-Kette vorsortiert an.** Wo die Station
 * ohne Termin hingehört, entscheidet die Beratungsart, und diese Regel liegt in
 * Python am Index-Choke-Point (`s3index._beratungen_for_index` ->
 * `beratungsfolge.ordne_ohne_quellordnung`) — sie braucht das Wissen, aus
 * welcher Quelle der Datensatz stammt, und das steht im Sidecar, nicht hier.
 * Diese Funktion ist auf solchen Ketten ein Fixpunkt und bleibt als Netz für
 * Alt-Indexe stehen (Testfall "lässt eine von Python geordnete Kette
 * unverändert").
 */
export function sortiereBeratungen(beratungen: Beratung[]): Beratung[] {
  if (beratungen.length < 2) return beratungen;
  const datiert = beratungen.filter((b) => b.sitzungsdatum);
  // Unter zwei Terminen gibt es nichts zu ordnen — dann bleibt die Quelle das
  // Beste, was wir haben.
  if (datiert.length < 2) return beratungen;
  // ISO-Datum -> lexikografisch = chronologisch. Array.sort ist stabil, gleiche
  // Termine behalten also die Reihenfolge der Quelle.
  const sortiert = [...datiert].sort((a, b) =>
    (a.sitzungsdatum as string).localeCompare(b.sitzungsdatum as string),
  );
  let naechste = 0;
  return beratungen.map((b) => (b.sitzungsdatum ? sortiert[naechste++] : b));
}
