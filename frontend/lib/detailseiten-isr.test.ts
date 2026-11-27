import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DETAILSEITEN } from "./detailseiten";

/**
 * Kopplungs-Test: Die Detailseiten mit dynamischem Segment sind nur dann ISR,
 * wenn sie `generateStaticParams` exportieren (leeres Array genügt).
 *
 * `export const revalidate = 300` allein reicht NICHT — so standen Vorlage,
 * Sitzung, Person und Thema bis 2026-09-24 da, und Next baute sie still als
 * dynamische Route (ƒ): `Cache-Control: private, no-store`, jeder Aufruf ein
 * frischer Server-Render. Auf einer kalten Instanz heißt das, erst rund 50 MB
 * Index aus GCS zu laden — gemessen 7,5 bis 8 s, in denen ein Klick auf den
 * Titel scheinbar nichts tat. Regel: generate-static-params.md, „All paths at
 * runtime": „You must return an empty array from generateStaticParams ... in
 * order to revalidate (ISR) paths at runtime".
 */
const SEITEN = DETAILSEITEN.map((r) => r.split("/").filter(Boolean));

/** Der Quelltext OHNE Kommentare (die Begründungen zitieren die Exporte). */
function quelle(segmente: string[]): string {
  return readFileSync(join(__dirname, "..", "app", ...segmente, "page.tsx"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");
}

describe("Detailseiten werden auf Abruf vorgerendert (ISR)", () => {
  it.each(SEITEN.map((s) => [s.join("/"), s] as const))(
    "%s exportiert generateStaticParams und revalidate",
    (_name, segmente) => {
      const src = quelle([...segmente]);
      expect(src).toMatch(/export (async )?function generateStaticParams\(/);
      expect(src).toMatch(/export const revalidate = 300;/);
      // Ein `dynamic`-Export würde die Wahl wieder überstimmen.
      expect(src).not.toMatch(/export const dynamic\b/);
    }
  );
});

// Ohne das brächte der Scrape-Webhook neue Beratungen, Protokolle und
// Zusammenfassungen zwar in den Explorer, die Detailseiten zeigten aber bis
// zu 300 s lang den alten Stand.
describe("Der Revalidate-Webhook bricht den Cache der Detailseiten", () => {
  it("revalidiert jede Route aus DETAILSEITEN als page", () => {
    const src = readFileSync(join(__dirname, "..", "app", "api", "revalidate", "route.ts"), "utf8");
    expect(src).toMatch(/for \(const route of DETAILSEITEN\) revalidatePath\(route, "page"\)/);
  });
});
