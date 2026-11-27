import { describe, it, expect } from "vitest";
import {
  kommunenZahlAus,
  zaehleKommunen,
  zaehlePortale,
} from "./kommunen-zahl";

// Ein kleiner, realistischer Bestand: zwei gewöhnliche Städte, eine
// Samtgemeinde mit zwei Ebenen, ein eigener Lindental-Rat.
const bestand = [
  { slug: "melle", stadt: "Melle", kommune: "Melle" },
  { slug: "musterstadt", stadt: "Musterstadt", kommune: "Musterstadt" },
  { slug: "bersenbrueck", stadt: "Bersenbrück", kommune: "Samtgemeinde Bersenbrück" },
  { slug: "bersenbrueck", stadt: "Bersenbrück", kommune: "Gemeinde Rieste" },
  { slug: "eichendorf", stadt: "Eichendorf", kommune: "Eichendorf" },
];

describe("kommunenZahlAus", () => {
  it("leitet die Zahl aus dem Bestand ab, statt sie festzuschreiben", () => {
    expect(kommunenZahlAus(bestand, null)).toBe(5);
  });

  it("wächst von selbst mit, sobald eine neue Kommune erfasst wird", () => {
    // Der Kern der Umstellung: Kommt eine Kommune dazu, ändern sich ALLE
    // Anzeigen ohne Code-Änderung. Vorher stand die Zahl an zwei Stellen als
    // „28" im Quelltext und wäre still falsch geworden.
    const erweitert = [...bestand, { slug: "probetal", stadt: "Probetal", kommune: "Probetal" }];
    expect(kommunenZahlAus(erweitert, null)).toBe(
      kommunenZahlAus(bestand, null)! + 1
    );
  });

  it("zählt gleich, ob `kommune` fehlt oder auf den Portal-Namen zurückfällt", () => {
    // In `explorer.json` ist `kommune` bei einem Teil der Vorlagen null; die
    // Pipeline füllt das gerade auf den Stadtnamen nach. Die Zahl darf sich
    // dadurch NICHT bewegen — `memberFacet(r) ?? stadtFacet(r)` liefert in
    // beiden Ständen denselben Wert.
    const ohne = bestand.map((r) =>
      // Nur die Datensätze anfassen, die im Nachfüll-Fall den Portal-Namen
      // bekämen; die aufgeschlüsselte Mitgliedsgemeinde bleibt, wie sie ist.
      r.kommune === "Gemeinde Rieste" ? r : { ...r, kommune: null }
    );
    const nachgefuellt = ohne.map((r) => ({ ...r, kommune: r.kommune ?? r.stadt }));
    expect(kommunenZahlAus(ohne, null)).toBe(kommunenZahlAus(bestand, null));
    expect(kommunenZahlAus(nachgefuellt, null)).toBe(kommunenZahlAus(ohne, null));
  });
});

describe("zaehlePortale", () => {
  it("zählt Portale (Slugs), nicht Kommunen", () => {
    // Die Nutzungs-Statistik misst angesehene Portale. Bersenbrück ist EIN
    // Portal mit zwei Kommunen dahinter.
    expect(zaehlePortale(bestand)).toBe(4);
    expect(zaehleKommunen(bestand)).toBe(5);
  });
});
