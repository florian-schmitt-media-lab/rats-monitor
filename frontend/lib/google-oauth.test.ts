import { afterEach, describe, expect, it, vi } from "vitest";
import { identityIsAllowed } from "./google-oauth";
import { LOGIN_DOMAINS } from "./auth-allowlist";

// Welche Domains sich anmelden dürfen, kommt aus AUTH_ALLOWED_DOMAINS (plus
// den im Code festen LOGIN_DOMAINS, standardmäßig leer). Einzeladressen
// kommen aus AUTH_ALLOWED_EMAILS.

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("Login-Domains aus der Env", () => {
  it("hat im Code keine fest eingebaute Verlagsdomain", () => {
    expect(LOGIN_DOMAINS).toEqual([]);
  });

  it("lässt ohne Env niemanden über eine Domain herein", () => {
    vi.stubEnv("AUTH_ALLOWED_DOMAINS", "");
    vi.stubEnv("AUTH_ALLOWED_EMAILS", "");
    expect(identityIsAllowed("redaktion@redaktion.example")).toBe(false);
  });

  it("lässt jede Domain aus AUTH_ALLOWED_DOMAINS herein", () => {
    vi.stubEnv("AUTH_ALLOWED_DOMAINS", "redaktion.example, Digital.Example");
    expect(identityIsAllowed("redaktion@redaktion.example")).toBe(true);
    expect(identityIsAllowed("jemand@digital.example")).toBe(true);
  });

  it("lässt eine Einzeladresse aus AUTH_ALLOWED_EMAILS herein", () => {
    vi.stubEnv("AUTH_ALLOWED_DOMAINS", "");
    vi.stubEnv("AUTH_ALLOWED_EMAILS", "admin@example.org");
    expect(identityIsAllowed("Admin@example.org")).toBe(true);
    expect(identityIsAllowed("andere@example.org")).toBe(false);
  });

  it("fremde Domains bleiben draußen", () => {
    vi.stubEnv("AUTH_ALLOWED_DOMAINS", "redaktion.example");
    vi.stubEnv("AUTH_ALLOWED_EMAILS", "");
    expect(identityIsAllowed("jemand@gmail.com")).toBe(false);
    expect(identityIsAllowed("evil@redaktion.example.angreifer.com")).toBe(false);
  });
});
