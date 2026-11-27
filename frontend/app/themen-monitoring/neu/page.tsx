import type { Metadata } from "next";
import Link from "next/link";
import { ABO_SERVICE_URL, dienstKonfiguriert } from "@/lib/abo";
import { kommunenZahl } from "@/lib/kommunen-zahl-server";
import { portalNamen } from "@/lib/portal-namen-server";
import { satzAusParam, THEMEN_UEBERSICHT } from "@/lib/themen-seite";
import NeuesThemaClient from "./neu-client";

// Anlege-Bildschirm für ein Themen-Abo (Entwurf `mockups/meine-themen-varianten/
// variante-4-kombination-anlegen.html`).
//
// Warum eine EIGENE Seite: Der Flow braucht ein bis zwei Minuten je Prüfung und
// die volle Aufmerksamkeit — Satz, erzeugte Regel, Vorschau, Nachschärfen,
// Abonnieren. Als fünf Blöcke über der Abo-Liste (so war es bis 2026-08-13)
// drückte er die eigentliche Arbeitsliste jedes Mal aus dem Bild. Eine eigene
// Adresse macht den Zwischenstand außerdem neu ladbar.
//
// Der beschriebene Satz kommt als `?satz=` von der Übersicht. Er wird hier auf
// dem SERVER aus der Query gelesen und als Prop durchgereicht: das erspart dem
// Client `useSearchParams` und damit eine Suspense-Grenze.
//
// Die Portal-Namen im Regel-Chip („Bad Rothenfelde" statt „badrothenfelde") kommen aus
// demselben Index (lib/portal-namen-server.ts, eigener Stunden-Cache): der
// Slug allein ergibt keinen lesbaren Namen, und eine Tabelle im Frontend wäre
// eine zweite Wahrheit neben der Pipeline.
//
// Die Kommunen-Zahl im Regel-Chip („Alle N Kommunen") stand bis 2026-08-13 als
// „28" im Client. Sie kommt jetzt aus dem Index (lib/kommunen-zahl-server.ts).
// Die Seite liest `searchParams` und wird deshalb ohnehin je Aufruf gerendert —
// die Frische der Zahl trägt der Stunden-TTL im Loader, kein `revalidate`.

export const metadata: Metadata = {
  title: "Neues Thema · Abos · Ratsmonitor",
  robots: { index: false, follow: false },
};

export default async function NeuesThemaPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const satz = satzAusParam((await searchParams).satz);
  const [kommunen, portale] = await Promise.all([kommunenZahl(), portalNamen()]);

  return (
    <main className="person-page">
      <div className="person-page-inner tm-anlegen-inner">
        <p className="tm-zurueck">
          <Link href={THEMEN_UEBERSICHT} className="person-link">
            ← Abos: Themen
          </Link>
        </p>
        <h1 className="personen-titel">Neues Thema</h1>
        <NeuesThemaClient
          serviceUrl={ABO_SERVICE_URL}
          konfiguriert={dienstKonfiguriert(ABO_SERVICE_URL)}
          satzAusUebersicht={satz}
          kommunenGesamt={kommunen}
          portalNamen={portale}
        />
      </div>
    </main>
  );
}
