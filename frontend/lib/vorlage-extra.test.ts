import { describe, expect, it } from "vitest";
import type { Gremium } from "./gremien";
import type { Vorlage } from "./explorer-data";
import { baueVorlageExtra, gremienFuerBeratungen, idAusQuery } from "./vorlage-extra";

function gremium(id: string, name: string, extra: Partial<Gremium> = {}): Gremium {
  return {
    id,
    name,
    art: null,
    detail_url: null,
    vorsitz: null,
    mitglieder: [],
    fraktionen: {},
    ...extra,
  };
}

function beratung(gremium: string | null, sitzungsdatum: string | null = null) {
  return { gremium, sitzungsdatum, status: null, beschluss: null, oeffentlich: null };
}

const VORLAGE: Vorlage = {
  id: "ahornfeld:10001",
  slug: "ahornfeld",
  stadt: "Ahornfeld",
  vorlagennummer: "26/ABC/001/BV-R",
  betreff: "Straßenbeleuchtung",
  dienststelle: null,
  vorlagenart: "Beschlussvorlage",
  freigabedatum: "2026-09-29",
  detail_url: null,
  pdf_view_url: "https://example.org/v.pdf",
  dokumente: [
    { rolle: "vorlage", label: null, url: "https://example.org/v.pdf", reihenfolge: 0 },
    { rolle: "anlage", label: "Antrag", url: "https://example.org/a.pdf", reihenfolge: 1 },
  ],
  beratungen: [beratung("Ortsrat Probewiese", "2026-05-19")],
};

describe("idAusQuery", () => {
  it("nimmt die Vorlagen-Id aus dem Query-Parameter", () => {
    expect(idAusQuery(" ahornfeld:10001 ")).toBe("ahornfeld:10001");
  });

  it("ohne Id gibt es nichts nachzuschlagen", () => {
    expect(idAusQuery(null)).toBeNull();
    expect(idAusQuery("   ")).toBeNull();
  });
});

describe("gremienFuerBeratungen", () => {
  const ortsrat = gremium("g1", "Ortsrat Probewiese");
  const rat = gremium("g2", "Rat der Stadt Ahornfeld");
  const sport = gremium("g3", "Sportausschuss");

  it("schickt nur die Gremien der Beratungsfolge, jedes einmal", () => {
    const treffer = gremienFuerBeratungen(
      [ortsrat, rat, sport],
      [
        beratung("Ortsrat Probewiese"),
        beratung("Rat der Stadt Ahornfeld"),
        beratung("Ortsrat Probewiese"),
        beratung("Unbekannter Ausschuss"),
        beratung(null),
      ],
      null
    );
    expect(treffer.map((g) => g.id)).toEqual(["g1", "g2"]);
  });

  it("bei zwei gleichnamigen Gremien verschiedener Gemeinden entscheidet die Kommune", () => {
    const a = gremium("a", "Rat", { kommune: "Gemeinde A", mitglieder: [] });
    const b = gremium("b", "Rat", { kommune: "Gemeinde B", mitglieder: [] });
    expect(gremienFuerBeratungen([a, b], [beratung("Rat")], "Gemeinde B").map((g) => g.id)).toEqual([
      "b",
    ]);
  });
});

describe("baueVorlageExtra", () => {
  it("liefert Dokumente, Beratungen und die passenden Gremien der Vorlage", () => {
    const extra = baueVorlageExtra({
      vorlage: VORLAGE,
      gremienDesPortals: [gremium("g1", "Ortsrat Probewiese"), gremium("g3", "Sportausschuss")],
      sitzungen: [],
      vorschauen: {},
      beschluss: undefined,
      heuteIso: "2026-09-24",
    });
    expect(extra.id).toBe("ahornfeld:10001");
    expect(extra.dokumente).toHaveLength(2);
    expect(extra.beratungen.map((b) => b.gremium)).toEqual(["Ortsrat Probewiese"]);
    expect(extra.gremien.map((g) => g.id)).toEqual(["g1"]);
    expect(extra.sitzungsTermine).toEqual({});
    expect(extra.kalenderTermine).toEqual({});
  });

  it("ohne festgestellten Beschluss steht kein Beschluss-Feld in der Antwort", () => {
    const extra = baueVorlageExtra({
      vorlage: VORLAGE,
      gremienDesPortals: [],
      sitzungen: [],
      vorschauen: {},
      beschluss: undefined,
      heuteIso: "2026-09-24",
    });
    expect("beschluss" in extra).toBe(false);
  });
});
