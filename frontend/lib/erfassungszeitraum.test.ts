import { describe, it, expect } from "vitest";
import {
  archivKachelText,
  archivKarte,
  archivSatz,
  erfassungProKommune,
  monatText,
  zeitraumFuerGebiet,
} from "./erfassungszeitraum";

const HEUTE = "2026-08-26";

const v = (stadt: string, freigabedatum: string) => ({
  slug: "x",
  stadt,
  freigabedatum,
});

describe("erfassungProKommune", () => {
  it("nennt je Kommune den Monat, in dem ihr Bestand beginnt", () => {
    const stand = erfassungProKommune(
      [
        v("Melle", "2025-08-04"),
        v("Melle", "2025-08-19"),
        v("Melle", "2025-08-27"),
        v("Melle", "2026-03-02"),
      ],
      [],
      HEUTE
    );
    expect(stand["Melle"]).toBe("2025-08");
  });
});

describe("erfassungProKommune, Ausreißer", () => {
  it("lässt eine einzelne Alt-Sitzung den Beginn nicht vorziehen", () => {
    const alt = { slug: "x", stadt: "Melle", sitzungsdatum: "2023-12-05" };
    const stand = erfassungProKommune(
      [v("Melle", "2025-08-04"), v("Melle", "2025-08-19"), v("Melle", "2025-08-27")],
      [alt],
      HEUTE
    );
    expect(stand["Melle"]).toBe("2025-08");
  });

  it("zählt Sitzungen mit, wenn eine Kommune gar keine Vorlagen hat", () => {
    const s = (sitzungsdatum: string) => ({
      slug: "probemark",
      stadt: "Amt Probemark",
      sitzungsdatum,
    });
    const stand = erfassungProKommune(
      [],
      [s("2025-09-02"), s("2025-09-14"), s("2025-09-30"), s("2026-04-02")],
      HEUTE
    );
    expect(stand["Amt Probemark"]).toBe("2025-09");
  });

  it("ignoriert künftige Sitzungstermine", () => {
    const s = (sitzungsdatum: string) => ({ slug: "x", stadt: "Melle", sitzungsdatum });
    const stand = erfassungProKommune([], [s("2027-01-05"), s("2027-01-06"), s("2027-01-07")], HEUTE);
    expect(stand["Melle"]).toBeUndefined();
  });
});

describe("zeitraumFuerGebiet", () => {
  const stand = {
    Melle: "2025-08",
    Musterstadt: "2025-07",
    Bramsche: "2025-09",
    Probewiese: "2025-11",
  };

  it("nennt den typischen Beginn des Gebiets, nicht seinen frühesten Rand", () => {
    const z = zeitraumFuerGebiet(stand, ["Melle", "Musterstadt", "Bramsche", "Probewiese"]);
    expect(z?.seit).toBe("2025-08");
    expect(z?.archiv).toEqual([]);
  });

  it("weist eine Kommune mit Archiv gesondert aus", () => {
    const z = zeitraumFuerGebiet(
      { ...stand, Musterstadt: "2019-03" },
      ["Melle", "Musterstadt", "Bramsche", "Probewiese"]
    );
    expect(z?.seit).toBe("2025-08");
    expect(z?.archiv).toEqual([{ kommune: "Musterstadt", seit: "2019-03" }]);
  });

  it("gilt ein paar Monate Streuung nicht als Archiv", () => {
    const z = zeitraumFuerGebiet({ ...stand, Musterstadt: "2025-03" }, [
      "Melle",
      "Musterstadt",
      "Bramsche",
      "Probewiese",
    ]);
    expect(z?.archiv).toEqual([]);
  });

  it("gibt null zurück, wenn das Gebiet nichts Erfasstes hat", () => {
    expect(zeitraumFuerGebiet(stand, ["Haselünne", "Papenburg"])).toBeNull();
  });
});

describe("monatText", () => {
  it("schreibt den Monat aus", () => {
    expect(monatText("2025-08")).toBe("August 2025");
    expect(monatText("2019-03")).toBe("März 2019");
  });

  it("gibt Unbrauchbares unverändert zurück", () => {
    expect(monatText("kaputt")).toBe("kaputt");
  });
});

describe("archivSatz", () => {
  it("nennt eine Kommune mit ihrem Startmonat", () => {
    expect(archivSatz([{ kommune: "Musterstadt", seit: "2019-03" }])).toBe(
      "Musterstadt reicht zurück bis März 2019."
    );
  });

  it("reiht mehrere aneinander, ohne sich zu wiederholen", () => {
    expect(
      archivSatz([
        { kommune: "Musterstadt", seit: "2019-03" },
        { kommune: "Melle", seit: "2022-01" },
      ])
    ).toBe("Musterstadt reicht zurück bis März 2019, Melle bis Januar 2022.");
  });
});

describe("archivKarte", () => {
  const zeitraum = {
    seit: "2025-08",
    archiv: [
      { kommune: "Musterstadt", seit: "2019-03" },
      { kommune: "Melle", seit: "2022-01" },
    ],
  };

  it("schlägt je Kommune ihren Archiv-Beginn nach", () => {
    const karte = archivKarte(zeitraum);
    expect(karte["Musterstadt"]).toBe("2019-03");
    expect(karte["Melle"]).toBe("2022-01");
  });

  it("kennt eine Kommune ohne Archiv nicht", () => {
    expect(archivKarte(zeitraum)["Bramsche"]).toBeUndefined();
  });

  it("bleibt leer, wenn es keinen Zeitraum gibt", () => {
    expect(archivKarte(null)).toEqual({});
    expect(archivKarte({ seit: "2025-08", archiv: [] })).toEqual({});
  });
});

describe("archivKachelText", () => {
  it("nennt den ausgeschriebenen Monat", () => {
    expect(archivKachelText("2019-03")).toBe("Archiv zurück bis März 2019");
  });

  it("gibt für nichts auch nichts zurück", () => {
    expect(archivKachelText(undefined)).toBeNull();
  });
});
