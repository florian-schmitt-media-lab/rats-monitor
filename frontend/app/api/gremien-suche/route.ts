import { NextRequest } from "next/server";
import { getGremienData } from "@/lib/gremien-data";
import { portalNamen } from "@/lib/portal-namen-server";
import { sucheGremien } from "@/lib/gremien-suche";
import { apiServerError } from "@/lib/error-reporting/api-route";

// „Gremium hinzufügen" auf /abos: bis zu 20 Gremien zu einem Suchwort.
//
// WARUM eine Route und keine Props: `gremien.json` geht nicht an jeden
// Besucher der Abos-Seite, und erst die Eingabe sagt, welche Gremien gebraucht
// werden (Muster app/api/personen-stamm). Kein eigenes Login-Gate: `proxy.ts`
// ist der einzige Zugangs-Prüfort und deckt `/api/*` ab.
export async function GET(request: NextRequest) {
  try {
    const q = request.nextUrl.searchParams.get("q") ?? "";
    const slug = request.nextUrl.searchParams.get("slug");
    // Unter zwei Zeichen gar nicht erst in die Indexe greifen.
    if (q.trim().length < 2) return Response.json({ treffer: [] });
    const [index, namen] = await Promise.all([getGremienData(), portalNamen()]);
    return Response.json({ treffer: sucheGremien(index, q, { slug, namen }) });
  } catch (err) {
    return apiServerError(err, request, { route: "gremien-suche" });
  }
}
