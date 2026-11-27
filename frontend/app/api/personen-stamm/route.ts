import { NextRequest } from "next/server";
import { getPersonIndex } from "@/lib/personen-data";
import { idsAusQuery, stammAusIndex } from "@/lib/personen-stamm";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Foto, Fraktion und Kommune zu den beobachteten Personen der Seitenspalte.
//
// WARUM eine Route und keine Props: Die Abos holt der Browser direkt beim
// Abo-Dienst (`GET /abos`), erst danach steht fest, WELCHE Personen die Karte
// zeigt — die Server-Component von `/` weiss das beim Rendern nicht. Und
// `personen-index.json` (1.668 Einträge) an jeden Client zu schicken, nur damit
// vier Zeilen ein Bild bekommen, wäre dieselbe Verschwendung wie beim
// 6-MB-Vorlagen-Index. Also fragt der Client nach genau seinen Ids; der Index
// bleibt im serverseitigen TTL-Cache von `lib/personen-data.ts` liegen.
//
// Kein eigenes Login-Gate: `proxy.ts` ist der einzige Zugangs-Prüfort und deckt
// `/api/*` bereits ab (401-JSON ohne Session).
export async function GET(request: NextRequest) {
  try {
    const ids = idsAusQuery(request.nextUrl.searchParams.get("ids"));
    // Ohne Ids gar nicht erst in den Index greifen: der leere Fall ist der
    // Normalfall für jemanden, der niemanden beobachtet.
    if (ids.length === 0) return Response.json({});
    return Response.json(stammAusIndex(await getPersonIndex(), ids));
  } catch (err) {
    return apiServerError(err, request, { route: "personen-stamm" });
  }
}
