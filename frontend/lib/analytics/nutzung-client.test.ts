import { describe, it, expect } from "vitest";
import { nutzungFuerClient } from "./nutzung-client";

const ENV = { ANALYTICS_PSEUDONYM_SECRET: "geheim", ANALYTICS_AUSSCHLUSS_EMAILS: "flo@x.de, test@x.de" };

describe("nutzungFuerClient", () => {
  it("gibt dem Angemeldeten sein Pseudonym und ob er ausgeschlossen ist", () => {
    const n = nutzungFuerClient("redakteurin@redaktion.example", ENV);
    expect(n.pseudonym).toMatch(/^[0-9a-f]{16}$/);
    expect(n.ausgeschlossen).toBe(false);
    expect(nutzungFuerClient("Redakteurin@redaktion.example ", ENV).pseudonym).toBe(n.pseudonym);
  });
  it("meldet ausgeschlossene Konten", () => {
    expect(nutzungFuerClient("FLO@x.de", ENV).ausgeschlossen).toBe(true);
    expect(nutzungFuerClient("FLO@x.de", ENV).testkonto).toBe(false);
  });
  it("meldet das Test-Konto der Browser-Abnahme als ausgeschlossen UND als Test-Konto", () => {
    // Nur das Test-Konto darf PostHog auf ausdrücklichen Schalter trotzdem
    // starten (posthog-config.darfStarten); das Konto des Betreibers nie.
    expect(nutzungFuerClient("abnahme-claude@redaktion.example", ENV)).toMatchObject({ ausgeschlossen: true, testkonto: true });
  });
  it("ohne Anmeldung oder ohne Secret gibt es kein Pseudonym", () => {
    expect(nutzungFuerClient(null, ENV)).toEqual({ pseudonym: null, ausgeschlossen: false, testkonto: false });
    expect(nutzungFuerClient("a@b.de", { ...ENV, ANALYTICS_PSEUDONYM_SECRET: "" }).pseudonym).toBeNull();
  });
});
