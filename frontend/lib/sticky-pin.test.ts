import { describe, it, expect } from "vitest";
import { stickyPinOffset } from "./sticky-pin";

// Reine Geometrie der sticky-Anpinnung für die Screenshot-Aufnahme.
// Hintergrund: html-to-image klont den Body und schiebt ihn per
// transform:translate(-scrollX,-scrollY). position:sticky funktioniert im Klon
// nicht (kein Scroll-Container) → sticky-Elemente fallen auf ihre Fluss-Position
// zurück und rutschen aus dem Bild. Deshalb werden sie vor der Aufnahme per
// position:relative um (stuck - flow) an ihre aktuelle visuelle Stelle gepinnt.

describe("stickyPinOffset", () => {
  it("berechnet den Offset von der Fluss- zur angeklebten Position", () => {
    // Sidebar klebt oben (Viewport-top 0), ihre Fluss-Position liegt durchs
    // Scrollen weit oberhalb (Viewport-top -1227).
    const off = stickyPinOffset({ top: 0, left: 0 }, { top: -1227, left: 0 });
    expect(off).toEqual({ top: 1227, left: 0 });
  });

  it("ist null, wenn Fluss- und Klebe-Position identisch sind (nicht gescrollt)", () => {
    const off = stickyPinOffset({ top: 173, left: 12 }, { top: 173, left: 12 });
    expect(off).toEqual({ top: 0, left: 0 });
  });

  it("berücksichtigt auch horizontale Verschiebung", () => {
    const off = stickyPinOffset({ top: 40, left: 100 }, { top: 55, left: 90 });
    expect(off).toEqual({ top: -15, left: 10 });
  });
});
