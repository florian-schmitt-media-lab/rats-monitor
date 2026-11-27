// Validiert das ?next-Ziel des Login-Gates GEGEN eine Allowlist der gegateten
// internen Seiten. Verhindert Open Redirects: nur exakte Treffer (oder Subpfade)
// von /feedback und /statistik passieren; alles andere fällt auf /feedback zurück.
// Rein + getestet; von der Login-Seite genutzt (window.location.href = ...).

const ALLOWED_BASES = ["/feedback", "/statistik"] as const;
const FALLBACK = "/feedback";

export function safeNextPath(next: string | null | undefined): string {
  if (!next || typeof next !== "string") return FALLBACK;
  // Muss ein site-relativer Pfad sein: genau ein führender Slash, kein
  // protokoll-relatives "//host", kein Backslash-Trick, kein "..".
  if (!next.startsWith("/") || next.startsWith("//")) return FALLBACK;
  if (next.includes("\\") || next.includes("..")) return FALLBACK;

  const path = next.split(/[?#]/)[0];
  for (const base of ALLOWED_BASES) {
    if (path === base || path.startsWith(`${base}/`)) return next;
  }
  return FALLBACK;
}
