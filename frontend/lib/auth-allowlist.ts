// Reine, testbare Zugangs-Logik für den Google-Login: „Ist diese E-Mail ein
// berechtigter Nutzer?" Berechtigt ist, wer eine E-Mail auf einer erlaubten
// Workspace-Domain hat ODER explizit auf der E-Mail-Allowlist steht.
//
// Bewusst OHNE Env-/DOM-Bezug (Regeln werden reingereicht) — die konkreten
// Werte kommen in lib/google-oauth.ts aus AUTH_ALLOWED_DOMAINS /
// AUTH_ALLOWED_EMAILS. So bleibt die Entscheidung isoliert mit Vitest prüfbar.
//
// Wichtig: die Domain-Prüfung matcht die EXAKTE Domain nach dem letzten "@"
// (kein Suffix-Vergleich) — sonst käme "redaktion.example.angreifer.com" durch.

/**
 * Domains, die fest im Code freigegeben sind, zusätzlich zu
 * AUTH_ALLOWED_DOMAINS. Standardmäßig leer: welche Workspace-Domains eure
 * Organisation zulässt, steht in der Env (`AUTH_ALLOWED_DOMAINS=verlag.de,
 * redaktion.verlag.de`). Wer eine Domain gegen versehentliches Entfernen aus
 * der Env absichern will, trägt sie hier ein; die Env kann sie dann nicht
 * entziehen, nur ergänzen. Ohne Eintrag hier und ohne Env darf sich niemand
 * über eine Domain anmelden, nur über AUTH_ALLOWED_EMAILS.
 */
export const LOGIN_DOMAINS: readonly string[] = [];

export type AllowRules = {
  /** Erlaubte Workspace-Domains, z.B. ["redaktion.example", "digital.example"]. */
  domains: string[];
  /** Explizit erlaubte Einzel-Adressen (z.B. ein Admin mit Gmail). */
  emails: string[];
};

/** Normalisiert eine E-Mail für den Vergleich (trim + lowercase). */
function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

/** Die Domain (alles nach dem letzten "@") einer E-Mail, normalisiert. */
function domainOf(email: string): string {
  const at = email.lastIndexOf("@");
  if (at < 0) return "";
  return email.slice(at + 1);
}

/**
 * Zerlegt eine komma-separierte Env-Var (Domains oder E-Mails) in eine
 * bereinigte, kleingeschriebene Liste (leere Einträge fallen weg).
 */
export function splitList(raw: string | undefined | null): string[] {
  if (!raw) return [];
  return raw
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
}

/**
 * Ist die E-Mail nach den Regeln zugangsberechtigt? True, wenn die Domain in
 * `rules.domains` liegt ODER die ganze Adresse in `rules.emails`. Case- und
 * whitespace-tolerant. Leere/ungültige Adressen sind nie berechtigt.
 */
export function isAllowedIdentity(email: string, rules: AllowRules): boolean {
  const normalized = normalizeEmail(email);
  if (!normalized || !normalized.includes("@")) return false;

  if (rules.emails.includes(normalized)) return true;

  const domain = domainOf(normalized);
  if (!domain) return false;
  return rules.domains.includes(domain);
}
