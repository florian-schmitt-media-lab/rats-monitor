// Trefferzaehlung fuer den Explorer-Kopf.
//
// Warum eine eigene Funktion: die Kopfzahl zeigte frueher nur die Vorlagen
// (`filtered.length`), waehrend darunter zusaetzlich eine Sitzungs-Sektion mit
// eigener Zahl stand. Bei aktiver Suche sah der Nutzer also "27 angezeigt" und
// zaehlte darunter 38 Karten. Die Kopfzahl ist deshalb IMMER die SUMME beider
// Familien.
//
// Seit der Umstellung auf eine einzige, nach Art gruppierte Trefferliste gilt
// das auch ohne Suchbegriff: eine aktive Doktyp-Pille stellt Sitzungsunterlagen
// zwischen die Vorlagen, und die Kopfzahl muss sie mitzaehlen.
//
// Die fruehere Zeile "27 Vorlagen · 11 Sitzungsunterlagen" unter der Zahl ist
// weg: die Trefferliste gruppiert ohnehin nach Art, die Zweiteilung erklaerte
// dem Nutzer nichts.
//
// Bewusst reine Funktion (kein React), damit die Regel mit Vitest testbar ist.

export type ResultCounts = {
  /** Bereits formatierte Zahl (de-DE, mit Tausenderpunkt). */
  zahl: string;
  /** Beschriftung unter der Zahl: "angezeigt" (Browse) bzw. "Treffer" (Suche). */
  label: string;
};

function fmt(n: number): string {
  return n.toLocaleString("de-DE");
}

export function resultCounts(
  vorlagen: number,
  sitzungen: number,
  sucheAktiv: boolean,
): ResultCounts {
  return {
    zahl: fmt(vorlagen + sitzungen),
    label: sucheAktiv ? "Treffer" : "angezeigt",
  };
}
