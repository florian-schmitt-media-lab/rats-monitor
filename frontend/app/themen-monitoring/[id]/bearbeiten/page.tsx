import type { Metadata } from "next";
import Link from "next/link";
import { THEMEN_UEBERSICHT } from "@/lib/themen-seite";
import { ABO_SERVICE_URL, dienstKonfiguriert } from "@/lib/abo";
import { kommunenZahl } from "@/lib/kommunen-zahl-server";
import { portalNamen } from "@/lib/portal-namen-server";
import BearbeitenClient from "./bearbeiten-client";

// Bearbeiten-Bildschirm eines bestehenden Themen-Abos — der Spiegel des
// Anlege-Bildschirms (`../neu`).
//
// Warum eine eigene Seite und kein Aufklappen in der Karte: Die Prüfung dauert
// ein bis zwei Minuten und braucht Regel und Vorschau nebeneinander. In einer
// aufgeklappten Karte drückte das die ganze Verwaltungsliste auseinander,
// genau der Grund, aus dem das Anlegen 2026-08-13 aus der Liste ausgezogen ist.
//
// Das Thema wird NICHT hier serverseitig geladen: die Abos liegen im Python-
// Dienst hinter dem Abo-Token, das erst im Browser zu haben ist. Die Seite
// reicht nur die Id durch, der Client holt das Abo über dieselbe Liste, die
// auch die Übersicht liest.

export const metadata: Metadata = {
  title: "Thema bearbeiten · Abos · Ratsmonitor",
  robots: { index: false, follow: false },
};

export default async function ThemaBearbeitenPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const [kommunen, portale] = await Promise.all([kommunenZahl(), portalNamen()]);

  return (
    <main className="person-page">
      <div className="person-page-inner tm-anlegen-inner">
        <p className="tm-zurueck">
          <Link href={THEMEN_UEBERSICHT} className="person-link">
            ← Abos: Themen
          </Link>
        </p>
        <h1 className="personen-titel">Thema bearbeiten</h1>
        <BearbeitenClient
          aboId={id}
          serviceUrl={ABO_SERVICE_URL}
          konfiguriert={dienstKonfiguriert(ABO_SERVICE_URL)}
          kommunenGesamt={kommunen}
          portalNamen={portale}
        />
      </div>
    </main>
  );
}
