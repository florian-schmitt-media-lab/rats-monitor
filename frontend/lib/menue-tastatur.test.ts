import { describe, it, expect } from "vitest";
import { naechsterMenuePunkt } from "./menue-tastatur";

describe("naechsterMenuePunkt", () => {
  it("läuft mit den Pfeiltasten im Kreis", () => {
    // Ein role="menu" verspricht Pfeiltasten; Tab verlässt das Menü.
    expect(naechsterMenuePunkt("ArrowDown", 0, 4)).toBe(1);
    expect(naechsterMenuePunkt("ArrowDown", 3, 4)).toBe(0);
    expect(naechsterMenuePunkt("ArrowUp", 0, 4)).toBe(3);
  });

  it("springt mit Pos1 und Ende an den Rand", () => {
    expect(naechsterMenuePunkt("Home", 2, 4)).toBe(0);
    expect(naechsterMenuePunkt("End", 0, 4)).toBe(3);
  });

  it("findet einen Einstieg, wenn noch kein Punkt den Fokus hat", () => {
    expect(naechsterMenuePunkt("ArrowDown", -1, 4)).toBe(0);
    expect(naechsterMenuePunkt("ArrowUp", -1, 4)).toBe(3);
  });

  it("lässt andere Tasten und leere Menüs in Ruhe", () => {
    expect(naechsterMenuePunkt("Tab", 1, 4)).toBeNull();
    expect(naechsterMenuePunkt("a", 1, 4)).toBeNull();
    expect(naechsterMenuePunkt("ArrowDown", 0, 0)).toBeNull();
  });
});
