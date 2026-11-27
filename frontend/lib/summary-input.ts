// Baut den Modell-Input der Zusammenfassungs-Regenerierung. Prompt UND der
// Rahmen um den Volltext (inputPrefix/inputSuffix = summary_prompt.INPUT_PREFIX/
// INPUT_SUFFIX) kommen als Daten aus dem publizierten Artefakt
// data/summary-prompt.json (lib/summary-prompt-data.ts) — ohne Feedback ist der
// Input damit byte-identisch zum Pipeline-Input ("der normale Weg"), ganz ohne
// zu pflegende TS-Kopie des Prompt-Texts. Nur der Feedback-Anhang ist
// frontend-eigen (existiert in der Pipeline nicht).

import { datumLang } from "./sitzungs-summary-input";

/**
 * Kopfzeile aus dem Index vor dem Volltext-Rahmen: Kommune und Datum.
 * Zwilling zu `summary_prompt.kopf_fuer` (gleiche Zeichen). Viele Papiere nennen
 * ihre Kommune nicht, und ohne Angabe schrieb das Modell für die Berichte
 * einer Gemeinde "Stadtverwaltung". Fehlendes bleibt weg.
 */
export function vorlagenKopf(
  rec: {
    slug?: string | null;
    kommune?: string | null;
    stadt?: string | null;
    freigabedatum?: string | null;
  },
  // summary_prompt.KOMMUNEN_AMTLICH aus dem Artefakt (`kommunenAmtlich`): elf
  // Kommunen fuehrt der Index nur mit dem Ortsnamen, ohne "Gemeinde"/"Stadt".
  kommunenAmtlich: Record<string, string> = {},
): string {
  const zeilen: string[] = [];
  const kommune = (kommunenAmtlich[rec.slug ?? ""] || rec.kommune || rec.stadt || "").trim();
  if (kommune) zeilen.push(`Kommune: ${kommune}`);
  const datum = (rec.freigabedatum || "").slice(0, 10);
  if (datum) zeilen.push(`Datum der Vorlage: ${datumLang(datum)}`);
  return zeilen.length ? `\n\n${zeilen.join("\n")}` : "";
}

export function buildSummaryInput(opts: {
  prompt: string;
  volltext: string;
  inputPrefix: string;
  inputSuffix: string;
  // Zusatzkontext einer Vorlage mit protokolliertem Beratungsergebnis
  // (Protokollauszüge bzw. Beratungsfolge). Kommt fertig aus
  // data/summary-kontext.json — zusammengesetzt hat ihn die Pipeline
  // (summary_prompt.ergebnis_kontext), damit es hier keine zweite,
  // driftende Fassung der Regeln gibt.
  kontext?: string;
  /** Kopfzeile aus `vorlagenKopf`, steht vor dem Volltext-Rahmen. */
  kopf?: string;
  oldSummary?: string;
  feedback?: string;
}): string {
  let input =
    opts.prompt +
    (opts.kopf ?? "") +
    opts.inputPrefix +
    opts.volltext +
    opts.inputSuffix +
    (opts.kontext ?? "");

  const feedback = (opts.feedback ?? "").trim();
  if (feedback) {
    // Die Vorgaengerfassung nur ankuendigen, wenn es sie WIRKLICH gibt. Seit
    // dem On-Demand-Erstellen ist der andere Fall erreichbar: summaries.json
    // geht mit max-age=300 raus, der Server sieht eine gerade erzeugte
    // Zusammenfassung also bis zu fuenf Minuten lang noch nicht. Ohne diese
    // Bedingung stand im Modell-Input "Eine vorherige Version dieser
    // Zusammenfassung war:" und darunter nichts. Das Feedback selbst geht in
    // beiden Faellen mit — es still zu verwerfen waere schlimmer.
    const alt = (opts.oldSummary ?? "").trim();
    if (alt) {
      input +=
        "\n\nEine vorherige Version dieser Zusammenfassung war:\n" +
        "=== ALTE ZUSAMMENFASSUNG START ===\n" +
        alt +
        "\n=== ALTE ZUSAMMENFASSUNG ENDE ===";
    }
    input +=
      "\n\nNutzer-Feedback zur Ueberarbeitung:\n" +
      "=== FEEDBACK START ===\n" +
      feedback +
      "\n=== FEEDBACK ENDE ===\n\n" +
      "Beruecksichtige das Feedback. Erstelle eine neue, ueberarbeitete " +
      "Kurzzusammenfassung streng nach den obigen Regeln.";
  }
  return input;
}
