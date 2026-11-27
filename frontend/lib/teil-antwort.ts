import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { groessenBefund } from "./teil-antwort-grenze";

// Antwort eines zerlegten Explorer-Endpunkts, mit Groessenwache.
//
// Ein zu grosser Teil scheitert nicht beim Build, sondern erst bei
// "Deploying outputs" — und dann blockiert er jeden weiteren Deploy (so am
// 2026-09-16 und 2026-09-23). Die Wache meldet sich vorher: beim Vorrendern im
// Build und bei jeder Revalidierung, einmal je Instanz und Teil, damit keine
// Mail im Fuenf-Minuten-Takt daraus wird.
const gemeldet = new Set<string>();

export async function antwortMitGroessenwache(
  body: unknown,
  ctx: { route: string; teil: number },
): Promise<Response> {
  const json = JSON.stringify(body);
  const befund = groessenBefund(Buffer.byteLength(json, "utf8"));
  if (befund.zuGross) {
    const schluessel = `${ctx.route}/${ctx.teil}`;
    console.warn(
      `[teil-antwort] ${schluessel}: ${(befund.bytes / 1048576).toFixed(2)} MiB ` +
        `(${Math.round(befund.anteilVonGrenze * 100)} % der Vercel-Grenze)`,
    );
    if (!gemeldet.has(schluessel)) {
      gemeldet.add(schluessel);
      await reportServerError(
        new Error(`${schluessel} naehert sich der Vercel-Grenze fuer vorgerenderte Antworten`),
        {
          source: "server-manual",
          url: `/api/${schluessel}`,
          custom_context: {
            ...ctx,
            bytes: befund.bytes,
            anteilVonGrenze: befund.anteilVonGrenze,
            abhilfe: "Teilezahl erhoehen (AKTUELL_TEILE / ARCHIV_TEILE)",
            hinweis: "einmalig je Instanz gemeldet",
          },
        },
      );
    }
  }
  return new Response(json, { headers: { "content-type": "application/json" } });
}
