// Highlight-Varianten eines Suchbegriffs vom Such-Service holen.
//
// Wozu: Der FTS-Index normalisiert Begriffe (Bindestriche, Fugen,
// Zusammenschreibung) — "Lok-viertel" findet auch "Lokviertel" und
// "Lok viertel". Der PDF-Viewer markiert aber nur, was er woertlich sucht.
// Ohne die Varianten faende der Nutzer im Treffer-PDF also kein einziges
// Highlight, obwohl die Suche zu Recht angeschlagen hat. `/terms` liefert
// genau die Schreibweisen, nach denen serverseitig gesucht wurde.
//
// Das Highlighting ist Komfort, kein Kern: schlaegt der Abruf fehl, wird mit
// dem Roh-Begriff markiert (Fallback `[q]`) statt gar nicht. Deshalb wirft
// diese Funktion NIE — der Aufrufer braucht keinen catch.

import { reportError } from "./error-reporting/reporter";
import { isTransientNetworkError } from "./error-reporting/filter-noise";
import { SEARCH_URL } from "./search-url";

// Harte Obergrenze fuer den Abruf. Der Viewer wartet auf die Varianten, bevor
// er markiert; laenger als 2 s duerfen die Highlights nicht auf sich warten
// lassen — dann lieber sofort mit dem Roh-Begriff markieren.
const TIMEOUT_MS = 2000;

/**
 * Holt die Highlight-Varianten zu `q` vom Such-Service.
 *
 * @returns Die Varianten (mindestens `[q]`); `[]` nur bei leerem `q`.
 *          Wirft nie — Fehler landen im Error-Reporting, nicht beim Aufrufer.
 */
export async function fetchHighlightTerms(q: string): Promise<string[]> {
  const term = q.trim();
  if (!term) return [];

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(
      `${SEARCH_URL}/terms?q=${encodeURIComponent(term)}`,
      { cache: "no-store", signal: ctrl.signal },
    );
    if (!res.ok) throw new Error(`Highlight-Terme HTTP ${res.status}`);
    const data: unknown = await res.json();
    const terms = (data as { terms?: unknown } | null)?.terms;
    if (!Array.isArray(terms) || terms.some((t) => typeof t !== "string")) {
      throw new Error("Highlight-Terme: unerwartete Antwort des Such-Service");
    }
    const clean = (terms as string[]).filter((t) => t.trim());
    // Eine leere Varianten-Liste waere kein Fehler des Service, aber fuer den
    // Viewer wertlos -> auf den Roh-Begriff zurueckfallen statt nichts zu
    // markieren.
    return clean.length ? clean : [term];
  } catch (err) {
    // Der eigene Timeout wirft einen AbortError — das ist der eingebaute
    // Fallback, kein Bug, und wird von isTransientNetworkError (Name-Check)
    // mit abgedeckt. Ebenso echte Netzabbrueche. Ein HTTP-Status-Fehler oder
    // eine kaputte/unerwartete Antwort matcht bewusst NICHT und bleibt
    // meldepflichtig: das waere ein echter Defekt des Such-Service.
    if (!isTransientNetworkError(err)) {
      reportError(err, { action: "highlight-terms", q: term });
    }
    return [term];
  } finally {
    clearTimeout(timer);
  }
}
