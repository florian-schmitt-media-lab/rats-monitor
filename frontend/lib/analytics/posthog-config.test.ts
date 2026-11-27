// Startregel und Init-Optionen des PostHog-Browser-Skripts (Prüfstelle 2,
// abgestimmt 2026-09-23): das Skript lädt nur für Angemeldete, nie
// für ausgeschlossene Konten, nie bei Opt-out, nur in Production.
import { describe, it, expect } from "vitest";
import {
  darfStarten, initOptionen, istAdminPfad, KANAL_PFAD, testSchalterAn, vorDemSenden,
} from "./posthog-config";

const JA = { key: "phc_x", pseudonym: "aaaaaaaaaaaaaaaa", ausgeschlossen: false, pfad: "/explorer",
             optedOut: false, erlaubt: true, testkonto: false, testSchalter: false };

describe("darfStarten", () => {
  it("startet für einen angemeldeten, nicht ausgeschlossenen Nutzer in Production", () => {
    expect(darfStarten(JA)).toBe(true);
  });
  it("startet nie ohne Pseudonym (nicht angemeldet oder Secret fehlt)", () => {
    expect(darfStarten({ ...JA, pseudonym: null })).toBe(false);
  });
  it("startet nie für ein Konto auf der Ausschlussliste", () => {
    // Der Betreiber baut die App; seine Arbeit ist keine Nutzung der Redaktion.
    expect(darfStarten({ ...JA, ausgeschlossen: true })).toBe(false);
  });
  it("respektiert ?no-track bzw. den gespeicherten Opt-out", () => {
    expect(darfStarten({ ...JA, optedOut: true })).toBe(false);
  });
  it("startet nicht in Preview oder next dev", () => {
    expect(darfStarten({ ...JA, erlaubt: false })).toBe(false);
  });
  it("startet nicht ohne Projekt-Key", () => {
    expect(darfStarten({ ...JA, key: "" })).toBe(false);
  });
});

describe("initOptionen", () => {
  const o = initOptionen("aaaaaaaaaaaaaaaa");

  it("zählt keine Seitenaufrufe doppelt: die kommen aus dem Journal-Export", () => {
    expect(o.capture_pageview).toBe(false);
    expect(o.capture_pageleave).toBe(false);
  });
  it("maskiert im Replay alle Texteingaben", () => {
    expect(o.session_recording?.maskAllInputs).toBe(true);
  });
  it("identifiziert von Anfang an mit dem Pseudonym", () => {
    expect(o.bootstrap?.distinctID).toBe("aaaaaaaaaaaaaaaa");
    expect(o.bootstrap?.isIdentifiedID).toBe(true);
    expect(o.person_profiles).toBe("identified_only");
  });
  it("sendet über den eigenen Pfad, ohne Wörter aus Adblock-Listen", () => {
    expect(o.api_host).toBe(KANAL_PFAD);
    expect(KANAL_PFAD).not.toMatch(/analytics|track|collect|ingest|beacon|posthog/i);
  });
  it("legt kein Cookie auf der ganzen Domain ab", () => {
    expect(o.persistence).toBe("localStorage");
  });
  it("misst Web Vitals selbst, unabhängig vom Schalter im PostHog-Projekt", () => {
    // Ohne lokale Angabe entschiede die Projekt-Einstellung, und niemand sähe
    // im Code, ob gemessen wird. TTFB kennt posthog-js nicht, das misst
    // `ladezeit.ts` (art: dokument).
    expect(o.capture_performance).toEqual({
      web_vitals: true, web_vitals_allowed_metrics: ["LCP", "INP", "CLS", "FCP"],
    });
  });
  it("lädt zur Laufzeit keine Skripte von PostHog nach", () => {
    expect(o.disable_external_dependency_loading).toBe(true);
  });
});

