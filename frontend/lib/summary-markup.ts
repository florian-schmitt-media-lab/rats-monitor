// Tag-Echo-Schutz für die Zusammenfassungs-Ausgabe.
//
// Seit die Vorlage als Markup-Sidecar in den Modell-Input geht, trägt dieser
// Input `[fett]…[/fett]` und `[gestrichen]…[/gestrichen]`. Modelle geben
// Eingabe-Markup gern wieder aus; ein durchgerutschtes `[fett]` stünde wörtlich
// in `data/summaries.json` und damit wörtlich auf der Vorlagenseite — der
// Renderer kennt nur `**fett**` (lib/parse-bold.ts) und würde die eckigen
// Klammern unverändert anzeigen.
//
// ACHTUNG — Zwillings-Implementierung: dieselbe Regel steht als
// `pdfmarkup.strip_markup` in Python (Pipeline-Pfad). Bei jeder Änderung hier
// die andere Seite nachziehen, sonst räumt der Nachtlauf auf, was der
// „Erneut erstellen"-Button stehen lässt.
//
// Kein Retry und kein Fehler bei einem Treffer: ein zweiter Modellaufruf kostet
// dasselbe Geld, und der Text ohne Tags ist brauchbar.

const MARKUP_TAG = /\[\/?(?:fett|gestrichen)\]/g;

/** Entfernt die Markup-Tags, lässt den Inhalt dazwischen unangetastet. */
export function stripMarkupTags(text: string): string {
  return (text ?? "").replace(MARKUP_TAG, "");
}
