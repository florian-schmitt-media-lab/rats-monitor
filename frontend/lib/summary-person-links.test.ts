import { describe, it, expect } from "vitest";
import { parseBold } from "./parse-bold";
import {
  buildPersonLookup,
  annotateSummary,
  buildSummarySegmentsMap,
} from "./summary-person-links";
import type { PersonIndexEntry } from "./personen";

function P(over: Partial<PersonIndexEntry> = {}): PersonIndexEntry {
  return {
    canonical_id: "p-000000000001",
    name: "Anna Weber",
    fraktionen: ["CDU"],
    kommunen: ["Melle"],
    hat_foto: false,
    ...over,
  };
}

// Kurz-Helfer: Index -> Lookup -> annotate in einer Stadt.
function annotate(text: string, index: PersonIndexEntry[], stadt = "Melle") {
  return annotateSummary(text, stadt, buildPersonLookup(index));
}

describe("annotateSummary — Grundfall", () => {
  it("verlinkt einen Namen und haengt den Fraktions-Zusatz an", () => {
    const segs = annotate("Anna Weber beantragt.", [P({ canonical_id: "p-1" })]);
    expect(segs[0]).toEqual({
      text: "Anna Weber",
      bold: false,
      personId: "p-1",
      fraktionZusatz: "CDU",
    });
    expect(segs[1]).toEqual({ text: " beantragt.", bold: false });
  });
});

describe("Fraktions-Zusatz-Unterdrueckung", () => {
  it("unterdrueckt den Zusatz, wenn die Fraktion schon im Text steht", () => {
    const segs = annotate("Anna Weber (CDU) beantragt.", [P({ canonical_id: "p-1" })]);
    expect(segs[0].personId).toBe("p-1");
    expect(segs[0].fraktionZusatz).toBeUndefined();
  });

  it("prueft das Vorkommen umlaut-tolerant (Grüne vs. Grünen)", () => {
    const idx = [P({ canonical_id: "p-1", name: "Jörg Berg", fraktionen: ["Grüne"] })];
    const segs = annotate("Jörg Berg von den Grünen fordert.", idx);
    expect(segs[0].personId).toBe("p-1");
    expect(segs[0].fraktionZusatz).toBeUndefined();
  });
});

describe("mehrfaches Vorkommen", () => {
  it("Zusatz nur beim ersten Treffer, beide verlinkt", () => {
    const idx = [P({ canonical_id: "p-1" })];
    const segs = annotate("Anna Weber und spaeter nochmal Anna Weber.", idx);
    const links = segs.filter((s) => s.personId === "p-1");
    expect(links).toHaveLength(2);
    expect(links[0].fraktionZusatz).toBe("CDU");
    expect(links[1].fraktionZusatz).toBeUndefined();
  });
});

describe("Wortgrenzen (Teilstring-/Genitiv-Schutz)", () => {
  it("matcht keinen Namen als Praefix eines laengeren Wortes", () => {
    const idx = [P({ canonical_id: "p-1", name: "Klaus Müller" })];
    const segs = annotate("Klaus Müllermann wohnt hier.", idx);
    expect(segs.every((s) => s.personId === undefined)).toBe(true);
    expect(segs).toEqual(parseBold("Klaus Müllermann wohnt hier."));
  });

  it("matcht nicht in einen Bindestrich-Doppelnamen hinein (Weber-Schmidt)", () => {
    const idx = [P({ canonical_id: "p-1", name: "Anna Weber" })];
    const segs = annotate("Der Antrag von Anna Weber-Schmidt wurde beschlossen.", idx);
    expect(segs.every((s) => s.personId === undefined)).toBe(true);
  });

  it("matcht den Genitiv nicht (Mustermanns)", () => {
    const idx = [P({ canonical_id: "p-1", name: "Erika Mustermann" })];
    const segs = annotate("Erika Mustermanns Antrag laeuft.", idx);
    expect(segs.every((s) => s.personId === undefined)).toBe(true);
  });
});

describe("Wortgrenzen links und bei Sonderzeichen", () => {
  it("matcht nicht als Endung eines laengeren Wortes (ÖAnna Weber, 2Anna Weber)", () => {
    const idx = [P({ canonical_id: "p-1", name: "Anna Weber" })];
    for (const text of ["ÖAnna Weber kommt.", "2Anna Weber kommt.", "Groß-Anna Weber kommt."]) {
      expect(annotate(text, idx).every((s) => s.personId === undefined)).toBe(true);
    }
  });

  it("matcht nach Satzzeichen, Klammer und Anführung", () => {
    const idx = [P({ canonical_id: "p-1", name: "Anna Weber" })];
    for (const text of ["(Anna Weber) kommt.", "„Anna Weber“ kommt.", "Frau Anna Weber, CDU."]) {
      expect(annotate(text, idx).some((s) => s.personId === "p-1")).toBe(true);
    }
  });

  it("matcht direkt vor und nach einem Zeichen außerhalb der BMP", () => {
    const idx = [P({ canonical_id: "p-1", name: "Anna Weber" })];
    const segs = annotate("👍Anna Weber👍", idx);
    expect(segs.find((s) => s.personId === "p-1")?.text).toBe("Anna Weber");
  });

  it("findet einen Namen hinter einem gescheiterten Treffer desselben Namens", () => {
    const idx = [P({ canonical_id: "p-1", name: "Anna Weber" })];
    const segs = annotate("Anna Weber-Schmidt und Anna Weber stimmen zu.", idx);
    expect(segs.filter((s) => s.personId === "p-1")).toHaveLength(1);
  });
});

