// TS-Port des Personen-Merge-Keys aus dem Pipeline-Repo (entities_merge.norm +
// _person_key). Muss denselben Key liefern wie die Python-Seite — Aenderungen an
// entities_merge.py hier nachziehen (person-match.test.ts spiegelt die Faelle).
// Die eigentliche Name->Person-Aufloesung (inkl. Stadt-Scoping/Homonym-Verwurf)
// liegt in summary-person-links.buildPersonLookup, nicht hier.
//
// Wichtig: die Normalisierung laeuft per NFKD, strippt aber KEINE kombinierenden
// Akzent-Zeichen (genau wie die Python-Seite). Zwei identisch geschriebene
// Namen konvergieren; "Müller" und "Mueller" bleiben bewusst getrennt (das ist
// die Semantik von entities_merge, nicht der umlaut-tolerante Suchvergleich in
// personen.ts).

// Satzzeichen/Anfuehrungszeichen, die norm() zu Space macht (identisch zur
// Python-Zeichenmenge in entities_merge.norm).
const PUNCT = new Set("„“”\"'’‚‘.,;:()-–—/");

// Titel/Anreden, die vor dem Personen-Vergleich fallen (norm()-Form).
const TITEL = new Set(["dr", "prof", "herr", "frau", "herrn"]);

/** Normierter Merge-Schluessel: NFKD -> lower -> Satzzeichen zu Space ->
 * Whitespace kollabieren. Port von entities_merge.norm. */
function norm(s: string): string {
  const lowered = (s || "").normalize("NFKD").toLowerCase();
  let out = "";
  for (const ch of lowered) out += PUNCT.has(ch) ? " " : ch;
  return out.split(/\s+/).filter(Boolean).join(" ");
}

/** Vergleichs-Key fuer Personennamen: "Nachname, Vorname" wird VOR norm()
 * umgedreht, Titel/Anreden werden gestrippt. Port von entities_merge._person_key. */
export function personKey(name: string): string {
  let s = name || "";
  if ((s.match(/,/g) || []).length === 1) {
    const [nachname, vorname] = s.split(",");
    s = `${vorname} ${nachname}`;
  }
  return norm(s)
    .split(" ")
    .filter((w) => w && !TITEL.has(w))
    .join(" ");
}
