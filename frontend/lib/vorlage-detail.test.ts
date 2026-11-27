import { describe, it, expect } from "vitest";
import {
  titelDarstellung,
  vorlagePfad,
  vorlageAusPfad,
  zumExplorerHref,
} from "./vorlage-detail";

describe("vorlagePfad / vorlageAusPfad", () => {
  it("zerlegt die Id in zwei Pfadsegmente", () => {
    expect(vorlagePfad("bersenbrueck:6389")).toBe("/vorlage/bersenbrueck/6389");
  });

  it("teilt am ERSTEN Doppelpunkt, damit eine Quell-Kennung mit Doppelpunkt heil bleibt", () => {
    expect(vorlagePfad("melle:VO/2026:12")).toBe("/vorlage/melle/VO%2F2026%3A12");
  });

  it("kodiert Sonderzeichen in beiden Segmenten", () => {
    expect(vorlagePfad("lkos:2026 a&b")).toBe("/vorlage/lkos/2026%20a%26b");
  });

  it("gibt null zurück, wenn die Id kein verwertbares Paar ergibt", () => {
    // Ein Link, der nirgendwohin führt, wäre schlimmer als kein Link.
    for (const kaputt of ["", ":", "ohnedoppelpunkt", ":6389", "melle:"]) {
      expect(vorlagePfad(kaputt)).toBeNull();
    }
  });

  it("setzt die Id aus den Segmenten wieder zusammen", () => {
    expect(vorlageAusPfad("bersenbrueck", "6389")).toBe("bersenbrueck:6389");
  });

  it("ist ein Roundtrip", () => {
    const id = "melle:VO/2026:12";
    const pfad = vorlagePfad(id)!;
    const [, , slug, sourceId] = pfad.split("/");
    expect(vorlageAusPfad(decodeURIComponent(slug), decodeURIComponent(sourceId))).toBe(id);
  });
});

describe("titelDarstellung", () => {
  it("macht den Titel in der Trefferliste zum Weg auf die Detailseite", () => {
    // Der Explorer zeigte bis 2026-08-13 überhaupt keinen Titel-Link; der
    // einzige Weg aus der Karte führte ins rohe PDF.
    expect(titelDarstellung({ id: "melle:15493", alsSeitentitel: false })).toEqual({
      ebene: "h3",
      href: "/vorlage/melle/15493",
    });
  });

  it("macht denselben Titel auf der Detailseite zur h1 — ohne Link auf sich selbst", () => {
    expect(titelDarstellung({ id: "melle:15493", alsSeitentitel: true })).toEqual({
      ebene: "h1",
      href: null,
    });
  });

  it("verlinkt nicht, wenn die Id kein verwertbares Paar ergibt", () => {
    expect(titelDarstellung({ id: "ohnedoppelpunkt", alsSeitentitel: false })).toEqual({
      ebene: "h3",
      href: null,
    });
  });
});

describe("zumExplorerHref", () => {
  it("sucht nach der Vorlagennummer, nicht nach der internen Id", () => {
    // Der Metadaten-Haystack des Explorers kennt betreff + vorlagennummer +
    // Kommune (lib/filter-sort.recordMatchesText), aber NICHT die Id. Ein Link
    // mit der Id läuft in null Treffer.
    expect(zumExplorerHref({ vorlagennummer: "VO/2026/0123" })).toBe(
      "/explorer?q=VO%2F2026%2F0123"
    );
  });

  it("fällt ohne Vorlagennummer auf den ungefilterten Explorer zurück", () => {
    expect(zumExplorerHref({ vorlagennummer: null })).toBe("/explorer");
    expect(zumExplorerHref({ vorlagennummer: "  " })).toBe("/explorer");
  });
});
