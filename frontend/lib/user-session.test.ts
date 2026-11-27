import { describe, it, expect } from "vitest";
import {
  type UserSession,
  signSession,
  verifySession,
} from "./user-session";

const SECRET = "test-secret-please-change";
const SESSION: UserSession = { email: "redakteur@redaktion.example", name: "Redakteur R." };

describe("signSession / verifySession", () => {
  it("macht einen Roundtrip: verify(sign(x)) liefert x zurück", () => {
    const token = signSession(SESSION, SECRET, 1_000_000);
    expect(verifySession(token, SECRET, { nowMs: 1_000_000 })).toEqual(SESSION);
  });

  it("weist ein Token mit falschem Secret ab", () => {
    const token = signSession(SESSION, SECRET, 1_000_000);
    expect(verifySession(token, "anderes-secret", { nowMs: 1_000_000 })).toBeNull();
  });

  it("weist ein manipuliertes Payload ab (Signatur passt nicht mehr)", () => {
    const token = signSession(SESSION, SECRET, 1_000_000);
    const [, sig] = token.split(".");
    const forgedPayload = Buffer.from(
      JSON.stringify({ email: "chef@redaktion.example", name: "Chef", iat: 1_000_000 }),
    ).toString("base64url");
    const forged = `${forgedPayload}.${sig}`;
    expect(verifySession(forged, SECRET, { nowMs: 1_000_000 })).toBeNull();
  });

  it("weist ein abgelaufenes Token ab (älter als maxAge)", () => {
    const token = signSession(SESSION, SECRET, 1_000_000);
    const nowMs = 1_000_000 + 8 * 24 * 60 * 60 * 1000; // 8 Tage später
    const maxAgeMs = 7 * 24 * 60 * 60 * 1000; // 7 Tage
    expect(verifySession(token, SECRET, { nowMs, maxAgeMs })).toBeNull();
  });

  it("akzeptiert ein Token innerhalb von maxAge", () => {
    const token = signSession(SESSION, SECRET, 1_000_000);
    const nowMs = 1_000_000 + 6 * 24 * 60 * 60 * 1000; // 6 Tage später
    const maxAgeMs = 7 * 24 * 60 * 60 * 1000;
    expect(verifySession(token, SECRET, { nowMs, maxAgeMs })).toEqual(SESSION);
  });

  it("weist offensichtlich kaputte Tokens ab", () => {
    expect(verifySession("", SECRET)).toBeNull();
    expect(verifySession("nodot", SECRET)).toBeNull();
    expect(verifySession("...", SECRET)).toBeNull();
    expect(verifySession("a.b", SECRET)).toBeNull();
  });
});
