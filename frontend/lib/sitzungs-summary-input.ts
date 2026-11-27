// Der Modell-Input der Sitzungsvorschau — Spiegel von
// `summary_prompt.build_einladung_input` auf der Python-Seite.
//
// Warum hier überhaupt ein Zwilling: „Neu erstellen" läuft in der Web-App, der
// stündliche Pass in Python. Beide müssen DENSELBEN Input bauen, sonst
// erzeugt der Knopf etwas anderes als der Nachtlauf. Der veränderliche Teil
// (Prompt, Rahmen, Obergrenze) kommt deshalb als Daten aus dem publizierten
// Artefakt (`lib/sitzungs-prompt-artifact`); hier steht nur die Montage.
//
// Reine Funktion, kein I/O — dasselbe Muster wie lib/summary-input.ts.

const MONATE = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

/**
 * "2026-05-07" -> "7. Mai 2026". Zwilling zu `summary_prompt._datum_lang`.
 *
 * Ausgeschrieben, weil der Prompt numerische Datumsangaben verbietet: was im
 * Input schon richtig dasteht, muss das Modell nicht umformen. Was sich nicht
 * als Datum lesen lässt, bleibt stehen — geraten wird nichts.
 */
export function datumLang(iso: string | null | undefined): string {
  const teile = (iso || "").split("-");
  if (teile.length !== 3 || !teile.every((t) => /^\d+$/.test(t))) return iso || "";
  const [jahr, monat, tag] = teile.map((t) => Number(t));
  if (monat < 1 || monat > 12) return iso || "";
  return `${tag}. ${MONATE[monat - 1]} ${jahr}`;
}

export type EinladungsText = { label: string | null; text: string };

export function buildEinladungInput({
  prompt,
  inputPrefix,
  inputSuffix,
  maxEinladungen,
  texte,
  kommune,
  gremium,
  sitzungsdatum,
}: {
  /** Rollentext mit eingesetztem Gebiet (s. promptFuerSitzung). */
  prompt: string;
  inputPrefix: string;
  inputSuffix: string;
  maxEinladungen: number;
  /** Die Einladungs-Dokumente DIESER Sitzung, in Quell-Reihenfolge. */
  texte: EinladungsText[];
  kommune?: string | null;
  gremium?: string | null;
  sitzungsdatum?: string | null;
}): string {
  const kopf: string[] = [];
  if (gremium) kopf.push(`Gremium: ${gremium}`);
  if (kommune) kopf.push(`Kommune: ${kommune}`);
  if (sitzungsdatum) {
    const lang = datumLang(sitzungsdatum);
    if (lang) kopf.push(`Sitzungstermin: ${lang}`);
  }
  // Ein eigener, benannter Block je Dokument — sonst liest das Modell einen
  // Nachtrag als Fortsetzung der ersten Tagesordnung.
  const bloecke = texte
    .slice(0, maxEinladungen)
    .map(({ label, text }) => `\n=== EINLADUNG${label ? ` (${label})` : ""} START ===\n${text}`);
  return (
    prompt +
    (kopf.length ? `\n\n${kopf.join("\n")}` : "") +
    inputPrefix +
    bloecke.join("") +
    inputSuffix
  );
}
