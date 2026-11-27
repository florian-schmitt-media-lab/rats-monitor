"use client";

// Die Vorlagen-Detailseite zeigt dieselbe Karte wie der Explorer — bewusst kein
// zweiter Seitenkopf darueber: die Karte traegt Kommune, Vorlagennummer, Art,
// Datum, Titel und Kurzzusammenfassung bereits, ein Kopf wuerde alles doppeln.
//
// Der Einstieg kommt in der Regel aus einer Abo-Benachrichtigung, also OHNE
// History. Deshalb kein `router.back()`, sondern ein benannter Weg in den
// Explorer.

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ChevronLeft } from "lucide-react";
import type { Vorlage } from "@/lib/explorer-data";
import type { SummarySegment } from "@/lib/summary-person-links";
import type { BeschlussDetail } from "@/lib/beschluss-status";
import type { EntityChip } from "@/lib/entities";
import type { KalenderEingabe } from "@/lib/kalender-eintrag";
import { buildGremiumLookup, type Gremium } from "@/lib/gremien";
import { stadtFacet } from "@/lib/filter-sort";
import { cityColor } from "@/lib/city-colors";
import { zumExplorerHref } from "@/lib/vorlage-detail";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isoDatumInBerlin } from "@/lib/format-date";
import VorlageCard from "@/app/components/VorlageCard";
import GremiumPopover from "@/app/components/GremiumPopover";
import { useAppChrome } from "@/app/components/AppChrome";
import TopNavLeiste from "./top-nav-leiste";
import StoryalarmHinweis from "@/app/storyalarm/components/StoryalarmHinweis";
import type { HinweisFund } from "@/lib/storyalarm";

export default function VorlageDetail({
  vorlage,
  gremienDesPortals,
  chips,
  summarySegments,
  sitzungsTermine,
  kalenderTermine,
  heuteVomServer,
  beschluss,
  storyalarm = [],
}: {
  vorlage: Vorlage;
  gremienDesPortals: Gremium[];
  chips?: EntityChip[];
  summarySegments?: SummarySegment[];
  // Die aufgeloesten Beratungstermine DIESER Vorlage (Schluessel -> Sitzungs-Id,
  // s. lib/sitzungs-lookup). Der Server projiziert sie, damit der knapp 1 MB
  // grosse Sitzungs-Index nicht in den Payload wandert.
  sitzungsTermine?: Record<string, string>;
  // Kalendertermine der anstehenden Beratungen (lib/kalender-eintrag), unter
  // demselben Schlüssel. Nur diese Seite hat sie, der Explorer nie.
  kalenderTermine?: Record<string, KalenderEingabe>;
  // „Heute" beim Rendern auf dem Server (Berliner Zeit). Die Seite ist
  // ISR-gecacht, der Browser zieht das Datum nach dem Mount nach.
  heuteVomServer: string;
  // Der volle Beschluss-Status inkl. woertlichem Beleg (nur hier, nicht im
  // Explorer — s. lib/beschluss-status-data.ts).
  beschluss?: BeschlussDetail;
  // Storyalarm-Funde, die auf diese Vorlage verweisen (leer: kein Hinweis).
  storyalarm?: HinweisFund[];
}) {
  const { session, themenUi } = useAppChrome();
  // Gremium UND das Datum der Station, aus der es geoeffnet wurde (s.
  // GremiumPopover: die Liste zeigt den heutigen Stand).
  const [aktivesGremium, setAktivesGremium] =
    useState<{ g: Gremium; datum?: string | null } | null>(null);
  // Eine Map ueberlebt die RSC-Grenze nicht, also erst hier bauen.
  const lookup = useMemo(
    () => buildGremiumLookup(gremienDesPortals),
    [gremienDesPortals]
  );
  // Dasselbe Spiel fuer die Sitzungs-Karte: als Objekt herein, als Map weiter.
  const sitzungsLookup = useMemo(
    () => new Map(Object.entries(sitzungsTermine ?? {})),
    [sitzungsTermine]
  );

  const [heuteIso, setHeuteIso] = useState(heuteVomServer);
  useEffect(() => setHeuteIso(isoDatumInBerlin(new Date())), []);

  // Fehler-Reporting: festhalten, WELCHE Vorlage offen war. Ohne diesen Anker
  // steht in der Debug-Mail nur der letzte Klick, nicht der Einstiegspunkt.
  useEffect(() => {
    addBreadcrumb("action", "vorlage-geoeffnet", { id: vorlage.id });
  }, [vorlage.id]);

  const stadt = stadtFacet(vorlage);

  return (
    <div className="wrap vorlage-wrap">
      <Link className="vorlage-zurueck" href={zumExplorerHref(vorlage)}>
        <ChevronLeft className="ic" aria-hidden="true" />
        Im Explorer anzeigen
      </Link>
      {/* Nur wer aus einer Sitzung kommt, sieht die Leiste (lib/top-navigation). */}
      <TopNavLeiste vorlageId={vorlage.id} />
      <StoryalarmHinweis funde={storyalarm} weg="vorlage" />
      <VorlageCard
        d={vorlage}
        q=""
        col={cityColor(stadt)}
        stadtLabel={stadt}
        lookup={lookup}
        sitzungsLookup={sitzungsLookup}
        kalenderTermine={kalenderTermine}
        heuteIso={heuteIso}
        onOpenGremium={(g, datum) => setAktivesGremium({ g, datum })}
        // Gleiches Beta-Gate wie im Explorer: die Chips liegen fuer alle im
        // Payload, gezeigt werden sie nur den Freigeschalteten.
        chips={themenUi ? chips : undefined}
        summarySegments={summarySegments}
        beschluss={beschluss}
        session={session}
        // Hier ist die Karte die SEITE: ihr Betreff traegt die einzige h1.
        // Ohne das waere `/vorlage/…` die einzige Detailseite der App ohne
        // Ueberschrift — der Titel kam als h3 aus der Explorer-Karte mit.
        alsSeitentitel
      />
      {aktivesGremium && (
        <GremiumPopover
          g={aktivesGremium.g}
          datum={aktivesGremium.datum}
          onClose={() => setAktivesGremium(null)}
        />
      )}
    </div>
  );
}
