// Validierung der Such-Meldung. Es gilt dasselbe wie bei /api/nutzung: nur
// annehmen, was hier definiert ist, und alles andere verwerfen.

import { describe, it, expect } from "vitest";
import { parseSuchmeldung, MAX_BEGRIFF } from "./suche";

describe("parseSuchmeldung", () => {
  it("nimmt Begriff und Trefferzahl an", () => {
    expect(parseSuchmeldung({ begriff: "  Windpark Fürstenau ", treffer: 12 })).toEqual({
      begriff: "Windpark Fürstenau",
      treffer: 12,
    });
  });

  it("nimmt eine mitgeschickte Besucher-Kennung NICHT mehr an", () => {
    // Seit dem Login-Zwang rechnet der Server das Pseudonym aus der Session
    // aus. Ein vom Client behaupteter Bezeichner hätte nur noch eine
    // Verwendung: eine fremde Identität zu behaupten.
    const r = parseSuchmeldung({ begriff: "a", treffer: 0, besucher: "abc12345" });
    expect(r).toEqual({ begriff: "a", treffer: 0 });
  });

  it("verwirft, was kein brauchbarer Begriff ist", () => {
    expect(parseSuchmeldung({ begriff: "   ", treffer: 1 })).toBeNull();
    expect(parseSuchmeldung({ treffer: 1 })).toBeNull();
    expect(parseSuchmeldung({ begriff: 42, treffer: 1 })).toBeNull();
    expect(parseSuchmeldung(null)).toBeNull();
    expect(parseSuchmeldung("Windpark")).toBeNull();
  });

  it("kuerzt einen absurd langen Begriff, statt ihn zu verwerfen", () => {
    // Ein 10.000-Zeichen-Paste ist kein Angriff, sondern ein Versehen — die
    // Beobachtung "jemand hat einen ganzen Absatz in die Suche geworfen" ist
    // selbst interessant und soll nicht verlorengehen.
    const lang = parseSuchmeldung({ begriff: "x".repeat(10_000), treffer: 0 });
    expect(lang?.begriff).toHaveLength(MAX_BEGRIFF);
  });

  it("macht aus einer unsinnigen Trefferzahl eine 0 statt eines Fehlers", () => {
    expect(parseSuchmeldung({ begriff: "a", treffer: -5 })?.treffer).toBe(0);
    expect(parseSuchmeldung({ begriff: "a", treffer: "viele" })?.treffer).toBe(0);
    expect(parseSuchmeldung({ begriff: "a" })?.treffer).toBe(0);
  });
});
