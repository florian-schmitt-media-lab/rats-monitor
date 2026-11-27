// Freischaltungen aus der Mail an den Betreiber: Domains und Einzeladressen, die sich
// zusätzlich zu LOGIN_DOMAINS (Code) und AUTH_ALLOWED_* (Env) anmelden dürfen.
// Liegt als zugang/freigaben.json im privaten Bucket (lib/zugang-store.ts).
//
// Reine Logik. Nur hinzufügen, nie entfernen: wer eine Freigabe zurücknehmen
// will, streicht sie in der Datei und dreht USER_SESSION_SECRET, denn wer schon
// drin ist, trägt den Stempel `frei` im Cookie (lib/user-session-core.ts).

import { domainVon, istDomain, istFreemail, normiere, type FreigabeArt } from "./zugang-anfrage";

type Vermerk = { seit: string; durch: string };
export type Freigaben = {
  v: 1;
  domains: Record<string, Vermerk>;
  adressen: Record<string, Vermerk>;
};

export const LEER: Freigaben = { v: 1, domains: {}, adressen: {} };

function istObjekt(x: unknown): x is Record<string, unknown> {
  return Boolean(x) && typeof x === "object" && !Array.isArray(x);
}

export function parseFreigaben(raw: unknown): Freigaben {
  if (raw == null) return LEER;
  const r = raw as Record<string, unknown>;
  if (r.v !== 1 || !istObjekt(r.domains) || !istObjekt(r.adressen)) {
    throw new Error("zugang/freigaben.json: unbekannte Form");
  }
  return r as unknown as Freigaben;
}

/** Wodurch die Adresse freigegeben ist, oder null. */
export function freigabeFuer(f: Freigaben, email: string): FreigabeArt | null {
  const e = normiere(email);
  if (!e.includes("@")) return null;
  if (Object.hasOwn(f.adressen, e)) return "adresse";
  return Object.hasOwn(f.domains, domainVon(e)) ? "domain" : null;
}

/** Fügt eine Freigabe hinzu. Schon vorhanden: unverändert, `neu: false`. Unform wirft. */
export function fuegeHinzu(
  f: Freigaben,
  x: { art: FreigabeArt; wert: string; durch: string; jetzt: string },
): { freigaben: Freigaben; neu: boolean } {
  const wert = normiere(x.wert);
  if (x.art === "domain") {
    if (!istDomain(wert) || istFreemail(wert)) throw new Error(`Keine freischaltbare Domain: ${wert}`);
  } else if (!istDomain(domainVon(wert)) || wert.indexOf("@") <= 0) {
    throw new Error("Keine gültige Adresse");
  }
  const feld = x.art === "domain" ? "domains" : "adressen";
  if (Object.hasOwn(f[feld], wert)) return { freigaben: f, neu: false };
  return {
    freigaben: { ...f, [feld]: { ...f[feld], [wert]: { seit: x.jetzt, durch: x.durch } } },
    neu: true,
  };
}
