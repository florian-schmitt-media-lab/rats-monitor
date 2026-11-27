import type { Metadata } from "next";
import { Suspense } from "react";
import { getPerson } from "@/lib/personen-data";
import { isValidPersonId } from "@/lib/personen";
import { PersonProfile } from "@/app/components/PersonProfile";
import MandatstraegerSeite from "./mandatstraeger-client";

// Mandatsträger-Bereich (Designziel: mockups/src/mandatstraeger/designziel.md).
// Der Server rendert nur noch das Dossier der gewählten Person (`?p=<id>`);
// Filterleiste, Kacheln, Ergebnis und Ratsansicht holen ihre Daten im Browser
// als ein Teil je Gebiet (`/api/mandatstraeger/[gebiet]`). Bis Oktober 2026
// ging hier der ganze Personen-Index (3 MB, alle Gebiete) als Prop an jeden
// Besucher.
//
// Die Auswahl steht in der Query statt im Client-State: so ist ein Dossier
// teilbar, der Zurück-Knopf tut das Erwartete, und das Profil kommt
// serverseitig aus dem Loader. Die eigenständige Seite /person/<id> und das
// Modal aus dem Explorer bleiben unverändert.
export const revalidate = 300;

export const metadata: Metadata = {
  title: "Mandatsträger · Ratsmonitor",
  robots: { index: false },
};

export default async function PersonenPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const roh = params.p;
  const gewaehlteId = typeof roh === "string" && isValidPersonId(roh) ? roh : "";
  const person = gewaehlteId ? await getPerson(gewaehlteId) : null;

  return (
    <div className="wrap mt-wrap">
      {/* useSearchParams braucht eine Suspense-Grenze. */}
      <Suspense>
        <MandatstraegerSeite
          personId={person ? gewaehlteId : ""}
          dossier={person ? <PersonProfile person={person} /> : null}
        />
      </Suspense>
    </div>
  );
}
