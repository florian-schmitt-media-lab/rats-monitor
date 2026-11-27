// Die Zugangs-Regeln aus der Umgebung: feste LOGIN_DOMAINS (standardmäßig
// leer) plus was die
// Env-Vars ergänzen (Domains + Einzel-Allowlist). Eigene Datei OHNE
// google-auth-library, weil auch `proxy.ts` sie braucht (Cookie-Prüfung bei
// jedem Aufruf); `lib/google-oauth.ts` reicht sie für den Login-Callback durch.
// Die Env kann keine feste Domain entziehen.
import { type AllowRules, LOGIN_DOMAINS, splitList } from "./auth-allowlist";

export function getAllowRules(): AllowRules {
  return {
    domains: [...LOGIN_DOMAINS, ...splitList(process.env.AUTH_ALLOWED_DOMAINS)],
    emails: splitList(process.env.AUTH_ALLOWED_EMAILS),
  };
}
