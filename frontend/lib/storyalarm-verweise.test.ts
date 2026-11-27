import { describe, expect, it } from "vitest";
import { HEUTE_KASTEN, heuteFunde, hinweisKopf, verweisFunde, type IndexEintrag } from "./storyalarm";

function eintrag(id: string, extra: Partial<IndexEintrag> = {}): IndexEintrag {
  return {
    id,
    slug: "melle",
    gebiet: "osnabrueck",
    kategorie: "geld",
    signale: ["kostensprung"],
    staerke: "stark",
    titel: `Titel ${id}`,
    kurz: "",
    gefunden_am: "2026-09-21",
    bestand: true,
    herkunft: "testlauf",
    ...extra,
  };
}

describe("verweisFunde: Querverweis einer Seite auf Funde", () => {
  const index = [
    eintrag("f-000000000001", { gefunden_am: "2026-09-21", titel: "Älterer Fund" }),
    eintrag("f-000000000002", { gefunden_am: "2026-10-10", titel: "Neuer Fund", kategorie: "aufsicht" }),
  ];

  it("liefert die Funde, die auf die Kennung zeigen, neu gefundene zuerst", () => {
    const verweise = { "melle:9100666": ["f-000000000001", "f-000000000002"] };
    const funde = verweisFunde(index, verweise, ["melle:9100666"]);
    expect(funde.map((f) => f.titel)).toEqual(["Neuer Fund", "Älterer Fund"]);
    expect(funde[0]).toMatchObject({ id: "f-000000000002", kategorie: "aufsicht", herkunft: "testlauf" });
  });

  it("nimmt mehrere Kennungen derselben Sache (zusammengeführtes Profil), jeden Fund einmal", () => {
    const verweise = { "p-alt": ["f-000000000001"], "p-neu": ["f-000000000001", "f-000000000002"] };
    expect(verweisFunde(index, verweise, ["p-neu", "p-alt"]).map((f) => f.id)).toEqual([
      "f-000000000002",
      "f-000000000001",
    ]);
  });

  it("schweigt über Fund-Ids, die der Index nicht kennt, und ohne Verweis", () => {
    expect(verweisFunde(index, { x: ["f-0000000000ff"] }, ["x"])).toEqual([]);
    expect(verweisFunde(index, { x: ["f-000000000001"] }, ["y"])).toEqual([]);
    expect(verweisFunde(index, undefined, ["x"])).toEqual([]);
    expect(verweisFunde([], { x: ["f-000000000001"] }, ["x"])).toEqual([]);
  });

  it("gibt nur die schlanken Felder weiter, nicht den ganzen Indexeintrag", () => {
    const voll = eintrag("f-000000000003", { kurz: "lang …", person_ids: ["p1"], satz: "wörtlich" });
    const [f] = verweisFunde([voll], { x: ["f-000000000003"] }, ["x"]);
    expect(Object.keys(f).sort()).toEqual(
      ["bestand", "gefunden_am", "herkunft", "id", "kategorie", "staerke", "titel"].sort(),
    );
  });
});

describe("heuteFunde: Kasten auf Heute", () => {
  // Test-Abdeckung statt der aus dem Katalog.
  const abdeckung = { osnabrueck: ["melle"] };
  const index = [
    eintrag("f-000000000001", { bestand: true, gefunden_am: "2026-10-11" }),
    eintrag("f-000000000002", { bestand: false, herkunft: "nachtlauf", gefunden_am: "2026-10-10" }),
    eintrag("f-000000000003", { bestand: false, herkunft: "nachtlauf", gefunden_am: "2026-10-11" }),
    // 14 Kalendertage einschließlich heute: 29.09. bis 12.10.
    eintrag("f-000000000004", { bestand: false, herkunft: "nachtlauf", gefunden_am: "2026-09-29" }),
    eintrag("f-000000000005", { bestand: false, herkunft: "nachtlauf", gefunden_am: "2026-09-28" }),
    eintrag("f-000000000006", { bestand: false, slug: "nordhorn", gebiet: "emsland", gefunden_am: "2026-10-11" }),
  ];

  it("zeigt die Nachtlauf-Funde der letzten 14 Tage aus dem abgedeckten Gebiet, neueste zuerst", () => {
    expect(heuteFunde(index, "osnabrueck", "2026-10-12", abdeckung).map((f) => f.id)).toEqual([
      "f-000000000003",
      "f-000000000002",
      "f-000000000004",
    ]);
  });

  it("zeigt nichts in einem Gebiet ohne Storyalarm, auch wenn dort ein Fund läge", () => {
    expect(heuteFunde(index, "emsland", "2026-10-12", abdeckung)).toEqual([]);
  });

  it("zeigt nichts, solange keine Abdeckung eingetragen ist", () => {
    expect(heuteFunde(index, "osnabrueck", "2026-10-12", {})).toEqual([]);
  });

  it("zeigt nichts ohne gültiges Datum", () => {
    expect(heuteFunde(index, "osnabrueck", "", abdeckung)).toEqual([]);
  });
});

describe("Wortlaut der Hinweise", () => {
  it("nennt bei einem Fund nur das Etikett vor dem Titel, bei mehreren die Zahl", () => {
    expect(hinweisKopf(1)).toBe("Storyalarm:");
    expect(hinweisKopf(2)).toBe("Storyalarm: 2 Funde");
  });

  it("überschreibt den Kasten auf Heute mit Name und Zeitraum", () => {
    expect(HEUTE_KASTEN.titel).toBe("Storyalarm");
    expect(HEUTE_KASTEN.zeitraum).toBe("Neu in den letzten 14 Tagen");
    expect(HEUTE_KASTEN.alle).toBe("Alle Funde im Storyalarm");
  });
});
