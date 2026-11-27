import { describe, expect, it } from "vitest";
import { portalNamenAus } from "./portal-namen";

describe("portalNamenAus", () => {
  it("nimmt den Klarnamen aus dem Bestand", () => {
    const namen = portalNamenAus([
      { slug: "badmusterquell", stadt: "Bad Musterquell" },
      { slug: "badmusterquell", stadt: "Bad Musterquell" },
      { slug: "lkos", stadt: "Landkreis Osnabrück" },
    ]);
    expect(namen).toEqual({ badmusterquell: "Bad Musterquell", lkos: "Landkreis Osnabrück" });
  });

  it("laesst eine verunglueckte Einzelzeile den Namen nicht kippen", () => {
    const namen = portalNamenAus([
      { slug: "melle", stadt: "Melle" },
      { slug: "melle", stadt: "Melle" },
      { slug: "melle", stadt: "melle " },
    ]);
    expect(namen.melle).toBe("Melle");
  });

  it("uebergeht Zeilen ohne Slug oder ohne Stadt", () => {
    expect(portalNamenAus([{ slug: "melle" }, { stadt: "Melle" }])).toEqual({});
  });

  it("gibt bei fehlendem Bestand eine leere Tabelle zurueck", () => {
    expect(portalNamenAus(null)).toEqual({});
  });
});
