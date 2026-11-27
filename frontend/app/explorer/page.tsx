import { REVALIDATE } from "@/lib/explorer-data";
import ExplorerLaden from "./explorer-laden";

// Die Seite ist eine leere Huelle: den Bestand holt `ExplorerLaden` im Browser
// aus `/api/explorer-aktuell/[gebiet]/[teil]`.
//
// Bis 2026-09-23 lud diese Datei alle Indexe und gab sie als Props an den
// Explorer — vorgerendert per ISR, also samt Daten im HTML. Das waren zuletzt
// 18,52 MiB, und Vercel weist jede vorgerenderte Antwort ueber 19,07 MiB beim
// Deploy ab. Mit jeder neuen Kommune waere die Seite gewachsen; die Teile
// wachsen jetzt stattdessen, und ihre Zahl ist ein Regler
// (lib/explorer-teile.ts).
//
// Die ISR-Bedingungen (kein `cookies()`, nackte `fetch`-Loader) gelten jetzt
// fuer die Teile-Route, nicht mehr hier.
export default function Page() {
  return <ExplorerLaden revalidateSeconds={REVALIDATE} />;
}
