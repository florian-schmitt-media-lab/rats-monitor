// Reiner Parser des Kontext-Artefakts. Das Laden/Cachen ist I/O und bleibt
// ungetestet (Muster summary-prompt-artifact.test.ts).
import { describe, expect, it } from "vitest";
import { parseSummaryKontext } from "./summary-kontext-artifact";

describe("parseSummaryKontext", () => {
  it("liest Stufe, Fingerprint und Kontextblock", () => {
    const map = parseSummaryKontext({
      "melle:1": { stufe: "protokoll", fingerprint: "abc", kontext: "=== PROTOKOLLAUSZUG ===" },
    });
    expect(map["melle:1"].stufe).toBe("protokoll");
    expect(map["melle:1"].fingerprint).toBe("abc");
  });

  it("überspringt Einträge ohne Kontextblock", () => {
    expect(parseSummaryKontext({ "melle:1": { stufe: "protokoll", kontext: "  " } })).toEqual({});
  });

  it("liefert bei fehlendem Artefakt eine leere Map", () => {
    expect(parseSummaryKontext(null)).toEqual({});
    expect(parseSummaryKontext("kaputt")).toEqual({});
  });
});
