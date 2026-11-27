// Die Zugangsentscheidung des Login-Callbacks: erst die Regeln aus Code und
// Env (synchron, ohne Bucket), dann die Freischaltungen aus der Mail an
// den Betreiber (zugang/freigaben.json). Nur abgewiesene Logins und per Mail
// Freigeschaltete lesen den Bucket, beides selten; deshalb kein Cache, und
// eine eben erteilte Freigabe wirkt beim nächsten Versuch sofort.
//
// Fällt der Bucket aus, wird gemeldet und abgewiesen: Code und Env tragen den
// Zugang der Redaktion weiter, nur die Mail-Freigaben fehlen so lange.

import { isAllowedIdentity, splitList, type AllowRules } from "./auth-allowlist";
import { domainVon, normiere } from "./zugang-anfrage";
import { freigabeFuer, type Freigaben } from "./zugang-freigaben";

export type ZugangsErgebnis =
  | { erlaubt: true; frei: boolean }
  | { erlaubt: false; domain: string };

export async function pruefeZugang(
  email: string,
  deps: {
    rules: AllowRules;
    ladeFreigaben: () => Promise<Freigaben>;
    melden: (err: unknown) => void;
  },
): Promise<ZugangsErgebnis> {
  if (isAllowedIdentity(email, deps.rules)) return { erlaubt: true, frei: false };
  try {
    if (freigabeFuer(await deps.ladeFreigaben(), email)) return { erlaubt: true, frei: true };
  } catch (err) {
    deps.melden(err);
  }
  return { erlaubt: false, domain: domainVon(email) };
}

/**
 * Wer Freischalt-Links bestätigen darf: fest im Code (standardmäßig leer,
 * wie LOGIN_DOMAINS) plus `ZUGANG_ADMIN_EMAILS` aus der Env. Der Link allein reicht nie: weitergeleitete
 * Mails und Scanner-Logs sollen niemanden freischalten können.
 */
export const ZUGANG_ADMINS: readonly string[] = [];

export function istZugangAdmin(email: string, envRaw: string | undefined): boolean {
  const e = normiere(email);
  return [...ZUGANG_ADMINS, ...splitList(envRaw)].includes(e);
}
