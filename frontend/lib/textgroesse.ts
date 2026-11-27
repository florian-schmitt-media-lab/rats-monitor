// Textgröße der Oberfläche — die Barrierefreiheits-Einstellung unter „Ansicht".
//
// Technisch ist das KEINE Schriftgröße, sondern der Seiten-Zoom: das Design ist
// durchgehend px-basiert (kein rem), `html { zoom: var(--zoom) }` in
// app/globals.css skaliert deshalb alles gemeinsam — Schrift, Abstände, Knöpfe —
// wie der Browser-Zoom. Eine Stufe setzt nur `data-textgroesse` auf <html>, die
// Faktoren stehen AUSSCHLIESSLICH im CSS (`html[data-textgroesse=…]`); wer im
// Code den aktuellen Faktor braucht, liest `--zoom` aus
// (`aktuellerZoom` in lib/darstellung.ts).
//
// Dieses Modul ist das Spiegelbild von lib/theme.ts; beide Achsen bündelt
// lib/darstellung.ts (Head-Script, Anwenden, Abgleich mit dem Konto).

export type Textgroesse = "kleiner" | "normal" | "gross" | "sehr-gross";

/** localStorage-Schlüssel des Geräte-Spiegels (Flacker-Schutz beim Laden). */
export const TEXTGROESSE_STORAGE_KEY = "ratsmonitor-textgroesse";

/** Reihenfolge/Beschriftung im Menü, von klein nach groß. */
export const TEXTGROESSE_OPTIONS: readonly { value: Textgroesse; label: string }[] = [
  { value: "kleiner", label: "Klein" },
  { value: "normal", label: "Mittel" },
  { value: "gross", label: "Groß" },
  { value: "sehr-gross", label: "Sehr groß" },
];

export function istTextgroesse(value: unknown): value is Textgroesse {
  return TEXTGROESSE_OPTIONS.some((o) => o.value === value);
}

/** Validiert einen (evtl. gespeicherten) Wert; alles Unbekannte ist „Mittel". */
export function parseTextgroesse(value: unknown): Textgroesse {
  return istTextgroesse(value) ? value : "normal";
}

/**
 * Wert des `data-textgroesse`-Attributs. „Mittel" (Wert `normal`) -> null: das Attribut fehlt,
 * und es gilt der Basis-Zoom aus `html { --zoom }` — derselbe Zustand wie ohne
 * JavaScript oder vor diesem Feature.
 */
export function textgroesseToAttr(t: Textgroesse): Exclude<Textgroesse, "normal"> | null {
  return t === "normal" ? null : t;
}
