// Query-Marker, den der "neuer Tab"-Button setzt, damit die /pdf-Seite weiß,
// dass sie den Tab beim "← Explorer"-Klick schließen darf (statt zu navigieren).
export const NEW_TAB_PARAM = "nt";

export function buildPdfHref(
  src: string,
  q: string,
  opts: { newTab?: boolean; stelle?: string } = {},
): string {
  const term = q.trim();
  const qs = term ? `&q=${encodeURIComponent(term)}` : "";
  const nt = opts.newTab ? `&${NEW_TAB_PARAM}=1` : "";
  // `stelle` trägt das Snippet der Fundstelle mit. Ohne den Zusatz springt der
  // Viewer auf die ERSTE Nennung des Begriffs im Dokument — bei einem Protokoll
  // also fast immer in die Anwesenheitsliste auf Seite 1, obwohl der Nutzer auf
  // ein Zitat von Seite 14 geklickt hat.
  const st = opts.stelle?.trim()
    ? `&stelle=${encodeURIComponent(opts.stelle.trim())}`
    : "";
  return `/pdf?src=${encodeURIComponent(src)}${qs}${nt}${st}`;
}

// Wurde die /pdf-Seite über den "neuer Tab"-Button geöffnet? (siehe NEW_TAB_PARAM)
export function wasOpenedInNewTab(param: string | undefined): boolean {
  return param === "1";
}
