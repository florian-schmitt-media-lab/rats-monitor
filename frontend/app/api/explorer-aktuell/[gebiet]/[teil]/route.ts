import { NextRequest } from "next/server";
import { PUBLIC_BASE } from "@/lib/explorer-data";
import {
  getExplorerAktuell,
  getExplorerArchiv,
  getSitzungenAktuell,
} from "@/lib/explorer-split-data";
import { manifestImGebiet, type ArchivInfo } from "@/lib/explorer-archiv";
import type { Vorlage } from "@/lib/explorer-data";
import { getGremienData } from "@/lib/gremien-data";
import { getOcrDocs } from "@/lib/ocr-data";
import { getSummaries } from "@/lib/summaries-data";
import { getEntitiesByDoc } from "@/lib/entities-data";
import { getPersonIndex } from "@/lib/personen-data";
import { getBeschlussStatus } from "@/lib/beschluss-status-data";
import { reichereAn } from "@/lib/explorer-anreicherung";
import {
  AKTUELL_TEILE,
  gebietsTeil,
  gebietsTeilParameter,
  type AktuellTeil,
} from "@/lib/explorer-teile";
import { istGebietKey, type GebietKey } from "@/lib/regionen";
import { antwortMitGroessenwache } from "@/lib/teil-antwort";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Der Explorer-Bestand (Aktuell-Fenster) eines Gebiets, zerlegt in
// AKTUELL_TEILE statische Antworten je Gebiet. Jeder Besucher laedt nur sein
// Gebiet (Warum: lib/explorer-teile.gebietsTeil) — für das größte
// Gebiet am 2026-09-23 gut ein Viertel des Gesamtbestands. Bis 2026-09-23 trug `/explorer` all das als Props im
// vorgerenderten HTML — 18,52 MiB bei 19,07 MiB Vercel-Grenze. Jetzt ist die
// Seite eine Huelle, und `app/explorer/explorer-laden.tsx` holt die Teile
// parallel (Zuordnung und Zusammenfuehrung: lib/explorer-teile.ts).
//
// Jeder Teil traegt von JEDER schweren Angabe seinen Anteil am Gebiet:
// Vorlagen samt Anreicherung und Sitzungen (je Id), Beschluss-Status (je
// Vorlagen-Id), Gremien (je Kommunen-Slug), OCR-URLs (je URL). Die Metadaten (Schnitt,
// Archiv-Manifest, Beschluss-Arten) stehen in jedem Teil — so kann es keine
// zweite Quelle geben, die mit den Teilen um einen Stand auseinanderliegt.
//
// Cache-Semantik wie beim Archiv-Endpunkt: `force-static` + `revalidate`
// (Literal, Next liest es statisch), nur die vorgerenderten Teile existieren.
// Die Loader muessen dafuer nackt `fetch`en (loader-statisch.test.ts).
// Kein eigenes Login-Gate: `proxy.ts` deckt `/api/*` ab.
export const dynamic = "force-static";
export const revalidate = 300;
export const dynamicParams = false;

export function generateStaticParams() {
  return gebietsTeilParameter(AKTUELL_TEILE);
}

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ gebiet: string; teil: string }> },
) {
  try {
    const p = await params;
    const teil = Number(p.teil);
    // dynamicParams = false laesst nur die vorgerenderten Paare durch; die
    // Pruefung hier gibt TypeScript den Schluessel.
    if (!istGebietKey(p.gebiet)) throw new Error(`explorer-aktuell: unbekanntes Gebiet ${p.gebiet}`);
    const gebiet = p.gebiet;
    const [data, sitzungen, gremien, ocrUrls, summaries, entitiesByDoc, personIndex,
           beschluss] =
      await Promise.all([
        getExplorerAktuell(),
        getSitzungenAktuell(),
        getGremienData(),
        getOcrDocs(),
        getSummaries(),
        getEntitiesByDoc(),
        getPersonIndex(),
        getBeschlussStatus(),
      ]);
    const anteil = gebietsTeil(
      {
        vorlagen: data.records,
        sitzungen: sitzungen.records,
        gremien,
        beschlussStatus: beschluss.status,
        ocrUrls,
      },
      gebiet,
      teil,
      AKTUELL_TEILE,
      PUBLIC_BASE,
    );
    const angereichert = reichereAn(anteil.vorlagen, {
      summaries,
      personIndex,
      entitiesByDoc,
      publicBase: PUBLIC_BASE,
    });
    const archiv = await archivManifest(data.archiv, gebiet);
    const body: AktuellTeil = {
      v: 1,
      gebiet,
      teil,
      teile: AKTUELL_TEILE,
      meta: { schnitt: data.schnitt, archiv, beschlussArten: beschluss.arten },
      vorlagen: angereichert.vorlagen,
      sitzungen: anteil.sitzungen,
      summarySegments: angereichert.summarySegments,
      entityChips: angereichert.entityChips,
      beschlussStatus: anteil.beschlussStatus,
      gremien: anteil.gremien,
      ocrUrls: anteil.ocrUrls,
    };
    return await antwortMitGroessenwache(body, {
      route: `explorer-aktuell/${gebiet}`,
      teil,
    });
  } catch (err) {
    // Melden UND werfen: eine zurueckgegebene 500 wuerde Next als diesen Teil
    // fuer das ganze ISR-Fenster cachen, und jeder Explorer zeigte den Fehler.
    // Ein Wurf laesst den letzten guten Stand stehen — und laesst den Build
    // scheitern, statt einen kaputten Teil auszuliefern.
    apiServerError(err, request, { route: "explorer-aktuell/[gebiet]/[teil]" });
    throw err;
  }
}

/**
 * Das Archiv-Manifest dieses Gebiets (lib/explorer-archiv.manifestImGebiet):
 * Anzahl und Monatsspanne der eigenen Archiv-Vorlagen statt der aller Gebiete.
 *
 * Laesst sich das Archiv nicht lesen, bleibt das Manifest der Pipeline stehen
 * — die bisherige Gesamtzahl. Ein Wurf hier liesse den Aktuell-Bestand im
 * ISR-Cache einfrieren, nur weil eine Knopfbeschriftung nicht stimmt. Der
 * Archiv-Loader hat den Fehler dann schon gemeldet (explorer-split-data.
 * archivTeil), und das Archiv selbst scheitert beim Laden sichtbar.
 */
async function archivManifest(manifest: ArchivInfo[], gebiet: GebietKey): Promise<ArchivInfo[]> {
  if (manifest.length === 0) return [];
  let archiv: Vorlage[];
  try {
    archiv = await getExplorerArchiv();
  } catch {
    // Gemeldet hat der Archiv-Loader (s. oben); hier nur der Rueckfall.
    return manifest;
  }
  const imGebiet = gebietsTeil(
    { vorlagen: archiv, sitzungen: [], gremien: {}, beschlussStatus: {}, ocrUrls: [] },
    gebiet,
    0,
    1,
    PUBLIC_BASE,
  );
  return manifestImGebiet(manifest, imGebiet.vorlagen, archiv.length);
}
