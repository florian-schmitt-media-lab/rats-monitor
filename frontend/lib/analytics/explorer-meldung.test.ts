import { describe, it, expect } from "vitest";
import { FILTER_ARTEN, filterDetail, filterAusRubrik, suchVorschlagDetail } from "./explorer-meldung";
import { FEATURE_REGISTRY } from "./registry";

describe("filterDetail", () => {
  it("trägt nur das Enum der Filterart und die Aktion, nie einen Wert", () => {
    expect(filterDetail("gremium")).toEqual({ filter: "gremium", aktion: "setzen" });
    expect(filterDetail("zeitraum", "zuruecksetzen")).toEqual({
      filter: "zeitraum",
      aktion: "zuruecksetzen",
    });
  });
});

describe("filterAusRubrik", () => {
  it("übersetzt die Rubrik-Schlüssel der Filterleiste in das Enum", () => {
    expect(filterAusRubrik("stadt")).toBe("kommune");
    expect(filterAusRubrik("zeit")).toBe("zeitraum");
    expect(filterAusRubrik("art")).toBe("vorlagenart");
    expect(filterAusRubrik("status")).toBe("beschluss");
    expect(filterAusRubrik("sdok")).toBe("doktyp");
    expect(filterAusRubrik("gremium")).toBe("gremium");
    expect(filterAusRubrik("dst")).toBe("dienststelle");
  });

  it("gibt für eine unbekannte Rubrik null statt eines erfundenen Werts", () => {
    expect(filterAusRubrik("irgendwas")).toBeNull();
  });
});

describe("Registry", () => {
  it("führt `filter` und `aktion` als Detail von filter_used", () => {
    expect(FEATURE_REGISTRY.filter_used.detail).toEqual(["filter", "aktion"]);
  });

  it("kennt eine feste Liste von Filterarten, alle als schlichte Wörter", () => {
    expect(FILTER_ARTEN.length).toBeGreaterThan(5);
    for (const f of FILTER_ARTEN) expect(f).toMatch(/^[a-z]+$/);
  });
});

describe("suchVorschlagDetail", () => {
  it("trägt Ziel-Enum und Kommune-Slug, nie den Suchbegriff", () => {
    expect(suchVorschlagDetail("vorlage", "melle")).toEqual({ ziel: "vorlage", kommune: "melle" });
    expect(suchVorschlagDetail("sitzung", null)).toEqual({ ziel: "sitzung" });
  });

  it("steht mit seinen Detail-Schlüsseln in der Registry", () => {
    expect(FEATURE_REGISTRY.such_vorschlag?.detail).toEqual(["ziel", "kommune"]);
  });
});
