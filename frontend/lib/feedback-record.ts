// lib/feedback-record.ts
//
// Reine, deterministische Helfer zum Persistieren von Redakteur-Feedback in
// einem privaten GCS-Bucket: ein JSON-Objekt pro Feedback unter dem Prefix
// `feedback/`, optional ein Screenshot-Objekt daneben.
//
// Bewusst ohne I/O und ohne `@google-cloud/storage` — das eigentliche Schreiben
// nach GCS liegt in der aufrufenden API-Route. Alle Zeit-/Zufallswerte werden
// injiziert (`now`/`rand`), damit die Helfer testbar und deterministisch sind
// (nie Date.now/Math.random/crypto hier drin).
//
// Die Feedback-ID kommt teils vom Client zurück (Screenshot-Upload) → vor dem
// Bauen von GCS-Object-Keys IMMER `isValidFeedbackId` prüfen (Path-Traversal-
// Schutz).

import type { FeedbackPayload } from "@/lib/feedback-email";
// Hinweis: `import type` wird zur Laufzeit vollständig entfernt, daher greift der
// `@/`-Alias hier nur für den Typecheck (tsconfig-Pfade) — kein Runtime-Resolve.

export function newFeedbackId(now: number, rand: string): string {
  return `${now.toString(36)}-${rand}`;
}

const FEEDBACK_ID_RE = /^[A-Za-z0-9_-]{1,128}$/;

export function isValidFeedbackId(id: unknown): boolean {
  return typeof id === "string" && FEEDBACK_ID_RE.test(id);
}

export type ScreenshotExt = "png" | "jpeg" | "webp";

// Die gekappte Payload plus vom Server vergebene Felder: eine `id`, ein ISO-
// `receivedAt` und — falls ein Screenshot gespeichert wurde — dessen Endung.
export type StoredFeedback = FeedbackPayload & {
  id: string;
  receivedAt: string;
  screenshotExt?: ScreenshotExt;
  // ISO-Zeitpunkt, zu dem ein Admin das Feedback in /feedback als behandelt
  // markiert hat. Fehlt = offen (auch bei allen Alt-Einträgen).
  handledAt?: string;
};

export function feedbackJsonKey(id: string): string {
  return `feedback/${id}.json`;
}

export function screenshotObjectKey(id: string, ext: ScreenshotExt): string {
  return `feedback/${id}.${ext}`;
}

export function screenshotContentType(ext: ScreenshotExt): string {
  switch (ext) {
    case "png":
      return "image/png";
    case "jpeg":
      return "image/jpeg";
    case "webp":
      return "image/webp";
  }
}

// Baut das persistierte Feedback-Objekt: neue Kopie der Payload plus die
// Server-Felder. Mutiert die Eingabe nicht; `screenshotExt` wird nur gesetzt,
// wenn eine Endung übergeben wurde. Enthält bewusst kein rohes Screenshot-Data-
// URL-Feld (das Bild liegt separat als GCS-Objekt).
export function buildStoredFeedback(
  payload: FeedbackPayload,
  opts: { id: string; receivedAt: string; screenshotExt?: ScreenshotExt },
): StoredFeedback {
  const stored: StoredFeedback = {
    ...payload,
    id: opts.id,
    receivedAt: opts.receivedAt,
  };
  if (opts.screenshotExt !== undefined) {
    stored.screenshotExt = opts.screenshotExt;
  }
  return stored;
}

// Der Protokoll-Text einer Zusammenfassungs-Regenerierung ("Erneut erstellen"-
// Button): alt/neu/Feedback als klar getrennte Blöcke. Landet als message in
// einem normalen Feedback-Eintrag (type "summary-regeneration") und wird in
// der /feedback-Übersicht wie jedes andere Feedback angezeigt/gelöscht.
//
// Fuer den zweiten Anlass (erstmals erstellt) ruft man `summaryProtokoll`, das
// je nach Anlass diese Funktion oder die Erst-Fassung waehlt.
export function buildSummaryRegenerationMessage(opts: {
  vorlageId: string;
  betreff: string | null;
  oldSummary: string;
  newSummary: string;
  feedback: string;
}): string {
  const head = opts.betreff
    ? `Kurzzusammenfassung neu generiert: ${opts.betreff} (${opts.vorlageId})`
    : `Kurzzusammenfassung neu generiert (${opts.vorlageId})`;
  return [
    head,
    "",
    "--- Alte Zusammenfassung ---",
    opts.oldSummary,
    "",
    "--- Neue Zusammenfassung ---",
    opts.newSummary,
    "",
    "--- Nutzer-Feedback ---",
    opts.feedback.trim() || "(leer)",
  ].join("\n");
}

