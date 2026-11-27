import { describe, expect, it } from "vitest";
import { scrollVersatz } from "./scroll-unter-kopf";

// Kopf endet bei 64 px, Fenster 800 px hoch, 12 px Luft unter dem Kopf.
const basis = { kopfUnten: 64, fensterHoehe: 800, abstand: 12 };

describe("scrollVersatz", () => {
  it("scrollt gar nicht, wenn der Anfang schon im Bild ist", () => {
    expect(scrollVersatz({ ...basis, anfang: 300 })).toBeNull();
  });

  it("holt einen Anfang, der unter dem klebenden Kopf verschwunden ist, direkt darunter", () => {
    // Abnahme 2026-09-29: das Band lag bei top −53 px, unsichtbar.
    expect(scrollVersatz({ ...basis, anfang: -53 })).toBe(-53 - 64 - 12);
  });

  it("zählt einen Anfang, der gerade vom Kopf verdeckt wird, als nicht sichtbar", () => {
    expect(scrollVersatz({ ...basis, anfang: 40 })).toBe(40 - 64 - 12);
  });

  it("holt einen Anfang unterhalb des Fensters nach oben unter den Kopf", () => {
    expect(scrollVersatz({ ...basis, anfang: 1200 })).toBe(1200 - 64 - 12);
  });

  it("zählt einen Anfang, der nur knapp am unteren Rand klebt, als nicht sichtbar", () => {
    expect(scrollVersatz({ ...basis, anfang: 790 })).toBe(790 - 64 - 12);
  });
});
