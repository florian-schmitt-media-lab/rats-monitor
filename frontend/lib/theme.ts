// Farbschema: eine der zwei Achsen der „Ansicht". Lesen, Anwenden und der
// Abgleich mit dem Konto liegen in lib/darstellung.ts.

export type ThemePref = "auto" | "light" | "dark";

/** localStorage-Schlüssel für die gespeicherte Theme-Präferenz. */
export const THEME_STORAGE_KEY = "ratsmonitor-theme";

/** Reihenfolge/Beschriftung des Segmented-Umschalters. */
export const THEME_OPTIONS: readonly { value: ThemePref; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "light", label: "Hell" },
  { value: "dark", label: "Dunkel" },
];

/** Validiert einen (evtl. aus localStorage gelesenen) Wert zu einer ThemePref. */
export function parseTheme(value: unknown): ThemePref {
  return value === "light" || value === "dark" || value === "auto"
    ? value
    : "auto";
}

/**
 * Übersetzt eine Präferenz in den Wert des `data-theme`-Attributs auf <html>.
 * "auto" -> null: das Attribut wird entfernt, damit die
 * `prefers-color-scheme`-Media-Query wieder greift (System folgt).
 */
export function themeToAttr(pref: ThemePref): "light" | "dark" | null {
  return pref === "auto" ? null : pref;
}
