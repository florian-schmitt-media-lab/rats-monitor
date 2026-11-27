// Warnung, wenn neben einem DATIERTEN Objekt (Sitzung, Beratungsschritt) die
// heutige Besetzung steht, das Objekt aber aus einer Zeit stammt, in der das
// Gremium anders besetzt war.
//
// Gebraucht wird das, sobald der Bestand über eine Kommunalwahl zurückreicht:
// dann stammen ältere Sitzungen aus einer anders besetzten Wahlperiode.
//
// **Warum ein eigenes Modul und nicht `lib/gremien.ts`?** Dort stand die
// Funktion zuerst — und brach damit `scripts/gremien-abdeckung.mjs`, das
// Messwerkzeug für die Gremien-Trefferquote. Es lädt `lib/gremien.ts` per
// `node --experimental-strip-types`, und Nodes ESM-Auflösung kennt keine
// endungslosen TypeScript-Importe: der erste `import` in `gremien.ts` liess
// das Skript mit ERR_MODULE_NOT_FOUND sterben. `gremien.ts` bleibt deshalb
// import-frei; wer dort etwas importiert, nimmt dem Werkzeug die Grundlage,
// und das faellt erst auf, wenn es das naechste Mal gebraucht wird.

import { monatText } from "./erfassungszeitraum";
import { istAufgeloest, type Gremium } from "./gremien";

/**
 * Der Satz sagt genau das, was `besetzung_seit` hergibt (Median der Eintritte,
 * s. `s3gremien._besetzung_seit`) — nicht mehr: liegt das Datum davor, gehörte
 * mindestens die HÄLFTE der heute aufgeführten Mitglieder dem Gremium damals
 * noch nicht an. Fehlt das Feld (Alt-Index, undatierte Quelle) oder das Datum,
 * wird geschwiegen statt geraten; dieselbe Regel wie bei `aktuell` in der
 * Mandatsträgerliste.
 */
export function besetzungHinweis(
  g: Gremium,
  datum: string | null | undefined
): string | null {
  const seit = g.besetzung_seit;
  if (!seit || istAufgeloest(g)) return null;
  const monat = (datum ?? "").slice(0, 7);
  if (!/^\d{4}-\d{2}$/.test(monat) || monat >= seit) return null;
  return (
    "Zu diesem Zeitpunkt war das Gremium anders besetzt: mindestens die " +
    `Hälfte der hier aufgeführten Mitglieder gehörte ihm erst ab ${monatText(seit)} an.`
  );
}
