import { revalidatePath } from "next/cache";
import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { bustExplorerCache } from "@/lib/explorer-data";
import { bustSitzungenCache } from "@/lib/sitzungen-data";
import { bustSplitCache } from "@/lib/explorer-split-data";
import { AKTUELL_TEILE, gebietsTeilParameter } from "@/lib/explorer-teile";
import { ARCHIV_TEILE } from "@/lib/explorer-archiv";
import { bustKommunenZahl } from "@/lib/kommunen-zahl-server";
import { bustPortalNamen } from "@/lib/portal-namen-server";
import { DETAILSEITEN } from "@/lib/detailseiten";

// On-Demand-Revalidierung: bustet den S3-Index-Cache + die Startseite sofort.
// Gedacht als optionaler Webhook (z.B. vom stuendlichen Lambda nach einem Lauf
// mit neuen Vorlagen), damit Aenderungen nicht erst nach Ablauf des ISR-Fensters
// sichtbar werden. Schutz ueber ?secret=<REVALIDATE_SECRET>.
function handle(req: NextRequest) {
  const secret = req.nextUrl.searchParams.get("secret");
  if (!process.env.REVALIDATE_SECRET || secret !== process.env.REVALIDATE_SECRET) {
    return NextResponse.json({ ok: false, error: "unauthorized" }, { status: 401 });
  }
  try {
    // Der Index liegt jetzt im modul-lokalen In-Memory-Cache (nicht mehr im
    // getaggten Data Cache; das explorer.json sprengt dessen 2-MB-Limit).
    // bustExplorerCache() leert ihn fuer diese Instanz, revalidatePath("/explorer")
    // bricht das ISR-HTML der Seite -> der naechste Request rendert frisch.
    bustExplorerCache();
    // Der Sitzungs-Index (data/sitzungen.json) haengt am selben Scrape-Lauf ->
    // gemeinsam busten, sonst hinkt die Sitzungs-Sektion dem Explorer hinterher.
    bustSitzungenCache();
    // Die abgeleitete Kommunen-Zahl (Anmeldeseite, „Meine Themen") haengt am
    // selben Index und haette sonst ihren eigenen Stunden-TTL abzuwarten.
    bustKommunenZahl();
    // Ebenso die Portal-Namen der Abo-Regel (lib/portal-namen-server.ts) — eine
    // neue Kommune soll nicht eine Stunde lang als roher Slug dastehen.
    bustPortalNamen();
    // Die zeit-geteilten Ableitungen haben einen eigenen Modul-Cache, aus dem
    // die Explorer-Teile lesen — ohne ihn zu leeren, rendern die Teile den
    // alten Stand frisch nach.
    bustSplitCache();
    // Der Explorer-Bestand steht seit 2026-09-23 nicht mehr im HTML von
    // /explorer, sondern in den Teilen je Gebiet (lib/explorer-teile.ts).
    // Jeder Teil ist ein eigener ISR-Eintrag.
    for (const { gebiet, teil } of gebietsTeilParameter(AKTUELL_TEILE)) {
      revalidatePath(`/api/explorer-aktuell/${gebiet}/${teil}`);
    }
    for (const { gebiet, teil } of gebietsTeilParameter(ARCHIV_TEILE)) {
      revalidatePath(`/api/explorer-archiv/${gebiet}/${teil}`);
    }
    revalidatePath("/explorer");
    // Heute („/") ist seit 2026-09-24 ISR (vorher still dynamisch).
    revalidatePath("/");
    // Die Detailseiten (Vorlage, Sitzung, Person, Thema) sind ebenfalls ISR;
    // das Muster mit "page" trifft jeden schon gerenderten Pfad der Route.
    for (const route of DETAILSEITEN) revalidatePath(route, "page");
    return NextResponse.json({ ok: true, revalidated: true });
  } catch (err) {
    // Pillar 3: 500 zurueck + Debug-Mail an den Dev, statt stiller Fehler.
    return apiServerError(err, req, {
      route: "revalidate",
      custom_context: { step: "revalidate-explorer-index" },
    });
  }
}

export async function POST(req: NextRequest) {
  return handle(req);
}

export async function GET(req: NextRequest) {
  return handle(req);
}
