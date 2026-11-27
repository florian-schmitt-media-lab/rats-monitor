import { describe, expect, it } from "vitest";
import { anfrageSchluessel, pruefeZugangToken, signiereZugangToken } from "./zugang-token";

const SECRET = "test-secret";
const jetzt = Date.now();
const TAG = 24 * 60 * 60 * 1000;

describe("Freischalt-Token aus der Mail an den Betreiber", () => {
  it("trägt eine Domain hin und zurück", () => {
    const t = signiereZugangToken({ art: "domain", wert: "kreisblatt.example" }, SECRET, jetzt);
    expect(pruefeZugangToken(t, SECRET, jetzt + TAG)).toEqual({ art: "domain", wert: "kreisblatt.example" });
  });

  it("trägt eine Adresse nur als Schlüssel, nie im Klartext", () => {
    const h = anfrageSchluessel("Max@gmail.com", SECRET);
    const t = signiereZugangToken({ art: "adresse", wert: h }, SECRET, jetzt);
    expect(Buffer.from(t.split(".")[0], "base64url").toString()).not.toContain("gmail");
    expect(pruefeZugangToken(t, SECRET, jetzt)).toEqual({ art: "adresse", wert: h });
    expect(h).toBe(anfrageSchluessel(" max@GMAIL.com", SECRET));
    expect(h).toMatch(/^[0-9a-f]{64}$/);
  });

  it("verwirft abgelaufene, manipulierte und fremd signierte Token", () => {
    const t = signiereZugangToken({ art: "domain", wert: "kreisblatt.example" }, SECRET, jetzt);
    expect(pruefeZugangToken(t, SECRET, jetzt + 31 * TAG)).toBeNull();
    expect(pruefeZugangToken(t, "anderes-secret", jetzt)).toBeNull();
    const [, sig] = t.split(".");
    const fremd = Buffer.from(JSON.stringify({ art: "domain", d: "boese.example", exp: 9e9 })).toString("base64url");
    expect(pruefeZugangToken(`${fremd}.${sig}`, SECRET, jetzt)).toBeNull();
    expect(pruefeZugangToken("", SECRET, jetzt)).toBeNull();
    expect(pruefeZugangToken("a.b.c", SECRET, jetzt)).toBeNull();
  });

  it("stellt für eine Freemail-Domain kein Domain-Token aus", () => {
    expect(() => signiereZugangToken({ art: "domain", wert: "gmail.com" }, SECRET, jetzt)).toThrow();
  });
});
