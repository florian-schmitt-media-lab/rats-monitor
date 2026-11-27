import { NextRequest } from "next/server";
import { getExplorerData } from "@/lib/explorer-data";
import { getGremienData } from "@/lib/gremien-data";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { getSitzungsVorschauen } from "@/lib/sitzungs-summaries-data";
import { getBeschlussStatus } from "@/lib/beschluss-status-data";
import { isoDatumInBerlin } from "@/lib/format-date";
import { baueVorlageExtra, idAusQuery } from "@/lib/vorlage-extra";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Anlagen und Beratungsfolge EINER Vorlage, für den Anlagen-Knopf der
// Heute-Ansicht. Deren Feed trägt nur die Anzahl; die Liste samt Gremien,
// Sitzungsterminen und Protokoll-Beleg kommt erst beim Aufklappen und nur für
// diese Vorlage (lib/vorlage-extra.ts). Die Indexe bleiben in den modul-
// lokalen Caches der Loader, dieselben, aus denen /vorlage/… rendert.
//
// Kein eigenes Login-Gate: `proxy.ts` deckt `/api/*` ab (401-JSON ohne
// Session). Dynamisch (jede Id eine eigene Antwort); das Server-„heute" für
// die Kalendertermine ist deshalb immer aktuell.
export async function GET(request: NextRequest) {
  const id = idAusQuery(request.nextUrl.searchParams.get("id"));
  try {
    if (!id) return Response.json({ error: "id fehlt" }, { status: 400 });
    const [vorlagen, gremien, sitzungen, vorschauen, beschluss] = await Promise.all([
      getExplorerData(),
      getGremienData(),
      getSitzungenData(),
      getSitzungsVorschauen(),
      getBeschlussStatus(),
    ]);
    // Leer heißt „nicht geladen", nicht „gibt es nicht" (s. /vorlage/…).
    if (vorlagen.length === 0) throw new Error("explorer.json nicht geladen");
    const vorlage = vorlagen.find((v) => v.id === id);
    if (!vorlage) return Response.json({ error: "unbekannte Vorlage" }, { status: 404 });
    return Response.json(
      baueVorlageExtra({
        vorlage,
        gremienDesPortals: gremien[vorlage.slug] ?? [],
        sitzungen,
        vorschauen,
        beschluss: beschluss.detail[id],
        heuteIso: isoDatumInBerlin(new Date()),
      })
    );
  } catch (err) {
    return apiServerError(err, request, { route: "vorlage-extra", custom_context: { id } });
  }
}
