// Die Cookie-Prüfung verlangt dieselbe Zugangsberechtigung wie der Login.
// Bis 2026-09-23 prüfte sie nur Signatur und Alter: ein korrekt signiertes
// Cookie für „angreifer@example.com" kam durch (lokal nachgestellt, 200 statt
// 307). Ausnutzbar nur mit dem Secret, aber genau dafür ist die zweite Schranke
// da — und eine aus der Allowlist gestrichene Domain verliert so sofort den
// Zugang statt erst nach 30 Tagen Cookie-Laufzeit.
import { describe, expect, it } from "vitest";
import { signSession, verifyAllowedSession } from "./user-session-core";

const SECRET = "test-secret";
const RULES = { domains: ["redaktion.example"], emails: ["admin@example.org"] };
const token = (email: string) => signSession({ email, name: "X" }, SECRET, 1_000);

describe("verifyAllowedSession", () => {
  it("nimmt eine Adresse auf einer erlaubten Domain", () => {
    expect(verifyAllowedSession(token("redakteur@redaktion.example"), SECRET, RULES, { nowMs: 1_000 }))
      .toEqual({ email: "redakteur@redaktion.example", name: "X" });
  });

  it("nimmt eine einzeln freigegebene Adresse", () => {
    expect(verifyAllowedSession(token("admin@example.org"), SECRET, RULES, { nowMs: 1_000 }))
      .not.toBeNull();
  });

  it("weist ein gültig signiertes Cookie außerhalb der Allowlist ab", () => {
    expect(verifyAllowedSession(token("angreifer@example.com"), SECRET, RULES, { nowMs: 1_000 }))
      .toBeNull();
    expect(verifyAllowedSession(token("x@redaktion.example.example.com"), SECRET, RULES, { nowMs: 1_000 }))
      .toBeNull();
  });

  it("weist ein falsch signiertes Cookie weiter ab", () => {
    expect(verifyAllowedSession(token("redakteur@redaktion.example"), "anderes", RULES, { nowMs: 1_000 }))
      .toBeNull();
  });
});

// Wer über die Freischalt-Mail hereinkommt, steht in keiner Regel aus Code
// oder Env, sondern im privaten Bucket. Der Proxy liest keinen Bucket: der
// Login-Callback stempelt deshalb `frei` mitsigniert ins Cookie.
describe("verifyAllowedSession mit Freigabe-Stempel", () => {
  it("nimmt eine Adresse außerhalb der Regeln, wenn das Cookie den Stempel trägt", () => {
    const t = signSession({ email: "a@kreisblatt-beispiel.example", name: "A" }, SECRET, 1_000, { frei: true });
    expect(verifyAllowedSession(t, SECRET, RULES)).toEqual({
      email: "a@kreisblatt-beispiel.example",
      name: "A",
    });
  });

  it("weist einen nachträglich eingefügten Stempel ab (Signatur bricht)", () => {
    const t = signSession({ email: "a@fremd.example", name: "A" }, SECRET, 1_000);
    const [nutzlast, sig] = t.split(".");
    const daten = JSON.parse(Buffer.from(nutzlast, "base64url").toString("utf8"));
    const gefaelscht = Buffer.from(JSON.stringify({ ...daten, frei: true })).toString("base64url");
    expect(verifyAllowedSession(`${gefaelscht}.${sig}`, SECRET, RULES)).toBeNull();
  });

  it("setzt ohne Freigabe keinen Stempel", () => {
    const t = signSession({ email: "a@fremd.example", name: "A" }, SECRET, 1_000, { frei: false });
    const daten = JSON.parse(Buffer.from(t.split(".")[0], "base64url").toString("utf8"));
    expect(daten).not.toHaveProperty("frei");
    expect(verifyAllowedSession(t, SECRET, RULES)).toBeNull();
  });
});
