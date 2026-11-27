// Die Kennfarbe einer Kommune im Kartenkopf. Lag bis zur Vorlagen-Detailseite
// als Konstante in explorer-client.tsx; seit die Karte auch außerhalb des
// Explorers steht, braucht die Farbe einen eigenen Ort.
//
// Nicht jede Kommune hat eine eigene Farbe: die Liste ist gewachsen und
// deckt die häufigsten ab. Alles Übrige bekommt den neutralen Ton, statt sich
// eine Farbe zu teilen und damit zwei Kommunen gleich aussehen zu lassen.

export const CITY_COLORS: Record<string, string> = {
  Melle: "#a8662a",
  Georgsmarienhütte: "#3f5f8f",
  // Bersenbrück erscheint als zwei Chips (stadtFacet): Stadt vs. Samtgemeinde.
  // Verwandter Violett-Ton, aber unterscheidbar; der Alt-Key bleibt als Fallback.
  Bersenbrück: "#8a5a86",
  "Stadt Bersenbrück": "#6d4a8a",
  "Samtgemeinde Bersenbrück": "#8a5a86",
};

/** Neutraler Ton für alles ohne eigene Kennfarbe. */
export const CITY_COLOR_FALLBACK = "#8a8175";

export function cityColor(stadtFacet: string): string {
  return CITY_COLORS[stadtFacet] || CITY_COLOR_FALLBACK;
}
