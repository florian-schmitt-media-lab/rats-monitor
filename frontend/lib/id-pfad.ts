// Die Umrechnung `<slug>:<source_id>` ↔ zwei Pfadsegmente — einmal, für alle
// Detailseiten (Sitzung, Vorlage).
//
// **Warum zwei Pfadsegmente statt der Id mit Doppelpunkt:** Ein Doppelpunkt in
// einem Pfadsegment ist zwar erlaubt, wird aber von Encodern, Proxies und
// Copy-Paste-Kontexten uneinheitlich behandelt (mal `%3A`, mal roh) — dasselbe
// Dokument hätte zwei Schreibweisen. Geteilte Links sind hier öffentliche
// Schnittstelle (Lesezeichen, Feedback-Mails, Abo-Benachrichtigungen). Zwei
// Segmente sind eindeutig, lesbar und zerlegen die Id genau an der Stelle, an
// der sie zusammengesetzt wurde (`store.make_id` im Pipeline-Repo).

/**
 * `<slug>:<source_id>` → `<basis>/<slug>/<source_id>`; null bei kaputter Id.
 *
 * Geteilt wird am ERSTEN Doppelpunkt: der Slug enthält nie einen, die
 * Quell-Kennung sehr wohl (manches RIS führt Kennungen wie `VO/2026:12`).
 */
export function idZuPfad(basis: string, id: string): string | null {
  const i = (id || "").indexOf(":");
  if (i <= 0 || i === id.length - 1) return null;
  const slug = id.slice(0, i);
  const sourceId = id.slice(i + 1);
  return `${basis}/${encodeURIComponent(slug)}/${encodeURIComponent(sourceId)}`;
}

/** Der Rückweg: die beiden Segmente wieder zur Id. */
export function idAusPfad(slug: string, sourceId: string): string {
  return `${slug}:${sourceId}`;
}
