import { NextRequest } from "next/server";
import { getPersonIndex } from "@/lib/personen-data";
import { getGremienData } from "@/lib/gremien-data";
import { getPersonenJournal, getRaete } from "@/lib/mandatstraeger-data";
import { portalNamen } from "@/lib/portal-namen-server";
import { teilFuerGebiet } from "@/lib/mandatstraeger";
import { GEBIETE, istGebietKey } from "@/lib/regionen";
import { antwortMitGroessenwache } from "@/lib/teil-antwort";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Das Teil der Mandatsträger-Seite für ein Gebiet (lib/mandatstraeger): Zeilen,
// Gremien, Räte und Veränderungen in EINER statischen Antwort. Bis Oktober 2026
// ging stattdessen der ganze Personen-Index (3 MB, alle Gebiete) als Prop an
// jeden Besucher von /personen.
//
// Cache-Semantik wie /api/explorer-aktuell: `force-static` + `revalidate`,
// nur die vorgerenderten Gebiete existieren. Kein eigenes Login-Gate:
// `proxy.ts` deckt `/api/*` ab.
export const dynamic = "force-static";
export const revalidate = 300;
export const dynamicParams = false;

export function generateStaticParams() {
  return GEBIETE.map((gebiet) => ({ gebiet }));
}

export async function GET(request: NextRequest, { params }: { params: Promise<{ gebiet: string }> }) {
  try {
    const { gebiet } = await params;
    if (!istGebietKey(gebiet)) throw new Error(`mandatstraeger: unbekanntes Gebiet ${gebiet}`);
    const [index, gremien, namen, raete, journal] = await Promise.all([
      getPersonIndex(),
      getGremienData(),
      portalNamen(),
      getRaete(),
      getPersonenJournal(),
    ]);
    // Ohne Personen-Index gäbe es eine leere Liste, die sich wie ein Ergebnis
    // liest. Werfen lässt den letzten guten Stand im ISR-Cache stehen.
    if (!index.length) throw new Error("mandatstraeger: Personen-Index leer");
    const teil = teilFuerGebiet({ index, gremien, portalNamen: namen, raete, journal }, gebiet, new Date());
    return await antwortMitGroessenwache(teil, { route: `mandatstraeger/${gebiet}`, teil: 0 });
  } catch (err) {
    // Melden UND werfen (wie explorer-aktuell): eine zurückgegebene 500 würde
    // Next für das ganze ISR-Fenster cachen.
    apiServerError(err, request, { route: "mandatstraeger/[gebiet]" });
    throw err;
  }
}
