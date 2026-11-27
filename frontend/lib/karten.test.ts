import { describe, expect, it } from "vitest";
import { parseKarte, verbindeKarte, type KartenGebiet } from "./karten";

// Kleine, handgebaute Karte: zwei Flächen, eine Samtgemeinde mit Mitgliedern,
// eine Kreisebene, zwei nicht erfasste Nachbarn.
const KARTE: KartenGebiet = {
  v: 1,
  gebiet: "osnabrueck",
  quelle: "© GeoBasis-DE / BKG (2026)",
  breite: 1000,
  hoehe: 800,
  umriss: "M0,0L10,0L10,10Z",
  einheiten: [
    {
      facette: "Landkreis Osnabrück",
      typ: "kreis",
      ebene: "kreis",
      d: "M0,0",
      label: [5, 5],
      bbox: [0, 0, 100, 100],
      mitglieder: [],
    },
    { facette: "Melle", typ: "gemeinde", ebene: "einheit", d: "M1,1", label: [1, 1], bbox: [0, 0, 10, 10], mitglieder: [] },
    {
      facette: "Samtgemeinde Bersenbrück",
      typ: "samtgemeinde",
      ebene: "einheit",
      d: "M2,2",
      label: [2, 2],
      bbox: [10, 10, 20, 20],
      mitglieder: [
        { name: "Samtgemeinde Bersenbrück", verwaltung: true },
        { name: "Stadt Bersenbrück", ags: "03459005" },
        { name: "Gemeinde Ankum", ags: "03459001" },
      ],
    },
    // Eine Fläche, deren Facette (noch) nicht im Bestand ist
    { facette: "Glandorf", typ: "gemeinde", ebene: "einheit", d: "M3,3", label: [3, 3], bbox: [0, 0, 1, 1], mitglieder: [] },
  ],
  gemeinden: {
    "03459005": { name: "Bersenbrück", d: "M4,4", label: [4, 4], bbox: [11, 11, 15, 15] },
    "03459001": { name: "Ankum", d: "M5,5", label: [5, 5], bbox: [15, 15, 19, 19] },
  },
  umgebung: [{ name: "Landkreis Vechta", d: "M6,6" }],
  nah: [
    { ags: "03460002", name: "Damme", kreis: "Landkreis Vechta", d: "M7,7", label: [7, 7], bbox: [30, 30, 40, 40], grenzt: true },
    { ags: "05566012", name: "Lengerich", kreis: "Kreis Steinfurt", d: "M8,8", label: [8, 8], bbox: [50, 50, 60, 60], grenzt: false },
  ],
};

const KOMMUNEN = [
  { top: "Landkreis Osnabrück", mitglieder: [] },
  { top: "Melle", mitglieder: [] },
  { top: "Samtgemeinde Bersenbrück", mitglieder: ["Samtgemeinde Bersenbrück", "Stadt Bersenbrück"] },
  { top: "Bramsche", mitglieder: [] },
];

