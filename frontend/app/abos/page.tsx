import type { Metadata } from "next";
import { ABO_SERVICE_URL, dienstKonfiguriert } from "@/lib/abo";
import { angefragteArt } from "@/lib/abos-uebersicht";
import AbosClient from "./abos-client";

// Der Bereich „Abos" (Entwurf mockups/src/gremien-abos/variante-G.html): drei
// Kacheln, die zugleich die Reiter sind (Gremien & Sitzungen, Themen,
// Mandatsträger), darunter die Liste der gewählten Art. Er ersetzt „Meine
// Themen"; /themen-monitoring leitet hierher um (next.config.ts).
//
// Dynamisch, weil die Seite `?art=` liest (lib/routen-erwartung.ts). Teuer ist
// das nicht: sie lädt keinen Index, die Abos holt der Browser direkt beim
// Abo-Dienst (Token aus /api/abo-token, Muster BeobachtetProvider). Wie
// „Meine Themen" bleibt sie aus den Suchmaschinen heraus.

export const metadata: Metadata = {
  title: "Abos · Ratsmonitor",
  robots: { index: false, follow: false },
};

export default async function AbosPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  // Ohne `?art=` (die Navigation) wählt der Client nach dem Profil die
  // zuletzt gewählte Kachel (lib/abos-uebersicht.startArt).
  const art = angefragteArt((await searchParams).art);
  return (
    <main className="ga-seite">
      <h1 className="ga-titel">Abos</h1>
      <AbosClient
        start={art}
        serviceUrl={ABO_SERVICE_URL}
        konfiguriert={dienstKonfiguriert(ABO_SERVICE_URL)}
      />
    </main>
  );
}
