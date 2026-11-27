// Reiter des Personendossiers (app/components/DossierReiter.tsx).
//
// Die Reiterleiste kennt der Server fast vollständig: Gremien, Vorlagen und
// Quellen stehen mit ihrer Zahl im Profil. Zwei Abschnitte erfahren ihren
// Stand aber erst im Browser: „Seit du beobachtest" gibt es nur mit Abo, und
// die Volltext-Fundstellen kennen ihre Zahl erst nach der Suche. Diese beiden
// MELDEN sich deshalb nachträglich; der Server legt ihren Platz in der
// Reihenfolge fest, damit ein spät eintreffender Reiter nicht hinten anhängt.

export type ReiterInfo = {
  id: string;
  titel: string;
  /** Steht neben dem Titel. `undefined` lässt sie weg (z. B. solange gesucht wird). */
  anzahl?: number;
  /** Verborgen, bis der Abschnitt sich mit Inhalt meldet. */
  verborgen?: boolean;
};

export type ReiterMeldung = Partial<Pick<ReiterInfo, "anzahl" | "verborgen">>;

export function sichtbareReiter(
  reiter: readonly ReiterInfo[],
  meldungen: Readonly<Record<string, ReiterMeldung>>
): ReiterInfo[] {
  return reiter
    .map((r) => {
      const m = meldungen[r.id];
      if (!m) return r;
      // Die Zahl darf auch zu „unbekannt" werden (neue Suche läuft), die
      // Sichtbarkeit nur ausdrücklich — sonst blendete ein bloßes
      // `verborgen: undefined` einen Reiter ohne Inhalt ein.
      return { ...r, anzahl: m.anzahl, verborgen: m.verborgen ?? r.verborgen };
    })
    .filter((r) => !r.verborgen);
}

/** Der gewählte Reiter, oder der erste, wenn es den gewählten nicht (mehr) gibt. */
export function aktiverReiter(sichtbar: readonly ReiterInfo[], gewaehlt: string): string | null {
  if (sichtbar.some((r) => r.id === gewaehlt)) return gewaehlt;
  return sichtbar[0]?.id ?? null;
}

/** Tastaturbedienung der Reiterleiste nach dem ARIA-Muster „Tabs". */
export function nachbarReiter(ids: readonly string[], aktiv: string, taste: string): string | null {
  const i = ids.indexOf(aktiv);
  const n = ids.length;
  if (n === 0) return null;
  switch (taste) {
    case "ArrowRight":
      return ids[(i + 1) % n];
    case "ArrowLeft":
      return ids[(i - 1 + n) % n];
    case "Home":
      return ids[0];
    case "End":
      return ids[n - 1];
    default:
      return null;
  }
}

/**
 * Klebt die Leiste gerade? Dann liegt der Anfang des Reiterbereichs über ihr,
 * und ein Reiterwechsel muss an den Anfang des neuen Inhalts springen — sonst
 * landet man mitten in einer fremden Liste. Steht die Leiste noch an ihrem
 * Platz, bleibt die Seite ruhig.
 */
export function mussHochscrollen(bereichOben: number, leisteOben: number): boolean {
  return leisteOben - bereichOben >= 1;
}
