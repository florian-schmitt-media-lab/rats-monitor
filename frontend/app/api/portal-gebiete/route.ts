import { NextRequest } from "next/server";
import { portalNamen } from "@/lib/portal-namen-server";
import { portalGebiete } from "@/lib/link-gebiet";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Slug -> Gebiet aller Portale, für geteilte Links OHNE `?gebiet=` (lib/
// link-gebiet). Ein Link wie `/personen?gremium=wilhelmshaven:10101` nennt sein
// Gebiet nur über den Slug, und welches Gebiet ein Slug hat, weiß nur der
// Server (Portal-Namen aus dem Index). Geholt wird nur bei solchen alten Links;
// die Antwort ist ein paar Kilobyte groß.
//
// Statisch mit ISR wie /api/gebiet-daten. Kein eigenes Login-Gate: `proxy.ts`
// deckt `/api/*` ab.
export const dynamic = "force-static";
export const revalidate = 3600;

export async function GET(request: NextRequest) {
  try {
    const tabelle = portalGebiete(await portalNamen());
    // Leer heißt: Index nicht ladbar. Werfen lässt den letzten guten Stand im
    // ISR-Cache stehen, statt eine Stunde lang jeden alten Link zu verlieren.
    if (!Object.keys(tabelle).length) throw new Error("portal-gebiete: keine Portal-Namen");
    return Response.json(tabelle);
  } catch (err) {
    apiServerError(err, request, { route: "portal-gebiete" });
    throw err;
  }
}
