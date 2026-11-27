import { describe, it, expect } from "vitest";
import { themenUiGloballyOpen, emailOnBetaAllowlist } from "./themen-flag";

describe("themenUiGloballyOpen (Dev-Server + Env-Flag THEMEN_UI)", () => {
  it("ist auf localhost (Dev) immer offen, auch ohne Login", () => {
    expect(themenUiGloballyOpen(true, undefined)).toBe(true);
  });

  it("ist in Prod nur bei explizitem '1'/'true' offen (Default: versteckt)", () => {
    expect(themenUiGloballyOpen(false, "1")).toBe(true);
    expect(themenUiGloballyOpen(false, "true")).toBe(true);
    expect(themenUiGloballyOpen(false, undefined)).toBe(false);
    expect(themenUiGloballyOpen(false, "")).toBe(false);
    expect(themenUiGloballyOpen(false, "0")).toBe(false);
    expect(themenUiGloballyOpen(false, "ja")).toBe(false);
  });
});

describe("emailOnBetaAllowlist (THEMEN_UI_EMAILS)", () => {
  const beta = ["admin@example.org", "a.muster@redaktion.example"];

  it("lässt eine Adresse von der Beta-Allowlist durch", () => {
    expect(emailOnBetaAllowlist("a.muster@redaktion.example", beta)).toBe(true);
    expect(emailOnBetaAllowlist("admin@example.org", beta)).toBe(true);
  });

  it("sperrt Nicht-Eingeloggte und andere Konten — auch andere redaktion.example-Adressen", () => {
    expect(emailOnBetaAllowlist(null, beta)).toBe(false);
    expect(emailOnBetaAllowlist(undefined, beta)).toBe(false);
    expect(emailOnBetaAllowlist("", beta)).toBe(false);
    // Der Login erlaubt die ganze redaktion.example-Domain (AUTH_ALLOWED_DOMAINS) — die
    // Themen-Beta bewusst nicht.
    expect(emailOnBetaAllowlist("jemand.anders@redaktion.example", beta)).toBe(false);
    // Leere Allowlist (Env ungesetzt) lässt niemanden durch.
    expect(emailOnBetaAllowlist("a.muster@redaktion.example", [])).toBe(false);
  });

  it("lässt sich nicht per Sub-Domain oder Präfix austricksen", () => {
    expect(emailOnBetaAllowlist("a.muster@redaktion.example.angreifer.com", beta)).toBe(false);
    expect(emailOnBetaAllowlist("xa.muster@redaktion.example", beta)).toBe(false);
  });

  it("ignoriert Groß-/Kleinschreibung und Leerzeichen in Mail und Allowlist", () => {
    expect(emailOnBetaAllowlist(" A.Muster@redaktion.example ", [" a.muster@redaktion.example "])).toBe(true);
  });
});