// Der Lookup entsteht auf jeder frischen Instanz und nach jedem TTL-Wechsel
// des Personen-Index neu, VOR dem ersten Byte der Vorlagenseite. Bis
// 2026-09-24 kompilierte er je Person eine Unicode-Regex: 0,9 s lokal bei
// ~7.000 Personen, auf Vercel ~4 s der 6-7 s einer kalten Vorlagenseite.
describe("buildPersonLookup bleibt billig", () => {
  it("baut 7.000 Personen in weit unter einer Sekunde", () => {
    const idx = Array.from({ length: 7000 }, (_, i) =>
      P({ canonical_id: `p-${i}`, name: `Vorname${i} Nachname${i}`, kommunen: [`Stadt${i % 60}`] })
    );
    const start = performance.now();
    buildPersonLookup(idx);
    expect(performance.now() - start).toBeLessThan(250);
  });
});

describe("ueberlappende Namen — laengster gewinnt", () => {
  it("verlinkt den laengeren Namen, nicht seinen Praefix", () => {
    const idx = [
      P({ canonical_id: "p-kurz", name: "Klaus Peter" }),
      P({ canonical_id: "p-lang", name: "Klaus Peter Schmidt" }),
    ];
    const segs = annotate("Klaus Peter Schmidt reicht ein.", idx);
    const link = segs.find((s) => s.personId);
    expect(link?.personId).toBe("p-lang");
    expect(link?.text).toBe("Klaus Peter Schmidt");
    expect(segs.some((s) => s.personId === "p-kurz")).toBe(false);
  });
});

describe("Homonyme in derselben Stadt", () => {
  it("verwirft beide Kandidaten (nie falsch verlinken)", () => {
    const idx = [
      P({ canonical_id: "p-1", name: "Anna Weber", kommunen: ["Melle"] }),
      P({ canonical_id: "p-2", name: "Anna Weber", kommunen: ["Melle"] }),
    ];
    const segs = annotate("Anna Weber beantragt.", idx);
    expect(segs.every((s) => s.personId === undefined)).toBe(true);
  });
});

describe("Fraktion je Person", () => {
  it("nimmt fraktion_je_kommune[stadt] vor der Ein-Fraktion-Regel", () => {
    const idx = [
      P({
        canonical_id: "p-1",
        fraktionen: ["SPD", "CDU"],
        kommunen: ["Melle", "Musterstadt"],
        fraktion_je_kommune: { Melle: "SPD", Musterstadt: "CDU" },
      }),
    ];
    expect(annotate("Anna Weber.", idx, "Melle")[0].fraktionZusatz).toBe("SPD");
  });

  it("faellt ohne fraktion_je_kommune auf die einzige Fraktion zurueck", () => {
    const idx = [P({ canonical_id: "p-1", fraktionen: ["FDP"], fraktion_je_kommune: undefined })];
    expect(annotate("Anna Weber.", idx)[0].fraktionZusatz).toBe("FDP");
  });

  it("kein Zusatz bei 0 oder >1 Fraktionen ohne fraktion_je_kommune (Person bleibt verlinkt)", () => {
    const keine = [P({ canonical_id: "p-1", fraktionen: [] })];
    const s0 = annotate("Anna Weber.", keine)[0];
    expect(s0.personId).toBe("p-1");
    expect(s0.fraktionZusatz).toBeUndefined();

    const mehr = [P({ canonical_id: "p-2", fraktionen: ["SPD", "CDU"] })];
    const s2 = annotate("Anna Weber.", mehr)[0];
    expect(s2.personId).toBe("p-2");
    expect(s2.fraktionZusatz).toBeUndefined();
  });
});

describe("Bold-Grenzen", () => {
  it("verwirft einen Treffer, der eine Fett-Segmentgrenze kreuzt", () => {
    const idx = [P({ canonical_id: "p-1" })];
    const text = "Anna **Weber** beantragt.";
    const segs = annotate(text, idx);
    expect(segs.every((s) => s.personId === undefined)).toBe(true);
    expect(segs).toEqual(parseBold(text));
  });

  it("verlinkt innerhalb eines Fett-Segments (bold bleibt erhalten)", () => {
    const idx = [P({ canonical_id: "p-1" })];
    const segs = annotate("**Anna Weber** beantragt.", idx);
    const link = segs.find((s) => s.personId === "p-1");
    expect(link).toMatchObject({ text: "Anna Weber", bold: true, fraktionZusatz: "CDU" });
  });
});

