import { describe, expect, it } from "vitest";
import { brauchtSlugTabelle, linkGebiet, mitLinkGebiet, portalGebiete, zuEigenemGebiet } from "./link-gebiet";

const p = (s: string) => new URLSearchParams(s);

describe("linkGebiet", () => {
  it("nimmt das Gebiet aus dem Parameter gebiet=", () => {
    expect(linkGebiet(p("gebiet=friesland&q=Hafen"), "personen")).toEqual({
      gebiet: "friesland",
      quelle: "parameter",
    });
  });

  it("leitet das Gebiet eines alten Links aus dem Slug vor dem Gremium ab", () => {
    const slugs = { wilhelmshaven: "friesland" as const };
    expect(linkGebiet(p("kommune=alle&gremium=wilhelmshaven%3A10101"), "personen", slugs)).toEqual({
      gebiet: "friesland",
      quelle: "abgeleitet",
    });
  });

  it("leitet das Gebiet aus den Kommunen ab, je Seite unter ihrem Parameter", () => {
    expect(linkGebiet(p("kommune=Stadt+Wilhelmshaven"), "personen")?.gebiet).toBe("friesland");
    expect(linkGebiet(p("stadt=Stadt+Wilhelmshaven,Landkreis+Friesland"), "explorer")?.gebiet).toBe("friesland");
    // „stadt" ist kein Parameter der Mandatsträger-Seite.
    expect(linkGebiet(p("stadt=Stadt+Wilhelmshaven"), "personen")).toBeNull();
  });

  it("nimmt nur bekannte Kommunen als Hinweis, eine unbekannte heißt nicht Osnabrück", () => {
    expect(linkGebiet(p("stadt=Melle"), "explorer")?.gebiet).toBe("osnabrueck");
    expect(linkGebiet(p("stadt=Gibtsnicht"), "explorer")).toBeNull();
    expect(linkGebiet(p("kommune=Gibtsnicht,Stadt+Wilhelmshaven"), "personen")?.gebiet).toBe("friesland");
  });

  it("rät nicht, wenn die Angaben eines Links in verschiedene Gebiete zeigen", () => {
    const slugs = { wilhelmshaven: "friesland" as const };
    expect(linkGebiet(p("stadt=Melle&gremium=wilhelmshaven%3A1"), "explorer", slugs)).toBeNull();
  });

  it("gibt ohne Gebietsangabe nichts zurück", () => {
    expect(linkGebiet(p("q=Hafen&kommune=alle"), "personen")).toBeNull();
    expect(linkGebiet(p("gebiet=mond"), "explorer")).toBeNull();
    expect(linkGebiet(p("gremium=unbekannt%3A1"), "explorer", {})).toBeNull();
  });
});

describe("brauchtSlugTabelle", () => {
  it("nur ein alter Link mit Gremium braucht die Slug-Tabelle", () => {
    expect(brauchtSlugTabelle(p("kommune=alle&gremium=wilhelmshaven%3A10101"))).toBe(true);
    expect(brauchtSlugTabelle(p("gebiet=friesland&gremium=wilhelmshaven%3A10101"))).toBe(false);
    expect(brauchtSlugTabelle(p("stadt=Musterstadt"))).toBe(false);
  });
});

describe("portalGebiete", () => {
  it("ordnet jedem Portal-Slug das Gebiet seiner Kommune zu", () => {
    expect(
      portalGebiete({ wilhelmshaven: "Stadt Wilhelmshaven", musterstadt: "Musterstadt", amtsylt: "Amt Landschaft Sylt" }),
    ).toEqual({ wilhelmshaven: "friesland", musterstadt: "osnabrueck", amtsylt: "sh" });
  });
});

describe("mitLinkGebiet", () => {
  it("schreibt das Gebiet in einen gefilterten Link, damit er beim Empfänger dasselbe zeigt", () => {
    expect(mitLinkGebiet(p("gremium=wilhelmshaven%3A10101"), "friesland", { gefiltert: true, gast: false }).toString()).toBe(
      "gremium=wilhelmshaven%3A10101&gebiet=friesland",
    );
  });

  it("lässt ein ungefiltertes eigenes Gebiet ohne Parameter, hält aber die Gastansicht", () => {
    expect(mitLinkGebiet(p("gebiet=friesland"), "osnabrueck", { gefiltert: false, gast: false }).toString()).toBe("");
    expect(mitLinkGebiet(p(""), "friesland", { gefiltert: false, gast: true }).toString()).toBe("gebiet=friesland");
  });
});

describe("zuEigenemGebiet", () => {
  it("nimmt Gebiet, gebietsgebundene Filter und das Dossier aus dem Gebiet heraus, der Rest bleibt", () => {
    expect(zuEigenemGebiet(p("p=p-1&q=Hafen&kommune=alle&gremium=wilhelmshaven%3A1&status=amtierend&gebiet=friesland"), "personen").toString()).toBe(
      "q=Hafen&status=amtierend",
    );
    expect(zuEigenemGebiet(p("q=Hafen&stadt=Stadt+Wilhelmshaven&gemeinde=X&gremium=a%3A1&dst=y&art=antrag&gebiet=friesland"), "explorer").toString()).toBe(
      "q=Hafen&art=antrag",
    );
  });
});
