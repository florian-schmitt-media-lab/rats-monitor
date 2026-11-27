import { describe, it, expect } from "vitest";
import {
  groupByKommune,
  ortszeile,
  personenListe,
  type PersonIndexEntry,
  type PersonMitgliedschaft,
} from "./personen";
import { gemeindeSchluessel } from "./preferences";

// Ein Amtsportal trägt die Gremien mehrerer Gemeinden. Der Personen-Index kannte
// bis 2026-08-26 nur den Portalnamen — wer sein Gebiet auf eine einzelne
// Mitgliedsgemeinde eingrenzte, sah dort gar keine Mandatsträger.

function IX(over: Partial<PersonIndexEntry>): PersonIndexEntry {
  return {
    canonical_id: "p-" + (over.name ?? "x").replace(/\W/g, "").toLowerCase(),
    name: "Jan Albers",
    fraktionen: [],
    kommunen: ["Amt Beispielheide"],
    hat_foto: false,
    ...over,
  };
}

const beispielsand = new Set([gemeindeSchluessel("Gemeinde Beispielsand")]);

describe("Gebiets-Filter über die Mitgliedsgemeinde", () => {
  it("findet die Person unter ihrer Gemeinde", () => {
    const e = IX({ gemeinden: ["Gemeinde Beispielsand"] });
    expect(personenListe([e], { gebiet: beispielsand })).toEqual([e]);
  });

  it("lässt eine Person anderer Gemeinde draußen", () => {
    const e = IX({ name: "Antje Lorenz", gemeinden: ["Gemeinde Musterkate"] });
    expect(personenListe([e], { gebiet: beispielsand })).toEqual([]);
  });

  it("genügt EINE passende Gemeinde von mehreren", () => {
    const e = IX({ gemeinden: ["Gemeinde Beispielsand", "Gemeinde Musterkate"] });
    expect(personenListe([e], { gebiet: beispielsand })).toEqual([e]);
  });

  it("findet die Person weiterhin über das ganze Amt", () => {
    // Additiv, nicht ersetzend: die bisherige Auswahl darf sich nicht ändern.
    const e = IX({ gemeinden: ["Gemeinde Beispielsand"] });
    expect(personenListe([e], { gebiet: new Set(["Amt Beispielheide"]) })).toEqual([e]);
  });

  it("verhält sich ohne das Feld wie vor der Änderung (Alt-Index)", () => {
    const e = IX({});
    expect(personenListe([e], { gebiet: beispielsand })).toEqual([]);
    expect(personenListe([e], { gebiet: new Set(["Amt Beispielheide"]) })).toEqual([e]);
  });
});

describe("ortszeile", () => {
  it("nennt die Gemeinde, wenn es genau eine gibt", () => {
    expect(ortszeile(IX({ gemeinden: ["Gemeinde Beispielsand"] }))).toBe("Gemeinde Beispielsand");
  });

  it("fällt bei mehreren Gemeinden auf das Amt zurück", () => {
    // „Gemeinde Beispielsand" allein wäre falsch, beide nebeneinander zu lang —
    // das Amt ist die Aussage, die für alle stimmt. Die Gemeinden stehen im
    // Dossier an den Gremien.
    expect(ortszeile(IX({ gemeinden: ["Gemeinde Beispielsand", "Gemeinde Musterkate"] }))).toBe(
      "Amt Beispielheide"
    );
  });

  it("nennt ohne Gemeinde die Kommune", () => {
    expect(ortszeile(IX({ kommunen: ["Melle"] }))).toBe("Melle");
  });

  it("bleibt leer, wenn der Eintrag gar nichts trägt", () => {
    expect(ortszeile(IX({ kommunen: [], gemeinden: [] }))).toBe("");
  });
});

describe("Suche über die Gemeinde", () => {
  it("findet die Mitglieder einer Gemeinde über deren Namen", () => {
    // „Beispielsand" ist für den zuständigen Redakteur der naheliegende Suchbegriff;
    // in `kommunen` steht nur das Amt.
    const e = IX({ gemeinden: ["Gemeinde Beispielsand"] });
    expect(personenListe([e], { query: "Beispielsand" })).toEqual([e]);
  });
});

describe("Gremien-Tabelle des Dossiers", () => {
  function M(over: Partial<PersonMitgliedschaft>): PersonMitgliedschaft {
    return {
      slug: "beispielheide",
      stadt: "Amt Beispielheide",
      gremium_id: "beispielheide:31",
      gremium_name: "Gemeindevertretung",
      gremium_art: null,
      rolle: null,
      fraktion: null,
      von: null,
      bis: null,
      wahlperiode: null,
      stimmrecht: null,
      aktuell: true,
      ...over,
    };
  }

  it("überschreibt die Amts-Überschrift mit der Gemeinde", () => {
    // Sonst stünden drei Gemeindevertretungen unter einer Überschrift
    // „Amt Beispielheide" und wären nicht auseinanderzuhalten.
    const grp = groupByKommune([
      M({ kommune: "Gemeinde Beispielsand" }),
      M({ gremium_id: "beispielheide:32", kommune: "Gemeinde Musterkate" }),
    ]);
    expect(grp.map((g) => g.stadt)).toEqual(["Gemeinde Beispielsand", "Gemeinde Musterkate"]);
  });

  it("behält das Amt für seine eigenen Gremien", () => {
    const grp = groupByKommune([M({ gremium_name: "Amtsausschuss" })]);
    expect(grp.map((g) => g.stadt)).toEqual(["Amt Beispielheide"]);
  });

  it("fasst zwei Gremien derselben Gemeinde zusammen", () => {
    const grp = groupByKommune([
      M({ kommune: "Gemeinde Beispielsand" }),
      M({ gremium_id: "beispielheide:32", gremium_name: "Bauausschuss", kommune: "Gemeinde Beispielsand" }),
    ]);
    expect(grp).toHaveLength(1);
    expect(grp[0].items).toHaveLength(2);
  });
});

describe("ortszeile: das Amt ist keine Gemeinde", () => {
  it("nennt die Gemeinde, auch wenn das Amt danebensteht", () => {
    // Vier der acht Portale setzen `kommune` auch an ihren AMTS-Gremien
    // (Amtsausschuss); dort steht dann der Amtsname in `gemeinden`. Ohne diese
    // Regel verdeckte er bei 145 Personen ihre einzige echte Gemeinde.
    const e = IX({
      kommunen: ["Amt Beispielweide"],
      gemeinden: ["Amt Beispielweide", "Stadt Kleeau"],
    });
    expect(ortszeile(e)).toBe("Stadt Kleeau");
  });

  it("fällt auf das Amt zurück, wenn es die einzige Angabe ist", () => {
    const e = IX({ kommunen: ["Amt Beispielweide"], gemeinden: ["Amt Beispielweide"] });
    expect(ortszeile(e)).toBe("Amt Beispielweide");
  });

  it("bleibt beim Amt, wenn zwei echte Gemeinden übrig sind", () => {
    const e = IX({
      kommunen: ["Amt Probeacker"],
      gemeinden: ["Amt Probeacker", "Gemeinde Wiesenhof", "Gemeinde Probestrand"],
    });
    expect(ortszeile(e)).toBe("Amt Probeacker");
  });
});
