// Client-Seite der Such-Protokollierung: meldet einen abgesetzten Suchbegriff
// samt Trefferzahl an /api/suchbegriff.
//
// Gemeldet wird ERST NACH dem Ergebnis, nicht beim Absenden — sonst fehlte
// genau die Hälfte, die interessiert: ob die Suche etwas gefunden hat. Eine
// Suche ohne Treffer ist die wertvollste Beobachtung überhaupt (dort fehlt
// entweder ein Dokument oder ein Synonym).
//
// `keepalive`, damit die Meldung auch dann noch rausgeht, wenn der Nutzer
// direkt nach dem Ergebnis wegnavigiert.


type Rufer = (pfad: string, init: RequestInit) => Promise<unknown>;

/** Reiner Kern mit injizierbarem Rufer (deshalb ohne DOM testbar). */
export async function meldeSucheMit(
  rufe: Rufer,
  begriff: string,
  treffer: number
): Promise<void> {
  const sauber = begriff.trim();
  if (!sauber) return;
  try {
    await rufe("/api/suchbegriff", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ begriff: sauber, treffer }),
      keepalive: true,
    });
  } catch {
    // Telemetrie darf die Suche nie stören — auch nicht mit einer
    // Fehlermeldung in der Konsole des Redakteurs.
  }
}

/** Meldet die Suche des laufenden Browsers. */
export function meldeSuche(begriff: string, treffer: number): void {
  void meldeSucheMit((pfad, init) => fetch(pfad, init), begriff, treffer);
}
