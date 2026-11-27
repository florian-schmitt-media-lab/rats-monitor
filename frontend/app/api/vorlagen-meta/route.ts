import { NextRequest } from "next/server";
import { getExplorerData } from "@/lib/explorer-data";
import { metaAusIndex, urlsAusBody } from "@/lib/vorlagen-meta";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Vorlagenart und Freigabedatum zu den Treffern einer Volltextsuche.
//
// WARUM eine Route und keine Props. Ein Treffer des Such-Service trägt für
// Vorlagen weder die Art noch ein Datum — die FTS-Tabelle hat diese Spalten
// nicht. Das Personen-Dossier braucht beides (Gruppierung nach Art, Sortierung
// nach Datum), bekommt den Vorlagen-Index aber bewusst nicht: die großen
// Indexe bleiben auf dem Server, eine Detailseite bekommt ihre eigenen Treffer.
// Also fragt der Browser nach genau seinen Treffer-URLs, und der Index bleibt
// im modul-lokalen TTL-Cache von lib/explorer-data liegen. Dasselbe Muster wie
// `personen-stamm`.
//
// Der Explorer nutzt die Route NICHT — er hat den Index ohnehin im Speicher und
// joint dort direkt.
//
// WARUM POST und nicht GET. Die Schlüssel sind volle GCS-URLs (~120 Zeichen);
// hundert davon sprengen eine sinnvolle Query-Länge. Die Antwort ist zudem an
// die mitgeschickte Liste gebunden und damit nichts, was sich zwischenspeichern
// ließe — die Wiederverwendung passiert eine Ebene tiefer, im Index-Cache.
//
// Kein eigenes Login-Gate: `proxy.ts` ist der einzige Zugangs-Prüfort und deckt
// `/api/*` bereits ab.

export async function POST(request: NextRequest) {
  try {
    let body: unknown = null;
    try {
      body = await request.json();
    } catch {
      // Unlesbares JSON ist ein Fehler des Aufrufers, kein Serverfehler — er
      // gehört nicht ins Fehler-Reporting, aber auch nicht verschluckt.
      return Response.json(
        { error: "Body: JSON mit einer urls-Liste erwartet" },
        { status: 400 }
      );
    }

    const gelesen = urlsAusBody(body);
    if ("fehler" in gelesen) {
      return Response.json({ error: gelesen.fehler }, { status: 400 });
    }
    // Ohne URLs gar nicht erst in den Index greifen: eine Person ohne
    // Vorlagen-Treffer ist der Normalfall, nicht die Ausnahme.
    if (gelesen.urls.length === 0) return Response.json({ meta: {} });

    const index = await getExplorerData();
    return Response.json({ meta: metaAusIndex(index, gelesen.urls) });
  } catch (err) {
    return apiServerError(err, request, { route: "vorlagen-meta" });
  }
}
