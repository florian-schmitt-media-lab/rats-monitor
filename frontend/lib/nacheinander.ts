// Eine Warteschlange für Aufträge, die in der Reihenfolge ihres Auftrags
// ankommen müssen: der nächste startet erst, wenn der vorige fertig ist (auch
// wenn er gescheitert ist).
//
// Anlass ist das Profil-Speichern in AppChrome: die Route liest, mischt und
// schreibt ohne Versionsprüfung (lib/preferences-store). Zwei PUTs kurz
// hintereinander, etwa „Kasten ausblenden" und gleich darauf „Rückgängig",
// könnten sonst in vertauschter Reihenfolge ankommen, und der ältere Stand
// gewänne still.

export function nacheinander(): <T>(auftrag: () => Promise<T>) => Promise<T> {
  let kette: Promise<unknown> = Promise.resolve();
  return <T>(auftrag: () => Promise<T>) => {
    const lauf = kette.then(auftrag, auftrag);
    // Die Kette selbst darf nie abgelehnt sein, sonst übersprängen spätere
    // Aufträge ihr `then`; den Fehler bekommt, wer den Auftrag gestellt hat.
    kette = lauf.catch(() => undefined);
    return lauf;
  };
}

/**
 * Der Profil-Versand auf `nacheinander`: `spaeter` stellt einen Stand hinten
 * an, `jetzt` schickt sofort (beim Verlassen der Seite, mit keepalive).
 *
 * Was noch wartet, liegt in EINEM gesammelten Stand, nicht in den Aufträgen:
 * so nimmt `jetzt` ihn mit, statt dass er mit der Seite verschwindet, und der
 * wartende Auftrag findet danach nichts mehr zu tun. Mehrere wartende Stände
 * verschmelzen, der jüngste Wert je Feld gewinnt.
 */
export function sammelnderVersand<R>(
  senden: (body: Record<string, unknown>, sofort: boolean) => Promise<R>
): {
  spaeter: (body: Record<string, unknown>) => Promise<R | null>;
  jetzt: (body: Record<string, unknown>) => Promise<R> | null;
} {
  const reihe = nacheinander();
  let wartend: Record<string, unknown> | null = null;
  return {
    spaeter(body) {
      wartend = { ...wartend, ...body };
      return reihe(() => {
        const b = wartend;
        wartend = null;
        return b ? senden(b, false) : Promise.resolve(null);
      });
    },
    jetzt(body) {
      const alles = { ...wartend, ...body };
      wartend = null;
      return Object.keys(alles).length > 0 ? senden(alles, true) : null;
    },
  };
}
