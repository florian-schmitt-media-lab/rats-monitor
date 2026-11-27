// Sitzungshistorie eines Gremiums für den Explorer-Steckbrief.
//
// Wer im Explorer nach einem Gremium filtert, will meist wissen, wann es im
// Suchzeitraum getagt hat, und von dort auf die Sitzungsseite springen. Bis
// dahin ging das nur über den Umweg Sitzungsdokumente → Einladung → aufklappen
// → „Zur Sitzung".
//
// Die Zuordnung Sitzung → Gremium ist dieselbe wie auf der Sitzungsseite
// (`matchGremium` mit Namensvarianten und Kommune). Eine eigene, lockerere
// Regel hier würde den Steckbrief Sitzungen zeigen lassen, deren Seite das
// Gremium dann nicht kennt.
//
// Verglichen wird der NAME des zugeordneten Gremiums, nicht die Id: die
// Filter-Option steht je Name für alle gleichnamigen Gremien eines Portals
// (Amtsportal: 13 Gemeindevertretungen). Was draußen bleibt, bleibt bewusst
// draußen: eine Amtsportal-Sitzung ohne Kommune (nicht zuzuordnen, der
// namensbasierte Vorlagenfilter ist da großzügiger) und eine Sitzung ohne
// Datum (kein Platz in einer Zeitleiste).

import { inDateRange } from "./date-presets";
import { matchGremium, normalizeGremiumName, type Gremium, type GremiumLookup } from "./gremien";
import { sitzungPfad } from "./sitzung-detail";
import type { Sitzung } from "./sitzungen";

export type GremiumSitzung = {
  id: string;
  pfad: string;
  datum: string;
  uhrzeit: string | null;
  /**
   * Die Mitgliedsgemeinde, nur im Amtsportal gesetzt. Dort bündelt die
   * Filter-Option alle gleichnamigen Gremien ("Gemeindevertretung (13
   * Gemeinden)"), die Historie muss also sagen, welche davon getagt hat.
   */
  kommune: string | null;
  anstehend: boolean;
};

export function sitzungenDesGremiums(
  sitzungen: readonly Sitzung[],
  gremium: Gremium,
  lookups: Record<string, GremiumLookup>,
  zeitraum: { mfrom: string; mto: string },
  heute: string,
): GremiumSitzung[] {
  const slug = gremium.id.split(":")[0];
  const lookup = lookups[slug];
  if (!lookup) return [];
  const name = normalizeGremiumName(gremium.name);
  const out: GremiumSitzung[] = [];
  for (const s of sitzungen) {
    if (s.slug !== slug || !s.sitzungsdatum) continue;
    if (!inDateRange(s.sitzungsdatum, zeitraum.mfrom, zeitraum.mto)) continue;
    const g = matchGremium(lookup, s.gremium, s.kommune);
    if (!g || normalizeGremiumName(g.name) !== name) continue;
    const pfad = sitzungPfad(s.id);
    if (!pfad) continue;
    out.push({
      id: s.id,
      pfad,
      datum: s.sitzungsdatum,
      uhrzeit: s.uhrzeit ?? null,
      kommune: g.kommune ?? null,
      anstehend: s.sitzungsdatum.slice(0, 10) > heute,
    });
  }
  return out.sort((a, b) => b.datum.localeCompare(a.datum));
}
