// Wächter über die statischen Kartendateien (public/karten/, gebaut von
// scripts/karten/bauen.sh): Jede Kommune, die die App einem Gebiet zuordnet,
// muss dort eine Fläche haben, jedes Mitglied einer Samtgemeinde eine Gemeinde.
// Wer eine Kommune in regionen.ts einträgt, ohne die Karte neu zu bauen, macht
// den Build rot statt eine Kommune still ohne Fläche auszuliefern.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { parseKarte, parseUebersicht } from "./karten";
import { GEBIETE, GEBIET_FACETTEN, REGIONEN, type GebietKey } from "./regionen";
import { isSamtgemeinde, membersOf } from "./filter-sort";

const ORDNER = join(__dirname, "..", "public", "karten");
const lies = (name: string) => JSON.parse(readFileSync(join(ORDNER, name), "utf8"));
const karte = (g: GebietKey) => {
  const k = parseKarte(lies(`${g}.json`));
  if (!k) throw new Error(`${g}.json unbrauchbar`);
  return k;
};
const BUDGET_GEBIET = 200 * 1024;
const BUDGET_UEBERSICHT = 120 * 1024;

describe("Kartendateien", () => {
  it.each(GEBIETE)("%s: jede Kommune des Gebiets hat eine Fläche", (g) => {
    const facetten = g === "osnabrueck" ? REGIONEN.flatMap((r) => r.kommunen) : GEBIET_FACETTEN[g];
    const flaechen = new Set(karte(g).einheiten.map((e) => e.facette));
    expect(facetten.filter((f) => !flaechen.has(f))).toEqual([]);
  });

  it("jedes Mitglied der Osnabrücker Samtgemeinden hat eine Gemeinde-Fläche", () => {
    const k = karte("osnabrueck");
    const fehlend: string[] = [];
    for (const top of REGIONEN.flatMap((r) => r.kommunen).filter(isSamtgemeinde)) {
      const e = k.einheiten.find((x) => x.facette === top)!;
      for (const m of membersOf(top)) {
        if (m === top) continue;
        const eintrag = e.mitglieder.find((x) => x.name === m);
        if (!eintrag?.ags || !k.gemeinden[eintrag.ags]) fehlend.push(m);
      }
    }
    expect(fehlend).toEqual([]);
  });

  it.each(GEBIETE)("%s bleibt im Größenbudget", (g) => {
    expect(readFileSync(join(ORDNER, `${g}.json`)).length).toBeLessThanOrEqual(BUDGET_GEBIET);
  });

  it("die Übersicht führt alle Gebiete, klein genug für jeden Besucher", () => {
    const u = parseUebersicht(lies("uebersicht.json"));
    expect(u?.gebiete.map((g) => g.gebiet).sort()).toEqual([...GEBIETE].sort());
    expect(readFileSync(join(ORDNER, "uebersicht.json")).length).toBeLessThanOrEqual(BUDGET_UEBERSICHT);
  });

  it("jede Datei nennt die Quelle (dl-de/by-2-0 verlangt den Vermerk)", () => {
    for (const g of GEBIETE) expect(karte(g).quelle).toMatch(/GeoBasis-DE \/ BKG/);
  });
});
