import { NextRequest } from "next/server";
import { getGebietsDaten } from "@/lib/gebiet-daten-server";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Die Kommunen-Liste und die Wirkungszahlen für das Vollbild-Modal „Mein Gebiet".
//
// WARUM eine Route und nicht Props: Das Modal hängt in der App-Schale und kann
// von jeder Seite aus aufgehen — es gibt keine gemeinsame Server-Component, die
// die Daten durchreichen könnte. Geholt wird erst beim ERSTEN Öffnen, nicht bei
// jedem Seitenaufruf; die Antwort ist ein paar Kilobyte groß, während die
// Grundlage dahinter zwei rund 6 MB große Indexe sind.
//
// Kein eigenes Login-Gate: `proxy.ts` ist der einzige Zugangs-Prüfort und deckt
// `/api/*` bereits ab (401-JSON ohne Session).
//
// Statisch mit ISR, wie die Explorer-Teile: Die Antwort hängt an keinem Nutzer.
// Dynamisch rechnete eine kalte Instanz bei Anfrage beide Indexe (über 30 MB)
// durch, gemessen bis zu 10 s, und so lange stand das Modal auf „Wird geladen …".
// So kommt sie aus dem CDN, und nachgerechnet wird im Hintergrund. Über
// Mitternacht bekommt höchstens die erste Anfrage noch die Zahlen von gestern.
export const dynamic = "force-static";
export const revalidate = 300;

export async function GET(request: NextRequest) {
  try {
    return Response.json(await getGebietsDaten());
  } catch (err) {
    return apiServerError(err, request, { route: "gebiet-daten" });
  }
}
