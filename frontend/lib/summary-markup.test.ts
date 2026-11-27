import { describe, expect, it } from "vitest";
import { stripMarkupTags } from "./summary-markup";

describe("stripMarkupTags", () => {
  it("entfernt die Eingabe-Tags und lässt den Inhalt stehen", () => {
    expect(stripMarkupTags("Der Rat will [fett]Tempo 30[/fett] beschließen.")).toBe(
      "Der Rat will Tempo 30 beschließen.",
    );
    expect(stripMarkupTags("[gestrichen]alter Wortlaut[/gestrichen]")).toBe(
      "alter Wortlaut",
    );
  });

  it("lässt die Ausgabe-Fettung **…** unangetastet", () => {
    // Die eine Pflicht-Fettung der Zusammenfassung ist Markdown, kein Tag —
    // sie darf hier auf keinen Fall mit weggeräumt werden.
    const s = "Die Gruppe will die **Sanierung der Schultoiletten**.";
    expect(stripMarkupTags(s)).toBe(s);
  });

  it("lässt Text ohne Tags und leere Eingaben unverändert", () => {
    expect(stripMarkupTags("Nichts zu tun.")).toBe("Nichts zu tun.");
    expect(stripMarkupTags("")).toBe("");
  });

  it("räumt auch mehrere und verschachtelte Tags ab", () => {
    expect(
      stripMarkupTags("[gestrichen][fett]alt[/fett][/gestrichen] wird [fett]neu[/fett]"),
    ).toBe("alt wird neu");
  });
});
