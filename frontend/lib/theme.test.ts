import { describe, it, expect } from "vitest";
import { parseTheme, themeToAttr } from "./theme";

describe("parseTheme", () => {
  it("akzeptiert die drei gültigen Präferenzen", () => {
    expect(parseTheme("auto")).toBe("auto");
    expect(parseTheme("light")).toBe("light");
    expect(parseTheme("dark")).toBe("dark");
  });

  it("fällt bei fehlendem oder ungültigem Wert auf 'auto' zurück", () => {
    expect(parseTheme(null)).toBe("auto");
    expect(parseTheme(undefined)).toBe("auto");
    expect(parseTheme("")).toBe("auto");
    expect(parseTheme("DARK")).toBe("auto");
    expect(parseTheme("system")).toBe("auto");
  });
});

describe("themeToAttr", () => {
  it("mappt light/dark auf das data-theme-Attribut", () => {
    expect(themeToAttr("light")).toBe("light");
    expect(themeToAttr("dark")).toBe("dark");
  });

  it("liefert für 'auto' null, damit das Attribut entfernt wird (System folgt)", () => {
    expect(themeToAttr("auto")).toBeNull();
  });
});
