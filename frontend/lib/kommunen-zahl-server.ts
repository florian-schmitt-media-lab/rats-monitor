// Die Kommunen-Zahl für Seiten, die den Index sonst nicht anfassen würden.
//
// Der Explorer rechnet sie ohnehin im Browser aus seinem (personalisierten)
// Datensatz — er braucht das hier nicht. Die Anmeldeseite und „Meine Themen"
// haben den Index dagegen gar nicht zur Hand und trugen deshalb bis 2026-08-13
// ein hartkodiertes „28" im Text: den Stand der Portale von damals, still
// falsch geworden und bei der nächsten Kommune wieder falsch.
//
// Warum eine eigene, gecachte ZAHL und nicht einfach `getExplorerData()` an
// beiden Stellen:
//   * `data/explorer.json` ist ~6 MB. Der Loader hält ihn zwar modul-lokal
//     (TTL 300 s), aber sein Cache lebt pro Instanz — die Anmeldeseite ist
//     ausgerechnet die Seite, die eine kalte Instanz als Erstes sieht.
//   * Die Zahl ändert sich vielleicht einmal im Jahr. Ein eigener, langer TTL
//     bedeutet: höchstens EIN Index-Durchlauf pro Instanz und Stunde, und in
//     der Praxis nicht einmal der, weil eine warme Instanz den Index schon
//     hält.
//
// Die Entscheidung selbst (inkl. „lieber die alte Zahl als gar keine") liegt
// rein und getestet in lib/kommunen-zahl.ts; hier steht nur Laden und Cachen —
// dieselbe Trennung wie gebiet-daten ↔ gebiet-daten-server.

import { getExplorerData } from "@/lib/explorer-data";
import { kommunenZahlAus, zaehlePortale } from "@/lib/kommunen-zahl";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

/** Eine Stunde. Die Zahl wächst mit dem Bestand, aber nicht im Minutentakt. */
const TTL_MS = 60 * 60 * 1000;

let cache: { kommunen: number; portale: number | null; ablauf: number } | null = null;

async function laden(): Promise<typeof cache> {
  const jetzt = Date.now();
  if (cache && jetzt < cache.ablauf) return cache;

  let bestand = null;
  try {
    bestand = await getExplorerData();
  } catch (err) {
    // Silent Fallback -> reporten (frontend/CLAUDE.md). Die Anmeldeseite ist
    // die einzige Seite, die man ohne Konto sieht; sie darf an einer
    // Schmuckzahl nicht scheitern.
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "kommunen-zahl" },
    });
  }

  const kommunen = kommunenZahlAus(bestand, cache?.kommunen ?? null);
  const portale =
    bestand !== null && bestand.length > 0 ? zaehlePortale(bestand) : (cache?.portale ?? null);
  if (kommunen !== null) cache = { kommunen, portale, ablauf: jetzt + TTL_MS };
  return cache;
}

/**
 * Wie viele Kommunen der Bestand umfasst — `null`, wenn das gerade nicht
 * feststellbar ist (dann formuliert die Seite ohne Zahl, statt zu raten).
 */
export async function kommunenZahl(): Promise<number | null> {
  return (await laden())?.kommunen ?? null;
}

/** Wie viele Portale der Bestand umfasst (Nenner der Nutzungs-Statistik). */
export async function portaleZahl(): Promise<number | null> {
  return (await laden())?.portale ?? null;
}

/** Leert den Cache dieser Instanz (Webhook `/api/revalidate` nach einem Lauf). */
export function bustKommunenZahl(): void {
  cache = null;
}
