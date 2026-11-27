// Anzeige-Formatierung von Datumsangaben: ISO ("2022-11-08") -> deutsch
// ("08.11.2022"). Reiner String-Umbau ohne Date-Objekt/Timezone-Logik,
// damit die Umwandlung timezone-sicher und mit Vitest trivial testbar ist.
// Interne Werte (URL-Params, <input type="date">, Sortier-Keys) bleiben ISO —
// diese Funktion ist NUR fuer die Anzeige gedacht.

export function formatDatum(value: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ]|$)/.exec(value ?? "");
  if (!m) return value ?? "";
  return `${m[3]}.${m[2]}.${m[1]}`;
}

/**
 * Ein Zeitpunkt als deutsches Datum in der Zeitzone der Redaktion.
 *
 * Getrennt von `formatDatum`, weil hier genau das passiert, was dort bewusst
 * vermieden wird: Zeitzonen-Rechnung. Sie ist an zwei Stellen unvermeidbar —
 * beim „Stand"-Datum im Explorer-Kopf und auf der Heute-Ansicht.
 *
 * **Der Grund für die eigene Funktion ist ISR.** Seit `/explorer` vorgerendert
 * und aus dem Seiten-Cache ausgeliefert wird, entsteht der Server-Wert einmal
 * beim Vorrendern und friert dort ein: Wer morgens als Erster kommt, bekäme
 * (stale-while-revalidate) das Datum des Vortags zu sehen. Deshalb rechnet die
 * Anzeige nach dem Mount im Browser nach; der Server-Wert ist nur noch der
 * Startwert bis zur Hydration. Beide Seiten nutzen dieselbe Funktion, damit sie
 * nicht auseinanderlaufen können.
 */
export function datumInBerlin(zeitpunkt: Date): string {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "Europe/Berlin",
  }).format(zeitpunkt);
}


/**
 * Dasselbe Berliner Kalenderdatum, aber in ISO-Form ("2026-08-24").
 *
 * Gebraucht für Vergleiche gegen `beratungen[].sitzungsdatum` (liegt genau so
 * vor): ISO-Datumsstrings sortieren lexikografisch, ein `Date`-Vergleich wäre
 * hier also nur Umweg und Zeitzonen-Falle. `sv-SE` ist der kürzeste Weg zur
 * ISO-Form über `Intl` — die Zeitzone macht die eigentliche Arbeit.
 *
 * Die ISR-Warnung von `datumInBerlin` gilt unverändert: auf einer
 * vorgerenderten Seite ist der Server-Wert nur der Startwert, der Client zieht
 * ihn nach dem Mount nach.
 */
export function isoDatumInBerlin(zeitpunkt: Date): string {
  return new Intl.DateTimeFormat("sv-SE", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: "Europe/Berlin",
  }).format(zeitpunkt);
}
