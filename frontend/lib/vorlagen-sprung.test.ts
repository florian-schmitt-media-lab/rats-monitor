import { describe, it, expect } from "vitest";
import { baueNummernIndex, siehtWieNummerAus, vorlagenZurNummer } from "./vorlagen-sprung";

type V = { id: string; slug: string; vorlagennummer: string | null };

// Typische Nummernformen verschiedener RIS.
const BESTAND: V[] = [
  { id: "musterstadt:9100222", slug: "musterstadt", vorlagennummer: "DS/2026/412" },
  { id: "ulmenrode:1000001", slug: "ulmenrode", vorlagennummer: "BV-0317/26" },
  { id: "ahornfeld:10001", slug: "ahornfeld", vorlagennummer: "26-PL-004/A" },
  { id: "gemeindesylt:2026072608100060", slug: "gemeindesylt", vorlagennummer: "2026/FB4UuB/0056" },
  { id: "lkos:4020", slug: "lkos", vorlagennummer: "VO/2026/191" },
  { id: "hirschfeld:1000002", slug: "hirschfeld", vorlagennummer: "VO/2026/191" },
  { id: "birkenhain:1", slug: "birkenhain", vorlagennummer: "AV 58/2026 Nachtrag" },
  { id: "birkenhain:2", slug: "birkenhain", vorlagennummer: "AV 58/2026" },
  { id: "beispielweide:1", slug: "beispielweide", vorlagennummer: null },
];

const ids = (eingabe: string) =>
  vorlagenZurNummer(baueNummernIndex(BESTAND), eingabe).map((v) => v.id);

describe("vorlagenZurNummer", () => {
  it("findet die Vorlage zur exakt eingegebenen Nummer", () => {
    expect(ids("DS/2026/412")).toEqual(["musterstadt:9100222"]);
    expect(ids("26-PL-004/A")).toEqual(["ahornfeld:10001"]);
    expect(ids("2026/FB4UuB/0056")).toEqual(["gemeindesylt:2026072608100060"]);
  });

  it("ignoriert Groß/Klein und Leerzeichen", () => {
    expect(ids("  ds/2026/412 ")).toEqual(["musterstadt:9100222"]);
    expect(ids("DS / 2026 / 412")).toEqual(["musterstadt:9100222"]);
    expect(ids("2026/fb4uub/0056")).toEqual(["gemeindesylt:2026072608100060"]);
  });

  it("liefert je Kommune eine Vorlage, wenn die Nummer mehrfach vorkommt", () => {
    expect(ids("VO/2026/191").sort()).toEqual(["hirschfeld:1000002", "lkos:4020"]);
  });

  it("verzeiht fehlende führende Nullen nur, wenn exakt nichts passt", () => {
    expect(ids("BV-317/26")).toEqual(["ulmenrode:1000001"]);
    expect(ids("26-PL-4/A")).toEqual(["ahornfeld:10001"]);
  });

  it("verwechselt eine Ergänzung nicht mit der Hauptvorlage", () => {
    expect(ids("AV 58/2026")).toEqual(["birkenhain:2"]);
    expect(ids("AV 58/2026 Nachtrag")).toEqual(["birkenhain:1"]);
  });

  it("schweigt für eine Kommune, die dieselbe Nummer zweimal führt (mehrdeutig)", () => {
    const doppelt: V[] = [
      { id: "beispielweide:9100222", slug: "beispielweide", vorlagennummer: "Drs. 77/2026" },
      { id: "beispielweide:2000002", slug: "beispielweide", vorlagennummer: "Drs. 77/2026" },
    ];
    expect(vorlagenZurNummer(baueNummernIndex(doppelt), "Drs. 77/2026")).toEqual([]);
  });

  it("schweigt, wenn es die Nummer nicht gibt oder nur ein Teil davon passt", () => {
    expect(ids("VO/2026/9999")).toEqual([]);
    expect(ids("VO/2026")).toEqual([]);
    expect(ids("412")).toEqual([]);
  });
});

describe("siehtWieNummerAus", () => {
  it("erkennt Nummern mit Ziffern und Trennzeichen", () => {
    for (const n of ["VO/2026/191", "26-PL-004/A", "AV 58/2026", "BV-90/2026", "26/229"]) {
      expect(siehtWieNummerAus(n), n).toBe(true);
    }
  });

  it("hält Wortsuchen und nackte Zahlen nicht für Nummern", () => {
    for (const n of ["Windpark", "Sozialausschuss Tagesordnung", "2026", "", "Kita 2026 Neubau Planung Melle"]) {
      expect(siehtWieNummerAus(n), n).toBe(false);
    }
  });
});
