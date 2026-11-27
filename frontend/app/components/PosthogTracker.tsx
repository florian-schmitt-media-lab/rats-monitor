"use client";

// Startet das PostHog-Browser-Skript, sobald der Anmeldezustand feststeht.
// Die Regel steht in `lib/analytics/posthog-config.ts` (darfStarten), das Wie
// in `lib/analytics/posthog-client.ts`. Muss INNERHALB von <AppChrome> liegen,
// weil es dessen Anmeldezustand liest.
import { useEffect } from "react";
import { useAppChrome } from "@/app/components/AppChrome";
import { darfStarten, TEST_SCHALTER, testSchalterAn } from "@/lib/analytics/posthog-config";
import { OPT_OUT_STORAGE_KEY, resolveOptOut } from "@/lib/analytics/opt-out";
import { sendenErlaubt } from "@/lib/analytics/umgebung";

const KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? "";

function gespeicherterOptOut(): string | null {
  try {
    return window.localStorage.getItem(OPT_OUT_STORAGE_KEY);
  } catch {
    return null; // gesperrter Speicher (privates Fenster) heißt: kein Opt-out gespeichert
  }
}

/** `?posthog-test` für den Tab merken (Test-Konto der Browser-Abnahme). */
function testSchalter(): boolean {
  let gemerkt: string | null = null;
  try {
    gemerkt = window.sessionStorage.getItem(TEST_SCHALTER);
  } catch {
    return testSchalterAn(window.location.search, null).an; // gesperrter Speicher: nur die URL zählt
  }
  const { an, merken } = testSchalterAn(window.location.search, gemerkt);
  if (merken) {
    try {
      window.sessionStorage.setItem(TEST_SCHALTER, "1");
    } catch {
      return an; // nicht merkbar: gilt dann nur für diesen Seitenaufruf
    }
  }
  return an;
}

export default function PosthogTracker() {
  const { nutzung } = useAppChrome();

  // Den Schalter sofort beim ersten Laden merken: Explorer und Themen
  // schreiben die Adresszeile nach der Hydration auf ihre Filter um, bevor
  // `/api/auth/me` antwortet, und `?posthog-test` wäre dann schon weg. Für
  // echte Konten ist der gemerkte Schalter wirkungslos (`darfStarten`).
  useEffect(() => {
    testSchalter();
  }, []);

  useEffect(() => {
    if (!nutzung) return;
    // Die URL zählt mit, nicht nur der gespeicherte Schlüssel: `?no-track`
    // muss schon beim ersten Aufruf greifen, egal welcher Effekt zuerst läuft.
    const { optedOut } = resolveOptOut(window.location.search, gespeicherterOptOut());
    const lage = { pfad: window.location.pathname, key: KEY, pseudonym: nutzung.pseudonym,
                   ausgeschlossen: nutzung.ausgeschlossen, optedOut, erlaubt: sendenErlaubt(),
                   testkonto: nutzung.testkonto, testSchalter: nutzung.testkonto && testSchalter() };
    if (!darfStarten(lage) || !nutzung.pseudonym) return;
    void import("@/lib/analytics/posthog-client").then(({ startePosthog }) =>
      startePosthog(KEY, nutzung.pseudonym as string, { testkonto: nutzung.testkonto }));
  }, [nutzung]);

  return null;
}
