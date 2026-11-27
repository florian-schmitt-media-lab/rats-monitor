import { describe, expect, it } from "vitest";
import { normiere, sucheFremd, sucheImGebiet } from "./gebiet-suche";

const KOMMUNEN = [
  { top: "Landkreis Osnabrück", mitglieder: [] },
  { top: "Melle", mitglieder: [] },
  { top: "Samtgemeinde Lindental", mitglieder: ["Samtgemeinde Lindental", "Mühlental", "Probehain"] },
  { top: "Georgsmarienhütte", mitglieder: [] },
];
const VORSCHLAG = [
  { schluessel: "vs:1", name: "Damme", unter: "Landkreis Vechta" },
  { schluessel: "vs:2", name: "Dammer Berge", unter: "Landkreis Vechta" },
];

describe("normiere", () => {
  it("ignoriert Groß, Umlaute und ß", () => {
    expect(normiere("Georgsmarienhütte")).toBe("georgsmarienhutte");
    expect(normiere("Straße")).toBe("strasse");
  });
});

describe("sucheImGebiet", () => {
  it("unter zwei Zeichen sucht sie nicht", () => {
    expect(sucheImGebiet("q", KOMMUNEN, VORSCHLAG).aktiv).toBe(false);
  });

  it("findet ohne Umlaute und hebt Kommunen samt Mitglied hervor", () => {
    const e = sucheImGebiet("muhlental", KOMMUNEN, VORSCHLAG);
    expect([...e.treffer]).toEqual(["gemeinde:Mühlental"]);
    expect([...e.einheitenMitTreffer]).toEqual(["Samtgemeinde Lindental"]);
    expect(e.eigeneZahl).toBe(1);
  });

  it("ein einzelner Mitgliedstreffer führt in seine Samtgemeinde", () => {
    expect(sucheImGebiet("Mühlen", KOMMUNEN, VORSCHLAG).fokus).toBe("Samtgemeinde Lindental");
    expect(sucheImGebiet("Melle", KOMMUNEN, VORSCHLAG).fokus).toBeNull();
  });

  it("die Verwaltungsebene zählt nicht als eigener Gemeindetreffer", () => {
    const e = sucheImGebiet("Lindental", KOMMUNEN, VORSCHLAG);
    expect([...e.treffer]).toEqual(["Samtgemeinde Lindental"]);
  });

  it("nicht erfasste Kommunen in der Nähe treffen mit, zählen aber nicht als eigene", () => {
    const e = sucheImGebiet("damm", KOMMUNEN, VORSCHLAG);
    expect(e.eigeneZahl).toBe(0);
    expect(e.vorschlag.map((v) => v.name)).toEqual(["Damme", "Dammer Berge"]);
    expect(e.treffer.has("vs:1")).toBe(true);
  });
});

describe("sucheFremd", () => {
  const ALLE = [
    ...KOMMUNEN,
    { top: "Gemeinde Sylt", mitglieder: [] },
    { top: "Amt Landschaft Sylt", mitglieder: ["Amt Landschaft Sylt", "Gemeinde List auf Sylt"] },
  ];

  it("findet Kommunen anderer Gebiete samt Gebiet, nie die eigenen", () => {
    expect(sucheFremd("sylt", ALLE, "osnabrueck")).toEqual([
      { name: "Gemeinde Sylt", art: "Kommune", gebiet: "sh" },
      { name: "Amt Landschaft Sylt", art: "Amt", gebiet: "sh" },
      { name: "Gemeinde List auf Sylt", art: "Gemeinde in Amt Landschaft Sylt", gebiet: "sh" },
    ]);
    expect(sucheFremd("melle", ALLE, "osnabrueck")).toEqual([]);
  });

  it("nennt höchstens fünf", () => {
    const viele = Array.from({ length: 9 }, (_, i) => ({ top: `Stadt Lindenstadt${i}`, mitglieder: [] }));
    // unbekannte Namen gehören zum Standard-Gebiet Osnabrück
    expect(sucheFremd("lindenstadt", viele, "osnabrueck").length).toBe(0);
    expect(sucheFremd("lindenstadt", viele, "sh").length).toBe(5);
  });
});
