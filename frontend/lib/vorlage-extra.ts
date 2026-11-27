// Anlagen und Beratungsfolge EINER Vorlage, nachgeladen über
// `GET /api/vorlage-extra?id=…` (app/api/vorlage-extra/route.ts).
//
// Die Heute-Ansicht zeigt dieselbe Knopfleiste wie die Vorlagen-Karte, ihr
// Feed trägt aber nur die ZAHL der Anlagen und Beratungen. Die Liste selbst
// samt Gremien-Links, Sitzungsterminen und Protokoll-Beleg kommt erst beim
// Aufklappen, und dann nur für diese eine Vorlage: in den Feed gehören sie
// nicht, der geht an jeden Besucher der Startseite.

import type { Beratung, Dokument, Vorlage } from "./explorer-data";
import { buildGremiumLookup, matchGremium, type Gremium } from "./gremien";
import type { Sitzung } from "./sitzungen";
import { buildSitzungsLookup, sitzungsTermineFuer } from "./sitzungs-lookup";
import { kalenderTermineFuerVorlage, type KalenderEingabe } from "./kalender-eintrag";
import type { BeschlussDetail } from "./beschluss-status";

export type VorlageExtra = {
  id: string;
  dokumente: Dokument[];
  beratungen: Beratung[];
  /** Nur die Gremien der Beratungsfolge, nicht die des ganzen Portals. */
  gremien: Gremium[];
  sitzungsTermine: Record<string, string>;
  kalenderTermine: Record<string, KalenderEingabe>;
  beschluss?: BeschlussDetail;
};

/** Vorlagen-Id aus dem Query-Parameter; null, wenn keine da ist. */
export function idAusQuery(raw: string | null): string | null {
  const id = raw?.trim();
  return id ? id : null;
}

/**
 * Die Gremien, auf die die Beratungsfolge zeigt, jedes einmal. Ein großes Portal führt
 * über hundert Gremien mit Mitgliederlisten; für die Links einer Vorlage
 * braucht der Browser davon zwei oder drei. Der Client baut aus dem Rest
 * denselben Lookup und kommt über `matchGremium` zum selben Treffer.
 */
export function gremienFuerBeratungen(
  gremienDesPortals: Gremium[],
  beratungen: readonly { gremium: string | null }[],
  kommune: string | null | undefined
): Gremium[] {
  const lookup = buildGremiumLookup(gremienDesPortals);
  const treffer = new Map<string, Gremium>();
  for (const b of beratungen) {
    const g = matchGremium(lookup, b.gremium, kommune);
    if (g && !treffer.has(g.id)) treffer.set(g.id, g);
  }
  return [...treffer.values()];
}

/** Die Antwort der Route für eine Vorlage, aus den (serverseitigen) Indexen. */
export function baueVorlageExtra(args: {
  vorlage: Vorlage;
  gremienDesPortals: Gremium[];
  sitzungen: readonly Sitzung[];
  vorschauen: Record<string, string>;
  beschluss: BeschlussDetail | undefined;
  heuteIso: string;
}): VorlageExtra {
  const { vorlage } = args;
  const beratungen = vorlage.beratungen ?? [];
  return {
    id: vorlage.id,
    dokumente: vorlage.dokumente ?? [],
    beratungen,
    gremien: gremienFuerBeratungen(args.gremienDesPortals, beratungen, vorlage.kommune),
    sitzungsTermine: sitzungsTermineFuer(
      buildSitzungsLookup(args.sitzungen),
      vorlage.slug,
      beratungen
    ),
    kalenderTermine: kalenderTermineFuerVorlage({
      sitzungen: args.sitzungen,
      vorlage,
      vorschauen: args.vorschauen,
      heuteIso: args.heuteIso,
    }),
    ...(args.beschluss ? { beschluss: args.beschluss } : {}),
  };
}