// Sortiert neueste zuerst nach `receivedAt` (ISO-Strings vergleichen lexiko-
// grafisch). Gibt ein NEUES Array zurück (mutiert die Eingabe nicht); bei
// gleichem Timestamp bleibt die Eingabereihenfolge erhalten (stabiler Sort).
export function sortByReceivedAtDesc(list: StoredFeedback[]): StoredFeedback[] {
  return [...list].sort((a, b) => {
    if (a.receivedAt < b.receivedAt) return 1;
    if (a.receivedAt > b.receivedAt) return -1;
    return 0;
  });
}

// Reihenfolge der /feedback-Übersicht: offene oben als Arbeitsstapel,
// behandelte darunter; innerhalb beider Gruppen neueste zuerst.
export function sortOpenFirst(list: StoredFeedback[]): StoredFeedback[] {
  const sorted = sortByReceivedAtDesc(list);
  return [...sorted.filter((f) => !f.handledAt), ...sorted.filter((f) => f.handledAt)];
}

/**
 * Aus welchem Anlass wurde eine Kurzzusammenfassung erzeugt?
 *
 * Abgeleitet aus dem, was im Bestand steht, NICHT aus einer Behauptung des
 * Clients: erstellt ein Kollege zwischen Seitenaufbau und Klick dieselbe
 * Zusammenfassung, sieht der Server das und protokolliert korrekt alt/neu.
 *
 * Reiner Leerraum zaehlt als "keine" — dieselbe Regel wie
 * build_summaries._has_summary.
 */
export function summaryAnlass(vorhanden: string | null | undefined): SummaryAnlass {
  return (vorhanden ?? "").trim() ? "neuerstellung" : "erstellung";
}

export type SummaryAnlass = "erstellung" | "neuerstellung";

/**
 * Was der Vorgang in der /feedback-Uebersicht hinterlaesst: Badge-Typ und Text.
 *
 * Die Erst-Erstellung bekommt eine eigene Fassung statt der Regenerierungs-
 * Vorlage mit leeren Rubriken. Es gibt weder eine Vorgaengerfassung noch ein
 * Feedback-Feld (beim ersten Mal zeigt die Oberflaeche nur den Knopf), und zwei
 * Ueberschriften ohne Inhalt darunter waeren Rauschen in einer Liste, die man
 * durchsieht.
 *
 * Der eigene Typ macht die Ausnahme von der Alters-Bremse zaehlbar: in
 * /feedback laesst sich damit beantworten, wie oft die Redaktion das Archiv
 * wirklich auf Zuruf zusammenfassen laesst.
 */
export function summaryProtokoll(opts: {
  vorlageId: string;
  betreff: string | null;
  oldSummary: string | null | undefined;
  newSummary: string;
  feedback: string;
}): { type: "summary-regeneration" | "summary-erstellung"; message: string } {
  if (summaryAnlass(opts.oldSummary) === "neuerstellung") {
    return {
      type: "summary-regeneration",
      message: buildSummaryRegenerationMessage({
        vorlageId: opts.vorlageId,
        betreff: opts.betreff,
        oldSummary: opts.oldSummary ?? "",
        newSummary: opts.newSummary,
        feedback: opts.feedback,
      }),
    };
  }
  const kopf = opts.betreff
    ? `Kurzzusammenfassung erstmals erstellt: ${opts.betreff} (${opts.vorlageId})`
    : `Kurzzusammenfassung erstmals erstellt (${opts.vorlageId})`;
  return { type: "summary-erstellung", message: [kopf, "", opts.newSummary].join("\n") };
}

/**
 * Das Badge je Vorgangsart in der /feedback-Uebersicht.
 *
 * Bewusst eine vollstaendige Record-Zuordnung statt Literal-Vergleichen in der
 * Ansicht: TypeScript erzwingt damit, dass ein dritter Typ nicht ohne Badge
 * durchrutscht (er erschiene sonst als ganz normales Redakteur-Feedback).
 */
export const FEEDBACK_TYPE_LABEL: Record<
  NonNullable<FeedbackPayload["type"]>,
  string
> = {
  "summary-regeneration": "Zusammenfassung neu erstellt",
  "summary-erstellung": "Zusammenfassung erstmals erstellt",
  "kommune-wunsch": "Kommunen-Wunsch",
  "mail-feedback": "Feedback zu einer Abo-Mail",
};
