// Gremium suchen für „Gremium hinzufügen" auf /abos (Route
// `GET /api/gremien-suche`, Muster app/api/personen-stamm).
//
// `gremien.json` bleibt auf dem Server; der Browser bekommt nur die bis zu 20
// Treffer mit dem, was ein Gremien-Abo zum Anlegen braucht. Gematcht wird hier
// nur zum FINDEN (Teilwörter); welches Gremium ein Abo trifft, entscheidet
// danach allein seine Id.

import { normalizeGremiumName, type GremienIndex } from "./gremien";

export const SUCHE_MAX = 20;

export type GremiumTreffer = {
  slug: string;
  stadt: string;
  id: string;
  name: string;
  kommune: string | null;
  art: string | null;
};

/**
 * Gremien, deren Name, Kommune oder Portal JEDES Wort der Eingabe enthält.
 * Aufgelöste Gremien fallen weg (sie tagen nicht mehr, ein Abo bliebe stumm).
 * Reihenfolge: Treffer am Namensanfang zuerst, dann nach Name. Gleichnamige
 * Gremien eines Amtsportals bleiben getrennt und tragen ihre Kommune.
 */
export function sucheGremien(
  index: GremienIndex,
  q: string,
  opts: { slug?: string | null; namen?: Record<string, string>; max?: number },
): GremiumTreffer[] {
  const anfrage = normalizeGremiumName(q ?? "");
  if (anfrage.length < 2) return [];
  const woerter = anfrage.split(" ").filter(Boolean);
  const slugs = opts.slug ? [opts.slug] : Object.keys(index);
  const treffer: (GremiumTreffer & { vorn: boolean })[] = [];

  for (const slug of slugs) {
    const stadt = (opts.namen?.[slug] ?? "").trim() || slug;
    for (const g of index[slug] ?? []) {
      if (g.aufgeloest === true || !g.id || !g.name) continue;
      const name = normalizeGremiumName(g.name);
      const heuhaufen = `${name} ${normalizeGremiumName(g.kommune ?? "")} ${normalizeGremiumName(stadt)}`;
      if (!woerter.every((w) => heuhaufen.includes(w))) continue;
      treffer.push({
        slug,
        stadt,
        id: g.id,
        name: g.name,
        kommune: g.kommune ?? null,
        art: g.art ?? null,
        vorn: name.startsWith(woerter[0]),
      });
    }
  }

  treffer.sort(
    (a, b) =>
      Number(b.vorn) - Number(a.vorn) ||
      a.name.localeCompare(b.name, "de") ||
      (a.kommune ?? "").localeCompare(b.kommune ?? "", "de") ||
      a.id.localeCompare(b.id),
  );
  return treffer.slice(0, opts.max ?? SUCHE_MAX).map(({ vorn: _vorn, ...t }) => t);
}