describe("Degradation identisch zu parseBold", () => {
  it("leerer Text -> parseBold-Ausgabe", () => {
    const idx = [P()];
    expect(annotate("", idx)).toEqual(parseBold(""));
  });

  it("leere Kandidatenliste -> parseBold-Ausgabe", () => {
    const text = "Ein **fetter** Satz ohne Namen.";
    expect(annotateSummary(text, "Melle", buildPersonLookup([]))).toEqual(parseBold(text));
  });

  it("Stadt ohne Kandidaten -> parseBold-Ausgabe", () => {
    const idx = [P({ kommunen: ["Musterstadt"] })];
    const text = "Anna Weber beantragt.";
    expect(annotate(text, idx, "Melle")).toEqual(parseBold(text));
  });
});

describe("buildSummarySegmentsMap", () => {
  const V = (over: Record<string, unknown>) => ({
    id: "melle:1",
    stadt: "Melle",
    kommune: "Samtgemeinde Melle",
    kurzzusammenfassung: "Anna Weber beantragt.",
    ...over,
  }) as never;

  it("mappt nur Vorlagen mit kurzzusammenfassung, Join ueber stadt", () => {
    const lookup = buildPersonLookup([P({ canonical_id: "p-1" })]);
    const vorlagen = [
      V({ id: "melle:1" }),
      V({ id: "melle:2", kurzzusammenfassung: null }),
      V({ id: "melle:3", kurzzusammenfassung: "   " }),
    ];
    const map = buildSummarySegmentsMap(vorlagen, lookup);
    expect(Object.keys(map)).toEqual(["melle:1"]);
    expect(map["melle:1"][0].personId).toBe("p-1");
  });

  it("laesst Summaries ohne Personen-Link weg (Client rendert per parseBold identisch)", () => {
    const lookup = buildPersonLookup([P({ canonical_id: "p-1" })]);
    const vorlagen = [
      V({ id: "melle:1" }),
      V({ id: "melle:4", kurzzusammenfassung: "Ein Satz ganz ohne Namen." }),
    ];
    const map = buildSummarySegmentsMap(vorlagen, lookup);
    expect(Object.keys(map)).toEqual(["melle:1"]);
  });

  it("verlinkt NICHT ueber kommune (Personen tragen nur die Portal-Stadt)", () => {
    // stadt weicht von kommune ab (Samtgemeinde-Split) -> Match nur ueber stadt.
    const lookup = buildPersonLookup([P({ canonical_id: "p-1", kommunen: ["Melle"] })]);
    const map = buildSummarySegmentsMap(
      [V({ id: "melle:1", stadt: "Melle", kommune: "Samtgemeinde Melle" })],
      lookup
    );
    expect(map["melle:1"][0].personId).toBe("p-1");
  });

  it("memoisiert: gleiche Lookup-Referenz + gleicher Text -> identische Segment-Referenz", () => {
    const lookup = buildPersonLookup([P({ canonical_id: "p-1" })]);
    const vorlagen = [V({ id: "melle:1" })];
    const a = buildSummarySegmentsMap(vorlagen, lookup)["melle:1"];
    const b = buildSummarySegmentsMap(vorlagen, lookup)["melle:1"];
    expect(a).toBe(b);
  });
});

describe("Amt schlaegt Fraktion", () => {
  // Bei einem Spitzenamt oder dem Ratsvorsitz sagt das Amt mehr als die
  // Fraktion — bei Gesa Tiedemann stuende sonst "(ohne Fraktion)" im Text.
  const OB = (over: Partial<PersonIndexEntry> = {}) =>
    P({
      canonical_id: "p-ob",
      name: "Gesa Tiedemann",
      fraktionen: ["ohne Fraktion"],
      kommunen: ["Musterstadt"],
      aemter_je_kommune: { Musterstadt: { amt: "Bürgermeisterin", rang: 1 } },
      ...over,
    });

  it("nennt das Spitzenamt statt der Fraktion", () => {
    const segs = annotate("Gesa Tiedemann erklärt.", [OB()], "Musterstadt");
    expect(segs[0].fraktionZusatz).toBe("Bürgermeisterin");
  });

  it("laesst es bei der Fraktion, wenn das Amt nur ein Ausschussvorsitz ist", () => {
    const segs = annotate(
      "Anna Weber beantragt.",
      [P({ canonical_id: "p-1", aemter_je_kommune: { Melle: { amt: "Ausschussvorsitzende", rang: 5 } } })],
    );
    expect(segs[0].fraktionZusatz).toBe("CDU");
  });

  it("unterdrueckt den Zusatz, wenn das Amt schon im Text steht", () => {
    const segs = annotate(
      "Bürgermeisterin Gesa Tiedemann erklärt.",
      [OB()],
      "Musterstadt",
    );
    expect(segs[1].personId).toBe("p-ob");
    expect(segs[1].fraktionZusatz).toBeUndefined();
  });

  it("gilt nur in der Kommune, in der die Person das Amt hat", () => {
    const segs = annotate(
      "Gesa Tiedemann erklärt.",
      [OB({ kommunen: ["Musterstadt", "Melle"], fraktionen: ["CDU"] })],
      "Melle",
    );
    expect(segs[0].fraktionZusatz).toBe("CDU");
  });
});
