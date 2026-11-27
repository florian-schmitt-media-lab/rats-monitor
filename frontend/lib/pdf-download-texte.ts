// Beschriftung und Statuszeile der beiden PDF-Download-Knöpfe.
//
// Eigenes Modul, weil es reine Textlogik ist: welcher Satz bei welchem Zustand
// auf dem Knopf steht, entscheidet sich hier und wird hier getestet, nicht in
// der Komponente.

/** Was der Knopf gerade tut. `ersatz` = das Original kam, die Markierungen nicht. */
export type DownloadZustand = "idle" | "loading" | "error" | "ersatz";

/** Welcher der beiden Knöpfe: die Originaldatei oder die markierte Fassung. */
export type DownloadModus = "original" | "markiert";

/** "text" = Icon + Beschriftung, "icon" = nur Icon (enge Inline-Leiste). */
export type DownloadVariante = "text" | "icon";

const GRUND: Record<DownloadModus, string> = {
  original: "PDF speichern",
  markiert: "Mit Markierungen speichern",
};

const LAEUFT: Record<DownloadModus, string> = {
  original: "PDF wird vorbereitet …",
  markiert: "Markierungen werden eingezeichnet …",
};

const FEHLER = "Download fehlgeschlagen";
const ERSATZ = "Markierungen nicht möglich – Original gespeichert";

/**
 * Beschriftung des Knopfes (nur `variant="text"`).
 *
 * Der Ladehinweis erscheint erst, wenn der Download spürbar dauert (`langsam`),
 * sonst flackerte die Beschriftung bei jedem schnellen Klick kurz auf.
 */
export function downloadLabel(
  modus: DownloadModus,
  zustand: DownloadZustand,
  langsam: boolean
): string {
  return zustand === "loading" && langsam ? LAEUFT[modus] : GRUND[modus];
}

/**
 * Text der aria-live-Statuszeile neben dem Knopf.
 *
 * Der Ladehinweis steht hier nur in der Icon-Variante — in der Text-Variante
 * trägt ihn schon die Beschriftung selbst, doppelt wäre er nur Lärm.
 */
export function downloadStatus(
  zustand: DownloadZustand,
  langsam: boolean,
  variante: DownloadVariante,
  modus: DownloadModus
): string {
  if (zustand === "error") return FEHLER;
  if (zustand === "ersatz") return ERSATZ;
  if (zustand === "loading" && langsam && variante === "icon") return LAEUFT[modus];
  return "";
}
