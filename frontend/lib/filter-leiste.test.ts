import { describe, expect, it } from "vitest";
import { fensterVersatz, mitMehr, sucheKommunen, sucheOptionen, zeitraumKurz } from "./filter-leiste";
import { RANGE_PRESETS, presetFrom } from "./date-presets";
import type { FilterOption } from "./filter-sort";

describe("mitMehr", () => {
  it("nennt den ersten Wert und zählt den Rest", () => {
    expect(mitMehr(["Antrag", "Anfrage", "Bericht"])).toBe("Antrag +2");
  });

  it("nennt einen einzelnen Wert ohne Zusatz", () => {
    expect(mitMehr(["Antrag"])).toBe("Antrag");
  });
});

const opt = (name: string, stadt: string): FilterOption => ({ value: name, name, stadt, count: 1 });

describe("sucheOptionen", () => {
  const OPTIONEN = [
    opt("Fachbereich Städtebau", "Musterstadt"),
    opt("Bauamt", "Melle"),
    opt("Fachbereich Finanzen", "Melle"),
  ];

  it("findet Wortteile ohne Rücksicht auf Groß- und Kleinschreibung", () => {
    expect(sucheOptionen(OPTIONEN, "städte").map((o) => o.name)).toEqual(["Fachbereich Städtebau"]);
  });

  it("verlangt jedes Suchwort, in Name oder Kommune", () => {
    expect(sucheOptionen(OPTIONEN, "fachbereich melle").map((o) => o.name)).toEqual([
      "Fachbereich Finanzen",
    ]);
  });

  it("findet auch ohne Umlaute", () => {
    expect(sucheOptionen(OPTIONEN, "stadtebau").map((o) => o.name)).toEqual(["Fachbereich Städtebau"]);
  });

  it("gibt ohne Suchbegriff alles zurück", () => {
    expect(sucheOptionen(OPTIONEN, "  ")).toHaveLength(3);
  });
});

describe("zeitraumKurz", () => {
  const heute = new Date();

  it("sagt bei einer Zeitraum-Pille, dass es die letzten N bis heute sind", () => {
    const p = RANGE_PRESETS.find((r) => r.key === "3m")!;
    expect(zeitraumKurz(presetFrom(p, heute), "", heute)).toBe("letzte 3 Monate");
  });

  it("nennt einen frei gewählten Zeitraum mit seinen Grenzen", () => {
    expect(zeitraumKurz("2025-03", "2025-06", heute)).toBe("März 2025 – Juni 2025");
  });

  it("ist ohne Zeitraum leer", () => {
    expect(zeitraumKurz("", "", heute)).toBe("");
  });
});

describe("sucheKommunen", () => {
  const CHIPS = ["Bad Essen", "Georgsmarienhütte", "Hilter a.T.W.", "Samtgemeinde Lindental"];
  const MITGLIEDER: Record<string, string[]> = {
    "Samtgemeinde Lindental": ["Probehain", "Probeflur", "Hasenfeld", "Eichendorf"],
  };
  const membersOf = (k: string) => MITGLIEDER[k] ?? [];
  const namen = (suche: string) => sucheKommunen(CHIPS, suche, membersOf).map((t) => t.kommune);

  it("findet Wortteile ohne Rücksicht auf Groß- und Kleinschreibung und Umlaute", () => {
    expect(namen("georgsmarienhutte")).toEqual(["Georgsmarienhütte"]);
    expect(namen("HILTER")).toEqual(["Hilter a.T.W."]);
  });

  it("findet eine Samtgemeinde über ihre Mitgliedsgemeinde und nennt sie", () => {
    expect(sucheKommunen(CHIPS, "eichendorf", membersOf)).toEqual([
      { kommune: "Samtgemeinde Lindental", ueber: ["Eichendorf"] },
    ]);
  });

  it("nennt keine Mitglieder, wenn der Name selbst passt", () => {
    expect(sucheKommunen(CHIPS, "lindental", membersOf)).toEqual([
      { kommune: "Samtgemeinde Lindental", ueber: [] },
    ]);
  });

  it("versteht „SG“ als Samtgemeinde", () => {
    expect(namen("sg lindental")).toEqual(["Samtgemeinde Lindental"]);
  });

  it("sucht Mitgliedsgemeinden erst ab drei Zeichen, sonst trifft ein Buchstabe jede", () => {
    expect(namen("ha")).toEqual([]);
    expect(namen("has")).toEqual(["Samtgemeinde Lindental"]);
  });
});

describe("fensterVersatz", () => {
  // Leiste von 20 bis 1000, Fenster 400 breit, Zoom 1.
  const leiste = { left: 20, right: 1000 };

  it("hängt das Fenster an die linke Kante seines Knopfs", () => {
    expect(fensterVersatz({ knopf: { left: 300, right: 450 }, leiste, breite: 400, rechtsbuendig: false, zoom: 1 })).toBe(0);
  });

  it("richtet ein rechtsbündiges Fenster an der rechten Knopfkante aus", () => {
    expect(fensterVersatz({ knopf: { left: 700, right: 900 }, leiste, breite: 400, rechtsbuendig: true, zoom: 1 })).toBe(-200);
  });

  it("schiebt ein Fenster, das rechts aus der Leiste liefe, nach links", () => {
    expect(fensterVersatz({ knopf: { left: 800, right: 950 }, leiste, breite: 400, rechtsbuendig: false, zoom: 1 })).toBe(-200);
  });

  it("schiebt ein rechtsbündiges Fenster vorn in der Zeile nach rechts in die Leiste", () => {
    expect(fensterVersatz({ knopf: { left: 30, right: 200 }, leiste, breite: 400, rechtsbuendig: true, zoom: 1 })).toBe(-10);
  });

  it("rechnet Bildschirm-Pixel in CSS-Pixel um", () => {
    expect(fensterVersatz({ knopf: { left: 800, right: 950 }, leiste, breite: 400, rechtsbuendig: false, zoom: 2 })).toBe(-100);
  });

  it("lässt ein Fenster, das breiter ist als die Leiste, an deren linker Kante beginnen", () => {
    expect(fensterVersatz({ knopf: { left: 300, right: 450 }, leiste: { left: 20, right: 320 }, breite: 400, rechtsbuendig: false, zoom: 1 })).toBe(-280);
  });
});
