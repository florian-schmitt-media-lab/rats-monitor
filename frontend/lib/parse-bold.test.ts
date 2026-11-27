import { describe, it, expect } from "vitest";
import { parseBold } from "./parse-bold";

describe("parseBold", () => {
  it("returns a single non-bold segment for plain text", () => {
    expect(parseBold("nur einfacher Text")).toEqual([
      { text: "nur einfacher Text", bold: false },
    ]);
  });

  it("marks a **bold** span as bold and keeps surrounding text", () => {
    expect(parseBold("Das fordert die **CDU-Fraktion** im Rat.")).toEqual([
      { text: "Das fordert die ", bold: false },
      { text: "CDU-Fraktion", bold: true },
      { text: " im Rat.", bold: false },
    ]);
  });

  it("handles multiple bold spans in one text", () => {
    expect(parseBold("**A** und **B**")).toEqual([
      { text: "A", bold: true },
      { text: " und ", bold: false },
      { text: "B", bold: true },
    ]);
  });

  it("keeps a lone unmatched ** as literal text (no crash)", () => {
    expect(parseBold("Preis ** und mehr")).toEqual([
      { text: "Preis ** und mehr", bold: false },
    ]);
  });

  it("returns an empty array for an empty string", () => {
    expect(parseBold("")).toEqual([]);
  });
});
