import { describe, it, expect } from "vitest";
import { buildPdfHref, wasOpenedInNewTab } from "./pdf-nav";

describe("buildPdfHref", () => {
  it("baut einen /pdf-Link mit encodetem src", () => {
    expect(buildPdfHref("sitzungen/x/vorlage.pdf", "")).toBe(
      "/pdf?src=sitzungen%2Fx%2Fvorlage.pdf",
    );
  });

  it("hängt den getrimmten Suchbegriff als &q= an", () => {
    expect(buildPdfHref("a.pdf", "  Klima Straße  ")).toBe(
      "/pdf?src=a.pdf&q=Klima%20Stra%C3%9Fe",
    );
  });

  it("lässt &q= bei leerem/whitespace-Suchbegriff weg", () => {
    expect(buildPdfHref("a.pdf", "   ")).toBe("/pdf?src=a.pdf");
  });

  it("markiert mit &nt=1, wenn der Link in einem neuen Tab geöffnet wird", () => {
    expect(buildPdfHref("a.pdf", "Klima", { newTab: true })).toBe(
      "/pdf?src=a.pdf&q=Klima&nt=1",
    );
  });
});

describe("wasOpenedInNewTab", () => {
  it("erkennt den gesetzten Marker", () => {
    expect(wasOpenedInNewTab("1")).toBe(true);
  });

  it("ist false ohne Marker oder bei fremdem Wert", () => {
    expect(wasOpenedInNewTab(undefined)).toBe(false);
    expect(wasOpenedInNewTab("0")).toBe(false);
    expect(wasOpenedInNewTab("")).toBe(false);
  });
});
