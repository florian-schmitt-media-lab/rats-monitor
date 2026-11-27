// Golden-Vektor: das Token stammt Zeichen für Zeichen aus
// `test_analytics_pseudonym.py` (dort erzeugt `analytics_pseudonym.klick_token`
// es). Python signiert in `abo_mail`, TypeScript prüft in `/api/klick` — dieser
// Vektor ist die einzige Naht zwischen beiden.
import { describe, it, expect } from "vitest";
import { pruefeKlickToken } from "./klick-token";

const SECRET = "testgeheimnis-0123456789abcdef";
const GOLDEN =
  "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQifQ.6YFbMbGvW2RIpzn4NQ9oXv9UC0eKbE6lnFWzQ5dGrC8";

describe("pruefeKlickToken", () => {
  it("liest das von Python signierte Golden-Token", () => {
    expect(pruefeKlickToken(GOLDEN, SECRET)).toEqual({
      ziel: "/pdf?src=melle%2Fa.pdf&q=Windpark",
      nutzer: "0cc7e39bd5398a93",
      mail: "20260824-a1b2c3d4",
      aboArt: null,
    });
  });

  it("liest die Abo-Art aus dem von Python signierten Token mit Feld a", () => {
    // Erzeugt von `analytics_pseudonym.klick_token(..., art="person")`.
    const mitArt =
      "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQiLCJhIjoicGVyc29uIn0.vGJoZwbo1OJyiv24spKvlje21gPVhbU9UmapELWzqC8";
    expect(pruefeKlickToken(mitArt, SECRET)).toEqual({
      ziel: "/pdf?src=melle%2Fa.pdf&q=Windpark",
      nutzer: "0cc7e39bd5398a93",
      mail: "20260824-a1b2c3d4",
      aboArt: "person",
    });
  });

  it("kennt thema, person und gremium als Abo-Art, alles andere wird null", () => {
    const { createHmac } = require("crypto") as typeof import("crypto");
    const signiere = (daten: unknown) => {
      const nutzlast = Buffer.from(JSON.stringify(daten)).toString("base64url");
      const sig = createHmac("sha256", SECRET).update(`klick:${nutzlast}`).digest("base64url");
      return `${nutzlast}.${sig}`;
    };
    expect(pruefeKlickToken(signiere({ z: "/x", n: "p", m: "m", a: "thema" }), SECRET)?.aboArt).toBe("thema");
    // Seit 2026-10-08 führt auch die Sammelmail der Gremien- und Sitzungs-Abos
    // ihre Links über den Zähler (abo_gremien_mail.render).
    expect(pruefeKlickToken(signiere({ z: "/x", n: "p", m: "m", a: "gremium" }), SECRET)?.aboArt).toBe("gremium");
    // Seit 2026-10 auch die Storyalarm-Mail (storyalarm_mail.render).
    expect(pruefeKlickToken(signiere({ z: "/x", n: "p", m: "m", a: "storyalarm" }), SECRET)?.aboArt).toBe(
      "storyalarm",
    );
    for (const a of ["Thema", "Gremium", "", 1, null, ["person"]]) {
      expect(pruefeKlickToken(signiere({ z: "/x", n: "p", m: "m", a }), SECRET)?.aboArt).toBeNull();
    }
  });

  it("verwirft ein manipuliertes Ziel", () => {
    const [nutzlast, sig] = GOLDEN.split(".");
    const gefaelscht = Buffer.from(
      JSON.stringify({ z: "/evil", n: "x", m: "y" }),
    ).toString("base64url");
    expect(pruefeKlickToken(`${gefaelscht}.${sig}`, SECRET)).toBeNull();
    expect(pruefeKlickToken(`${nutzlast}.${sig.slice(0, -1)}A`, SECRET)).toBeNull();
  });

  it("verwirft protokoll-relative Ziele schon beim Parsen", () => {
    // Zweiter Boden unter `sicheresZiel`: auch wer `pruefeKlickToken` direkt
    // benutzt und die Härtung vergisst, bekommt kein Ziel auf fremder Domain.
    const { createHmac } = require("crypto") as typeof import("crypto");
    for (const ziel of ["//evil.example", "/\\evil.example", "https://evil.example", "evil"]) {
      const nutzlast = Buffer.from(
        JSON.stringify({ z: ziel, n: "x", m: "y" }),
      ).toString("base64url");
      const sig = createHmac("sha256", SECRET).update(`klick:${nutzlast}`).digest("base64url");
      expect(pruefeKlickToken(`${nutzlast}.${sig}`, SECRET)).toBeNull();
    }
  });

  it("gilt ohne Secret nicht — es gibt keinen unsignierten Betrieb", () => {
    expect(pruefeKlickToken(GOLDEN, "")).toBeNull();
  });

  it("verwirft Müll, ohne zu werfen", () => {
    for (const roh of ["", "abc", "a.b.c", "...", null, undefined]) {
      expect(pruefeKlickToken(roh as string, SECRET)).toBeNull();
    }
  });

  it("nimmt keine Such-Kennung an — die Domain-Präfixe trennen", () => {
    // Mit demselben Secret als "kennung:" signiert (aus kennung.test.ts).
    const kennung =
      "eyJwIjoiMGNjN2UzOWJkNTM5OGE5MyIsImV4cCI6MjAwMDAwMDAwMH0.zHZo5wRnRBJATLLldW41C97tkp0yu49jmVZPGYI9Qj8";
    expect(pruefeKlickToken(kennung, SECRET)).toBeNull();
  });
});
