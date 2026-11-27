// Holt die signierte Such-Kennung und merkt sie sich im Modul-Scope.
//
// **Warum der Umweg über Next.** Die Volltextsuche läuft direkt Browser →
// Cloud Run. Der Dienst steht `--allow-unauthenticated` im Netz; ein nacktes
// Pseudonym im Query-Parameter könnte jeder fälschen. Also stellt
// `/api/nutzung/kennung` (hinter dem Login) eine HMAC-signierte Kennung aus,
// die 24 h gilt und nichts freischaltet, sondern nur eine Zählung beglaubigt.
//
// **Gecacht im Modul-Scope, nicht im localStorage.** Die Kennung ist ein
// Identitäts-Artefakt; sie soll nicht länger leben als der Tab. Ein Reload
// holt sie neu, das kostet einen Request je Sitzung.
//
// **Scheitert still.** 401 (Session abgelaufen), Netzfehler, fehlendes Secret:
// alles endet in `null`, und die Suche läuft ohne Zählung weiter.

let gecacht: { kennung: string; ablauf: number } | null = null;
let laufend: Promise<string | null> | null = null;

/** Sicherheitsabstand, damit eine gerade ablaufende Kennung nicht unterwegs
 *  ungültig wird. */
const PUFFER_MS = 60_000;

export async function holeKennung(): Promise<string | null> {
  if (gecacht && gecacht.ablauf - PUFFER_MS > Date.now()) return gecacht.kennung;
  // In-Flight-Dedup: der Explorer setzt beim Tippen mehrere Suchen kurz
  // hintereinander ab; ohne das liefen dafür mehrere Requests parallel.
  if (laufend) return laufend;

  laufend = (async () => {
    try {
      const res = await fetch("/api/nutzung/kennung", { cache: "no-store" });
      if (!res.ok) return null;
      const body = (await res.json()) as { kennung?: unknown; ablauf?: unknown };
      if (typeof body.kennung !== "string" || !body.kennung) return null;
      const ablauf =
        typeof body.ablauf === "number" && Number.isFinite(body.ablauf)
          ? body.ablauf
          : Date.now() + 60 * 60_000;
      gecacht = { kennung: body.kennung, ablauf };
      return gecacht.kennung;
    } catch {
      // Bewusst still: Telemetrie darf die Suche nie stören, auch nicht mit
      // einer Fehlermeldung in der Konsole des Redakteurs.
      return null;
    } finally {
      laufend = null;
    }
  })();
  return laufend;
}

/** Nur für Tests. */
export function __setzeKennungZurueck(): void {
  gecacht = null;
  laufend = null;
}