describe("verbindeKarte", () => {
  it("legt jede Kommune des Bestands auf ihre Fläche, die Kreisebene getrennt davon", () => {
    const m = verbindeKarte(KARTE, KOMMUNEN);
    expect(m.einheiten.map((e) => e.facette)).toEqual(["Melle", "Samtgemeinde Bersenbrück"]);
    expect(m.kreise.map((e) => e.facette)).toEqual(["Landkreis Osnabrück"]);
  });

  it("nennt Kommunen ohne Fläche, statt sie still wegzulassen", () => {
    expect(verbindeKarte(KARTE, KOMMUNEN).ohneFlaeche).toEqual(["Bramsche"]);
  });

  it("eine Fläche ohne Kommune im Bestand wird nicht wählbar", () => {
    const m = verbindeKarte(KARTE, KOMMUNEN);
    expect(m.einheiten.some((e) => e.facette === "Glandorf")).toBe(false);
  });

  it("Mitglieder sind erfasst, wenn der Bestand sie führt; die Verwaltungsebene hat keine Fläche", () => {
    const sg = verbindeKarte(KARTE, KOMMUNEN).einheiten.find(
      (e) => e.facette === "Samtgemeinde Bersenbrück"
    )!;
    expect(sg.mitglieder.map((m) => [m.name, m.erfasst, m.flaeche?.d ?? null])).toEqual([
      ["Samtgemeinde Bersenbrück", true, null],
      ["Stadt Bersenbrück", true, "M4,4"],
      ["Gemeinde Ankum", false, "M5,5"],
    ]);
  });

  it("ohne Aufschlüsselung im Bestand zeigt die Karte keine Mitglieder", () => {
    const m = verbindeKarte(KARTE, [{ top: "Samtgemeinde Bersenbrück", mitglieder: [] }]);
    expect(m.einheiten[0].mitglieder).toEqual([]);
  });

  it("Vorschlagsziele: Nachbarn und nicht erfasste Mitglieder, je mit Schlüssel und Unterzeile", () => {
    const ziele = verbindeKarte(KARTE, KOMMUNEN).vorschlag;
    expect(ziele.map((z) => [z.schluessel, z.name, z.unter, z.grenzt])).toEqual([
      ["vs:03459001", "Ankum", "Gemeinde in Samtgemeinde Bersenbrück", true],
      ["vs:03460002", "Damme", "Landkreis Vechta", true],
      ["vs:05566012", "Lengerich", "Kreis Steinfurt", false],
    ]);
  });

  it("ein Mitglied des Bestands ohne Fläche in der Kartendatei bleibt erfasst, statt zu verschwinden", () => {
    const vg: KartenGebiet = {
      ...KARTE,
      einheiten: [
        {
          facette: "Verwaltungsgemeinschaft Probekamp",
          typ: "verwaltungsgemeinschaft",
          ebene: "einheit",
          d: "M9,9",
          label: [9, 9],
          bbox: [0, 0, 9, 9],
          mitglieder: [
            { name: "Stadt Probekamp", ags: "03459005" },
            { name: "Gemeinde Fernau", ausserhalb: "Kreis Plön" },
          ],
        },
      ],
    };
    const e = verbindeKarte(vg, [
      { top: "Verwaltungsgemeinschaft Probekamp", mitglieder: ["Gemeinde Fernau", "Gemeinde Pappelau", "Stadt Probekamp"] },
    ]).einheiten[0];
    expect(e.mitglieder.map((m) => [m.name, m.erfasst, m.flaeche, m.ausserhalb])).toEqual([
      ["Stadt Probekamp", true, { d: "M4,4", label: [4, 4], bbox: [11, 11, 15, 15] }, null],
      ["Gemeinde Fernau", true, null, "Kreis Plön"],
      // Pappelau fehlt in der Kartendatei ganz (Karte älter als der Bestand)
      ["Gemeinde Pappelau", true, null, null],
    ]);
  });

  it("Mitglied-Schlüssel führen zur Samtgemeinde zurück", () => {
    const m = verbindeKarte(KARTE, KOMMUNEN);
    expect(m.topVon.get("gemeinde:Stadt Bersenbrück")).toBe("Samtgemeinde Bersenbrück");
  });
});

describe("parseKarte", () => {
  it("nimmt eine gültige Karte an", () => {
    expect(parseKarte(JSON.parse(JSON.stringify(KARTE)))?.einheiten).toHaveLength(4);
  });

  it("verwirft eine fremde Version und kaputte Grundform", () => {
    expect(parseKarte({ ...KARTE, v: 2 })).toBeNull();
    expect(parseKarte({ ...KARTE, einheiten: "x" })).toBeNull();
    expect(parseKarte(null)).toBeNull();
  });

  it("behält den Hinweis, wo ein Mitglied ohne Fläche liegt", () => {
    const roh = JSON.parse(JSON.stringify(KARTE));
    roh.einheiten[2].mitglieder.push({ name: "Gemeinde Fern", ausserhalb: "Kreis Plön" }, { name: "Gemeinde X", ausserhalb: 3 });
    const sg = parseKarte(roh)!.einheiten[2];
    expect(sg.mitglieder.slice(-2)).toEqual([{ name: "Gemeinde Fern", ausserhalb: "Kreis Plön" }, { name: "Gemeinde X" }]);
  });

  it("wirft einzelne kaputte Einträge raus, statt die ganze Karte zu verlieren", () => {
    const k = parseKarte({ ...KARTE, nah: [...KARTE.nah, { name: "ohne Pfad" }] });
    expect(k?.nah).toHaveLength(2);
  });
});