describe("Admin-Bereich bleibt draußen", () => {
  // /feedback zeigt Namen, Adressen und Freitext ANDERER Redakteure,
  // /statistik/protokoll deren Suchbegriffe. Wer das Admin-Passwort hat und
  // nicht auf der Ausschlussliste steht, darf davon nichts nach PostHog tragen,
  // weder als Klick noch als Aufzeichnung (Codex-Stop-Review 2026-09-23).
  it("erkennt Admin-Pfade samt Unterseiten", () => {
    for (const p of ["/feedback", "/feedback/", "/statistik", "/statistik/protokoll", "/login"]) {
      expect(istAdminPfad(p)).toBe(true);
    }
    for (const p of ["/", "/explorer", "/feedbackformular", "/vorlage/melle/1", "/anmelden"]) {
      expect(istAdminPfad(p)).toBe(false);
    }
  });

  it("startet dort gar nicht erst", () => {
    expect(darfStarten({ ...JA, pfad: "/feedback" })).toBe(false);
    expect(darfStarten({ ...JA, pfad: "/explorer" })).toBe(true);
  });

  it("verwirft jedes Ereignis, auch Aufzeichnungen, nach einem Wechsel in den Admin-Bereich", () => {
    const ev = { event: "$snapshot", properties: {} };
    expect(vorDemSenden("/statistik/protokoll", ev)).toBeNull();
    expect(vorDemSenden("/explorer", ev)).toBe(ev);
  });
});

describe("Test-Konto der Browser-Abnahme", () => {
  // Es zählt nirgends (ausgeschlossen). PostHog startet dafür nur, wenn eine
  // Abnahme es mit `?posthog-test` ausdrücklich verlangt, und dann trägt jedes
  // Ereignis `testkonto: true`, das der Test-Filter im PostHog-Projekt ausblendet.
  const TEST = { ...JA, ausgeschlossen: true, testkonto: true };

  it("startet ohne Schalter nicht", () => {
    expect(darfStarten(TEST)).toBe(false);
  });
  it("startet mit Schalter", () => {
    expect(darfStarten({ ...TEST, testSchalter: true })).toBe(true);
  });
  it("der Schalter öffnet nie ein ausgeschlossenes echtes Konto", () => {
    expect(darfStarten({ ...JA, ausgeschlossen: true, testSchalter: true })).toBe(false);
  });
  it("der Schalter hebt Opt-out, Umgebung und Admin-Bereich nicht auf", () => {
    const an = { ...TEST, testSchalter: true };
    expect(darfStarten({ ...an, optedOut: true })).toBe(false);
    expect(darfStarten({ ...an, erlaubt: false })).toBe(false);
    expect(darfStarten({ ...an, pfad: "/statistik" })).toBe(false);
  });

  it("merkt sich den Schalter für den Tab, damit er Seitenaufrufe überlebt", () => {
    expect(testSchalterAn("?posthog-test", null)).toEqual({ an: true, merken: true });
    expect(testSchalterAn("?x=1&posthog-test=1", null)).toEqual({ an: true, merken: true });
    expect(testSchalterAn("", "1")).toEqual({ an: true, merken: false });
    expect(testSchalterAn("?q=posthog-test", null)).toEqual({ an: false, merken: false });
    expect(testSchalterAn("", null)).toEqual({ an: false, merken: false });
  });

  it("markiert jedes Ereignis des Test-Kontos", () => {
    const ev = { event: "ladezeit", properties: { art: "suche" } };
    expect(vorDemSenden("/explorer", ev, true)).toEqual({
      event: "ladezeit", properties: { art: "suche", testkonto: true },
    });
    expect(vorDemSenden("/explorer", { event: "x", properties: {} })).toEqual({ event: "x", properties: {} });
  });

  it("markiert auch ein Ereignis ohne Eigenschaften", () => {
    expect(vorDemSenden("/explorer", { event: "x" }, true)).toEqual({ event: "x", properties: { testkonto: true } });
  });

  it("markiert über die Init-Optionen", () => {
    const o = initOptionen("aaaaaaaaaaaaaaaa", { testkonto: true });
    expect(o.before_send({ event: "x", properties: {} })).toMatchObject({ properties: { testkonto: true } });
  });
});
