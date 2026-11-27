"use client";

// Unsichtbarer Mount-Punkt der Nutzungs-Analyse. Installiert die Tracker-Timer
// einmalig und meldet JEDEN Pfadwechsel.
//
// **Seit v2 gibt es keine Allowlist mehr.** Vorher lief der Pfad durch
// `normalizePathToPage`, und was dort nicht stand, zählte gar nicht — eine neue
// Seite war für die Statistik unsichtbar, bis jemand daran dachte, sie
// einzutragen. Jetzt wandert der rohe Pfad ins Journal; welcher Bereich das ist
// und wie er heisst, entscheidet erst die Auswertung (`lib/analytics/registry`).
// Ist die Zuordnung falsch, wird sie korrigiert und der Rollup neu gefahren.
//
// Das automatische `pdf_opened`/`person_opened` aus der Navigation ist damit
// ebenfalls entfallen: es kannte das Dokument nicht, nur den Pfad. Beide
// Ereignisse sind jetzt explizit instrumentiert (`TrackeEreignis`,
// `explorer-client.tsx`) und tragen die Dokument- bzw. Personen-Id.
//
// `usePathname` allein (OHNE `useSearchParams`) braucht keine
// Suspense-Boundary (s. Next-Doc use-pathname) — und der Tracker soll die Query
// ohnehin nie sehen (Recherchegeheimnis, s. `lib/analytics/tracker.ts`).

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { initTracker, trackSeite } from "@/lib/analytics/tracker";

export default function UsageTracker() {
  useEffect(() => initTracker(), []);

  const pathname = usePathname();
  useEffect(() => {
    trackSeite(pathname);
  }, [pathname]);

  return null;
}
