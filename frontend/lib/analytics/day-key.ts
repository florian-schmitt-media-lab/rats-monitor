// Tages-Schlüssel in Europe/Berlin (YYYY-MM-DD). en-CA liefert die ISO-Form
// direkt; die timeZone-Option erledigt Sommer-/Winterzeit korrekt, sodass ein
// Aufruf um 23:30 UTC bereits auf den nächsten Berliner Tag fällt.

export function dayKeyBerlin(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

// Aufsteigende Liste der letzten `count` Berliner Kalendertage (endet heute).
// Die Kalender-Arithmetik läuft über UTC-Mitternacht der Berliner Tagesangabe —
// das ist tz-neutral, weil wir nur mit reinen YYYY-MM-DD-Strings rechnen.
export function berlinDayRange(now: Date, count: number): string[] {
  const today = dayKeyBerlin(now);
  const base = new Date(`${today}T00:00:00Z`);
  const days: string[] = [];
  for (let i = count - 1; i >= 0; i--) {
    const d = new Date(base.getTime() - i * 24 * 60 * 60 * 1000);
    days.push(d.toISOString().slice(0, 10));
  }
  return days;
}
