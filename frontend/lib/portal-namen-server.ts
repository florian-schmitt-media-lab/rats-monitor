// Laden und Cachen der Portal-Namen (slug -> "Bad Essen").
//
// Warum eine eigene, gecachte TABELLE und nicht `getExplorerData()` in der
// Seite: dieselbe Überlegung wie bei der Kommunen-Zahl (lib/kommunen-zahl-
// server.ts). `data/explorer.json` ist ~6 MB, die Namen ändern sich vielleicht
// einmal im Jahr — ein eigener, langer TTL bedeutet höchstens EIN
// Index-Durchlauf pro Instanz und Stunde.
//
// Die Ableitung selbst liegt rein und getestet in lib/portal-namen.ts.

import { getExplorerData } from "@/lib/explorer-data";
import { portalNamenAus, type PortalNamen } from "@/lib/portal-namen";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

/** Eine Stunde — dieselbe Begründung wie bei der Kommunen-Zahl. */
const TTL_MS = 60 * 60 * 1000;

let cache: { wert: PortalNamen; ablauf: number } | null = null;

/**
 * Die Namenstabelle. Lässt sich der Index nicht laden, kommt die letzte
 * bekannte Tabelle zurück und sonst eine leere — die Anzeige zeigt dann den
 * verschönerten Slug, statt einen Namen zu erfinden.
 */
export async function portalNamen(): Promise<PortalNamen> {
  const jetzt = Date.now();
  if (cache && jetzt < cache.ablauf) return cache.wert;

  let bestand = null;
  try {
    bestand = await getExplorerData();
  } catch (err) {
    // Silent Fallback -> reporten (frontend/CLAUDE.md).
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { loader: "portal-namen" },
    });
  }

  const wert = portalNamenAus(bestand);
  if (Object.keys(wert).length === 0) return cache?.wert ?? {};
  cache = { wert, ablauf: jetzt + TTL_MS };
  return wert;
}

/** Leert den Cache dieser Instanz (Webhook `/api/revalidate` nach einem Lauf). */
export function bustPortalNamen(): void {
  cache = null;
}
