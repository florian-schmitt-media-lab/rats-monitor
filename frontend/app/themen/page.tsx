import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { getEntitiesIndex } from "@/lib/entities-data";
import ThemenClient from "./themen-client";

// Themen-Uebersicht (Entitaeten-Register): alle erkannten Bauprojekte,
// B-Plaene, Organisationen, Personen … ueber alle Kommunen, mit Facetten-
// Suche. Server-Component: laedt den kompakten Index (der Loader degradiert
// still auf [], wenn das Register noch fehlt) und uebergibt ihn an die
// Client-Component, die clientseitig filtert (Muster /personen).
export const revalidate = 300;

export const metadata: Metadata = {
  title: "Themen · Ratsmonitor",
  robots: { index: false },
};

export default async function ThemenPage() {
  const index = await getEntitiesIndex();
  return (
    <main className="person-page">
      <div className="person-page-inner themen-inner">
        <Link href="/explorer" className="person-back">
          <ArrowLeft className="ic" aria-hidden="true" /> Zurück zum Explorer
        </Link>
        <h1 className="personen-titel">Themen</h1>
        <p className="personen-intro">
          Automatisch erkannte Themen aus allen erfassten Dokumenten: Bauprojekte,
          Bebauungspläne, Organisationen, Personen und mehr. Jedes Thema bündelt
          alle Dokumente, in denen es vorkommt, über alle Kommunen hinweg.
        </p>
        <ThemenClient index={index} />
      </div>
    </main>
  );
}
