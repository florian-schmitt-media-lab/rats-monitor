import { NextRequest } from "next/server";
import { PUBLIC_BASE } from "@/lib/explorer-data";
import { getExplorerArchiv, getSitzungenArchiv } from "@/lib/explorer-split-data";
import { getSummaries } from "@/lib/summaries-data";
import { getPersonIndex } from "@/lib/personen-data";
import { getEntitiesByDoc } from "@/lib/entities-data";
import { reichereAn } from "@/lib/explorer-anreicherung";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { ARCHIV_TEILE } from "@/lib/explorer-archiv";
import { gebietsTeil, gebietsTeilParameter } from "@/lib/explorer-teile";
import { istGebietKey } from "@/lib/regionen";
import { antwortMitGroessenwache } from "@/lib/teil-antwort";

// Der Archiv-Teil des Explorers: alles, was aelter ist als die letzten 12
// Monate. Die Seite liefert nur den aktuellen Teil aus (s. lib/explorer-archiv);
// diese Route reicht den Rest nach, sobald jemand sucht oder den Zeitraum
// aufzieht.
//
// **Warum eine Route und nicht der direkte GCS-Fetch aus dem Browser.** Die
// Archiv-Vorlagen brauchen dieselbe Anreicherung wie die aktuellen —
// Kurzzusammenfassung, verlinkte Mandatstraeger-Namen, Themen-Chips. Die Regeln
// dafuer stehen serverseitig (`reichereAn`); im Browser nachgebaut waeren sie
// eine zweite, driftende Fassung. Ausserdem laege dann `summaries.json`
// (2,1 MB) und der Personen-Index (1,2 MB) zusaetzlich auf der Leitung.
//
// **Warum kein Server Action.** Das ist ein POST-RPC ohne Cache-Semantik. Hier
// wird ein statischer, fuer alle identischer Datenstand geholt — genau der
// Fall, fuer den ein GET-Route-Handler mit ISR gemacht ist.
//
// **Warum je Gebiet (`[gebiet]`).** Seit 2026-09-23 laedt jeder Besucher nur
// das Archiv seines Gebiets — dieselbe Regel wie beim Aktuell-Fenster
// (lib/explorer-teile.gebietsTeil). Ausloeser des Nachladens ist schon eine
// Volltextsuche, also der Alltag, nicht die Ausnahme.
//
// **Warum in Teilen (`[teil]` = 0 … ARCHIV_TEILE-1).** Vercel weist eine
// vorgerenderte Antwort ueber 19,07 MB beim Deploy ab; der eine Endpunkt wog
// am 2026-09-23 21,31 MB. Jeder Teil traegt die Vorlagen und Sitzungen, deren
// Id `archivTeilVon` ihm zuordnet, samt deren Anreicherung — der Client holt
// alle Teile parallel und fuegt sie zusammen (explorer-client).
//
// Kein eigenes Login-Gate: `proxy.ts` ist der einzige Zugangs-Pruefort und
// deckt `/api/*` bereits ab (Muster `gebiet-daten`).

// GET-Route-Handler sind seit Next 15 per Default dynamisch. `force-static`
// macht die Antwort cachebar, `revalidate` gibt ihr dasselbe Fenster wie
// /explorer — der Bestand aendert sich hier ohnehin nur, wenn die Pipeline
// einen Monat ins Archiv schiebt. Ohne beides holte JEDER Besucher, der einmal
// den Zeitraum aufzieht, mehrere Megabyte frisch aus GCS.
export const dynamic = "force-static";
export const revalidate = 300;
// Nur die vorgerenderten Teile existieren; alles andere ist ein 404, kein
// zur Laufzeit erzeugter Leer-Teil.
export const dynamicParams = false;

export function generateStaticParams() {
  return gebietsTeilParameter(ARCHIV_TEILE);
}

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ gebiet: string; teil: string }> },
) {
  try {
    const p = await params;
    const teil = Number(p.teil);
    if (!istGebietKey(p.gebiet)) throw new Error(`explorer-archiv: unbekanntes Gebiet ${p.gebiet}`);
    const gebiet = p.gebiet;
    const [alleVorlagen, alleSitzungen, summaries, personIndex, entitiesByDoc] =
      await Promise.all([
        getExplorerArchiv(),
        getSitzungenArchiv(),
        getSummaries(),
        getPersonIndex(),
        getEntitiesByDoc(),
      ]);
    const roh = {
      vorlagen: alleVorlagen,
      sitzungen: alleSitzungen,
      gremien: {},
      beschlussStatus: {},
      ocrUrls: [],
    };
    // Das ganze Gebiet (ein Teil) fuer `gesamt`, dann der eigene Teil.
    const imGebiet = gebietsTeil(roh, gebiet, 0, 1, PUBLIC_BASE);
    const { vorlagen, sitzungen } = gebietsTeil(imGebiet, gebiet, teil, ARCHIV_TEILE, PUBLIC_BASE);
    const angereichert = reichereAn(vorlagen, {
      summaries,
      personIndex,
      entitiesByDoc,
      publicBase: PUBLIC_BASE,
    });
    return await antwortMitGroessenwache(
      {
        gebiet,
        // Wie viele Archiv-Vorlagen des Gebiets die Datei hatte, aus der
        // dieser Teil entstand. Der Client verlangt, dass die Teile zusammen
        // genau so viele liefern (lib/explorer-archiv.archivVollstaendig).
        gesamt: imGebiet.vorlagen.length,
        // Und wie viele die ganze Datei hatte: 0 heisst „Datei fehlt", der
        // einzige Fall, fuer den der Client noch das Manifest befragt
        // (lib/explorer-archiv.manifestFuerGebiet).
        datei: alleVorlagen.length,
        vorlagen: angereichert.vorlagen,
        sitzungen,
        summarySegments: angereichert.summarySegments,
        entityChips: angereichert.entityChips,
      },
      { route: `explorer-archiv/${gebiet}`, teil },
    );
  } catch (err) {
    // Melden UND werfen: eine zurueckgegebene 500 wuerde Next als diesen Teil
    // fuer das ganze ISR-Fenster cachen, und jeder Explorer zeigte den Fehler.
    // Ein Wurf laesst den letzten guten Stand stehen — und laesst den Build
    // scheitern, statt einen kaputten Teil auszuliefern.
    apiServerError(err, request, { route: "explorer-archiv/[gebiet]/[teil]" });
    throw err;
  }
}
