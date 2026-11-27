// Schutz vor XSS über feindliche URL-Schemata (z.B. `javascript:`) in href.
// Feedback-URLs (url/shareUrl) sind vom Absender frei setzbar (POST an die
// Feedback-API), werden aber im Admin-Panel als klickbare Links gerendert. Nur
// http(s) durchlassen; alles andere -> undefined (Aufrufer rendert dann Klartext
// statt eines Anchors).
export function safeHttpUrl(u?: string | null): string | undefined {
  if (!u) return undefined;
  const trimmed = u.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : undefined;
}
