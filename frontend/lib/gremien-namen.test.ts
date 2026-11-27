// Golden-Fixture zwischen lib/gremien.ts und dem Python-Port gremien_namen.py
// (Gremien-Abos, docs/gremien-abo.md). Beide Seiten lesen
// dieselbe Datei: ändert sich eine Regel hier, wird der Test rot, bis die
// Fixture neu erzeugt und der Port nachgezogen ist.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  buildGremiumLookup,
  gremiumKandidaten,
  matchGremium,
  normalizeGremiumName,
  type Gremium,
} from "./gremien";

type Fixture = {
  normalize: { ein: string; aus: string }[];
  kandidaten: { ein: string; aus: string[] }[];
  match: {
    titel: string;
    gremien: { id: string; name: string; kommune: string | null; mitglieder: number }[];
    faelle: { name: string; kommune: string | null; erwartet: string | null }[];
  }[];
};

const FIXTURE = JSON.parse(
  readFileSync(join(process.cwd(), "..", "tests", "fixtures", "gremien-namen.json"), "utf8"),
) as Fixture;

function gremium(g: Fixture["match"][number]["gremien"][number]): Gremium {
  return {
    id: g.id,
    name: g.name,
    art: null,
    detail_url: null,
    vorsitz: null,
    mitglieder: Array.from({ length: g.mitglieder }, (_, i) => ({ name: `M${i}`, fraktion: null, rolle: null })),
    fraktionen: {},
    kommune: g.kommune,
  };
}

describe("Golden-Fixture gremien-namen.json", () => {
  it("hat Fälle für alle drei Regeln", () => {
    expect(FIXTURE.normalize.length).toBeGreaterThan(0);
    expect(FIXTURE.kandidaten.length).toBeGreaterThan(0);
    expect(FIXTURE.match.length).toBeGreaterThan(0);
  });

  it.each(FIXTURE.normalize)("normalizeGremiumName(%j)", ({ ein, aus }) => {
    expect(normalizeGremiumName(ein)).toBe(aus);
  });

  it.each(FIXTURE.kandidaten)("gremiumKandidaten(%j)", ({ ein, aus }) => {
    expect(gremiumKandidaten(ein)).toEqual(aus);
  });

  for (const gruppe of FIXTURE.match) {
    it(`matchGremium: ${gruppe.titel}`, () => {
      const lookup = buildGremiumLookup(gruppe.gremien.map(gremium));
      for (const fall of gruppe.faelle) {
        expect(matchGremium(lookup, fall.name, fall.kommune)?.id ?? null, JSON.stringify(fall)).toBe(
          fall.erwartet,
        );
      }
    });
  }
});
