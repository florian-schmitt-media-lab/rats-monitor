import { describe, it, expect } from "vitest";
import { signiereAboToken, normiereEmail, ABO_TOKEN_GUELTIG_MS } from "./abo-token";

// Aus `abo_auth.signiere("  A.Muster@redaktion.example ", 1760000900, "geheim-fuer-den-test")`
// im Pipeline-Repo. Der Vergleich ist der eigentliche Zweck dieser Datei: Next
// signiert, Python prüft — driften die beiden auseinander, käme kein Mensch
// mehr an seine Abos, und zwar ohne Fehlermeldung, nur mit leerer Liste.
const GOLDEN =
  "eyJlbWFpbCI6ImEubXVzdGVyQHJlZGFrdGlvbi5leGFtcGxlIiwiZXhwIjoxNzYwMDAwOTAwfQ" +
  ".6mwUmXKvzj2TlXRngf39tvvhTk9a5rCIsmPk6kN_F5Q";

describe("signiereAboToken", () => {
  it("erzeugt exakt dasselbe Token wie die Python-Seite", () => {
    expect(
      signiereAboToken("  A.Muster@redaktion.example ", 1760000900_000, "geheim-fuer-den-test")
    ).toBe(GOLDEN);
  });

  it("hat zwei Teile, durch genau einen Punkt getrennt", () => {
    const t = signiereAboToken("a@redaktion.example", 1760000900_000, "x");
    expect(t.split(".")).toHaveLength(2);
  });

  it("ändert die Signatur mit dem Geheimnis", () => {
    const a = signiereAboToken("a@redaktion.example", 1760000900_000, "eins");
    const b = signiereAboToken("a@redaktion.example", 1760000900_000, "zwei");
    expect(a).not.toBe(b);
  });

  it("schneidet die Millisekunden auf ganze Sekunden ab", () => {
    // Python rechnet in Unix-SEKUNDEN. Eine mitsignierte Millisekunde ergäbe
    // eine andere Nutzlast und damit ein Token, das drüben nie verifiziert.
    expect(signiereAboToken("a@redaktion.example", 1760000900_999, "x")).toBe(
      signiereAboToken("a@redaktion.example", 1760000900_000, "x")
    );
  });
});

describe("normiereEmail", () => {
  it("vergleicht klein und ohne Rand-Leerzeichen", () => {
    expect(normiereEmail("  A.Muster@redaktion.example ")).toBe("a.muster@redaktion.example");
  });

  it("verträgt fehlende Werte", () => {
    expect(normiereEmail("")).toBe("");
    expect(normiereEmail(undefined as unknown as string)).toBe("");
  });
});

describe("Gültigkeitsdauer", () => {
  it("liegt bei 15 Minuten", () => {
    expect(ABO_TOKEN_GUELTIG_MS).toBe(900_000);
  });
});
