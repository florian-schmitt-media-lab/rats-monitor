import { describe, expect, it } from "vitest";
import { aktivesSegment } from "./fundstellen-segment";

describe("aktivesSegment", () => {
  it("ohne Wahl gilt „Im Text genannt“, sobald es dort Treffer gibt", () => {
    expect(aktivesSegment(null, { inhalt: 5, anwesenheit: 6 })).toBe("inhalt");
  });

  it("ohne inhaltliche Nennung ist die Anwesenheit vorgewählt statt einer leeren Liste", () => {
    expect(aktivesSegment(null, { inhalt: 0, anwesenheit: 6 })).toBe("anwesenheit");
  });

  it("die Wahl des Nutzers bleibt stehen, solange ihr Segment Treffer hat", () => {
    expect(aktivesSegment("anwesenheit", { inhalt: 5, anwesenheit: 6 })).toBe("anwesenheit");
  });

  it("eine Wahl auf ein leeres Segment fällt auf das andere zurück", () => {
    expect(aktivesSegment("anwesenheit", { inhalt: 4, anwesenheit: 0 })).toBe("inhalt");
    expect(aktivesSegment("inhalt", { inhalt: 0, anwesenheit: 2 })).toBe("anwesenheit");
  });
});
