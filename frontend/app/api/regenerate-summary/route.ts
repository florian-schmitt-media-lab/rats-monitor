// POST /api/regenerate-summary — Kurzzusammenfassung einer Vorlage erzeugen.
//
// ZWEI ANLÄSSE, ein Endpunkt (der Name ist historisch):
//   - "Neu erstellen" über eine vorhandene Zusammenfassung, mit optionalem
//     Nutzer-Feedback im Modell-Input.
//   - Erstmalige Erzeugung auf Zuruf für eine Vorlage, die noch keine hat.
//     Das sind praktisch immer Archiv-Vorlagen: der stündliche Lauf lässt alles
//     älter als SUMMARY_MAX_ALTER_TAGE aus, weil es Geld kostet, rund 1.800
//     Altvorlagen pauschal zusammenzufassen, die vielleicht niemand liest. Die
//     Bremse bleibt deshalb am Job; hier löst ein Mensch einzeln aus.
// Welcher Anlass vorliegt, leitet der Server aus dem Bestand ab (summaryAnlass),
// er wird nie vom Client behauptet.
//
// Nur für eingeloggte Google-Nutzer (rm_user-Session; die Allowlist wurde
// bereits beim Login geprüft). Generiert die Zusammenfassung einer Vorlage
// über den "normalen Weg" der Pipeline: Prompt + Modell kommen aus dem von
// build_summaries.py publizierten Artefakt (data/summary-prompt.json), der
// Volltext aus dem Text-Sidecar. Optionales Nutzer-Feedback fließt in den
// Modell-Input ein. Das Ergebnis wird für ALLE Besucher in data/summaries.json
// gespeichert (Generation-Precondition gegen den stündlichen Pipeline-Lauf)
// und jeder Vorgang als Feedback-Eintrag (alt/neu/Feedback) im privaten
// Bucket protokolliert — bewusst OHNE Mail (nur /feedback-Übersicht).
//
// Der Client schickt NUR { vorlageId, feedback? } — PDF-URL, Vorlagenart,
// Betreff und alte Zusammenfassung leitet der Server aus den
// vertrauenswürdigen Indexen ab (keine client-kontrollierten URLs, kein SSRF).

import { randomUUID } from "crypto";
import { revalidatePath } from "next/cache";
import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { getExplorerData, type Vorlage } from "@/lib/explorer-data";
import { getPersonIndex } from "@/lib/personen-data";
import {
  buildPersonLookup,
  annotateSummary,
  type SummarySegment,
} from "@/lib/summary-person-links";
import { newFeedbackId, summaryAnlass, summaryProtokoll } from "@/lib/feedback-record";
import { saveFeedback } from "@/lib/feedback-store";
import { OpenAIError, generateSummary } from "@/lib/openai-summary";
import { consumeRegenerateLimit } from "@/lib/regenerate-rate-limit";
import { bustSummariesCache, getSummaries } from "@/lib/summaries-data";
import { zuInvalidierendePfade } from "@/lib/summaries-invalidierung";
import { saveSummary } from "@/lib/summaries-store";
import { buildSummaryInput, vorlagenKopf } from "@/lib/summary-input";
import { stripMarkupTags } from "@/lib/summary-markup";
import { getSummaryKontext } from "@/lib/summary-kontext-data";
import { FEHLER_KEIN_PROMPT, FEHLER_KEIN_VOLLTEXT } from "@/lib/summary-ui";
import { promptFuerVorlage } from "@/lib/summary-prompt-artifact";
import { getSummaryPromptArtifact } from "@/lib/summary-prompt-data";
import {
  OCR_BLANK_URL,
  anlagenFuerDeckblatt,
  mainDocument,
  sidecarMarkupUrl,
  sidecarTextUrl,
} from "@/lib/text-sidecar";
import { getUserSession } from "@/lib/user-session";

export const dynamic = "force-dynamic";

const MAX_FEEDBACK_LEN = 2000;

// generated_at im Format der Pipeline (_now_iso: Sekunden-Präzision, +00:00).
function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
}

/** Sidecar-Text oder "".
 *
 * Ein 404 ist hier der Normalfall und kein Fehler: das Markup-Sidecar gibt es
 * nur für Vorlagen mit registriertem Prompt und erst seit dem Markup-Backfill.
 * Ein echter Netzfehler ist einer, wird aber bewusst nur gemeldet statt
 * geworfen — der Aufrufer fällt dann auf die nächste Quelle zurück, und ein
 * hakendes GCS soll "Erneut erstellen" nicht scheitern lassen (Regel aus
 * frontend/CLAUDE.md: silent fallback heißt reporten, nicht schlucken).
 */
/** Text der Anlagen eines von der OCR bestätigten Deckblatts, sonst "". */
async function anlagenText(rec: Vorlage, request: NextRequest): Promise<string> {
  let blank = new Map<string, number>();
  try {
    const raw = await fetchSidecar(OCR_BLANK_URL, request);
    const keys: Record<string, unknown> = (raw.trim() && JSON.parse(raw)?.keys) || {};
    blank = new Map(
      Object.entries(keys).filter((e): e is [string, number] => typeof e[1] === "number"),
    );
  } catch {
    return "";
  }
  const teile: string[] = [];
  for (const d of anlagenFuerDeckblatt(rec, blank)) {
    const t = (await fetchSidecar(sidecarTextUrl(rec, d), request)).trim();
    if (t) teile.push(t);
  }
  return teile.join("\n\n");
}

async function fetchSidecar(url: string, request: NextRequest): Promise<string> {
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) {
      // 404 ist der Normalfall (s.o.). ALLES andere ist ein echter Ausfall von
      // GCS und darf nicht stumm bleiben: fallen Markup UND Klartext
      // gleichzeitig aus, sieht der Nutzer nur "kein maschinenlesbarer Text"
      // und niemand erfährt, warum. Bewusst nicht nur 5xx — ein 403 (IAM,
      // Bucket-Richtlinie) und ein 429 (Kontingent) sehen für den Aufrufer
      // genauso aus wie ein fehlendes Sidecar, sind aber Störungen.
      if (res.status !== 404) {
        void reportServerError(new Error(`Sidecar ${res.status}: ${url}`), {
          source: "server-api",
          url: request.url,
          custom_context: {
            route: "regenerate-summary", step: "sidecar-fetch",
            sidecar: url, status: res.status,
          },
        });
      }
      return "";
    }
    const text = await res.text();
    return text.trim() ? text : "";
  } catch (err) {
    void reportServerError(err, {
      source: "server-api",
      url: request.url,
      custom_context: { route: "regenerate-summary", step: "sidecar-fetch", sidecar: url },
    });
    return "";
  }
}

export async function POST(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) {
      return NextResponse.json({ error: "Nicht angemeldet" }, { status: 401 });
    }

    let body: unknown;
    try {
      body = await request.json();
    } catch {
      return NextResponse.json({ error: "Ungültiger Request-Body" }, { status: 400 });
    }
    const { vorlageId: rawId, feedback: rawFeedback } = (body ?? {}) as {
      vorlageId?: unknown;
      feedback?: unknown;
    };
    const vorlageId = typeof rawId === "string" ? rawId.trim() : "";
    if (!vorlageId) {
      return NextResponse.json({ error: "vorlageId fehlt" }, { status: 400 });
    }
    // Steuerzeichen raus (Newline/Tab bleiben — Textarea-Eingabe), dann kappen.
    const feedback =
      typeof rawFeedback === "string"
        ? rawFeedback.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "").trim().slice(0, MAX_FEEDBACK_LEN)
        : "";

    const limit = consumeRegenerateLimit(session.email);
    if (!limit.allowed) {
      return NextResponse.json(
        { error: `Limit erreicht — bitte in ${Math.ceil(limit.retryAfterSec / 60)} Min. erneut versuchen.` },
        { status: 429, headers: { "Retry-After": String(limit.retryAfterSec) } },
      );
    }

    // Alles Weitere kommt aus den vertrauenswürdigen Indexen, nie vom Client.
    // Die vier Reads sind unabhängig -> parallel (zählt nur bei kalten
    // Modul-TTL-Caches, dort spart es die seriellen HTTPS-GETs).
    const [records, summaries, artifact, kontexte] = await Promise.all([
      getExplorerData(),
      getSummaries(),
      getSummaryPromptArtifact(),
      getSummaryKontext(),
    ]);
    const rec = records.find((v) => v.id === vorlageId);
    if (!rec) {
      return NextResponse.json({ error: "Vorlage nicht gefunden" }, { status: 404 });
    }
    // Zwei Anlässe, ein Endpunkt. Welcher es ist, entscheidet der BESTAND, nicht
    // der Client: erzeugt ein Kollege dieselbe Zusammenfassung zwischen
    // Seitenaufbau und Klick, ist es eine Neuerstellung, und das Protokoll trägt
    // korrekt alt/neu. Fehlt sie, ist es die erstmalige Erzeugung auf Zuruf —
    // praktisch immer eine Archiv-Vorlage, die der stündliche Lauf wegen
    // SUMMARY_MAX_ALTER_TAGE auslässt (bewusste Kostenentscheidung; die Bremse
    // bleibt am Job, hier zahlt ein Mensch pro Klick).
    const oldSummary: string | undefined = summaries[vorlageId];
    const anlass = summaryAnlass(oldSummary);

    if (!artifact) {
      return apiServerError(new Error("summary-prompt.json fehlt/unlesbar"), request, {
        route: "regenerate-summary",
        user_message: "Prompt-Konfiguration nicht verfügbar",
        custom_context: { step: "prompt-artifact", vorlageId },
      });
    }
    // Hat die Vorlage ihre Beratungsstation schon passiert, gilt der
    // Protokoll-Prompt und der Protokollauszug geht mit — sonst regenerierte
    // "Erneut erstellen" ein "soll beschließen" über einen längst gefallenen
    // Beschluss. Beides kommt fertig aus den Pipeline-Artefakten.
    const art = rec.vorlagenart ?? "";
    const stand = kontexte[vorlageId];
    // Registry-Treffer UND eingesetztes Gebiet in einem Schritt: seit v8 trägt
    // der Rollentext den Platzhalter {GEBIET}, den die Pipeline aus dem Slug
    // füllt. Ohne dieselbe Ersetzung hier liefe "Neu erstellen" in den
    // Kommunen eines zweiten Gebiets unter der Rolle des Standard-Gebiets (oder schickte
    // "{GEBIET}" wörtlich ans Modell).
    const prompt = promptFuerVorlage(artifact, {
      vorlagenart: art,
      slug: rec.slug ?? null,
      mitKontext: Boolean(stand),
    });
    if (!prompt) {
      // Mit Code, damit die Ansicht den Knopf nicht als Defekt meldet: fuer eine
      // Art ohne Prompt bessert kein Nachklicken etwas.
      return NextResponse.json(
        { error: "Für diese Vorlagenart ist kein Prompt hinterlegt", code: FEHLER_KEIN_PROMPT },
        { status: 400 },
      );
    }

    // Gilt fuer diese Art ueberhaupt ein Protokoll-Prompt? Danach richtet sich,
    // ob der Protokollauszug mitgeht und ob der Beratungsstand mitgeschrieben
    // wird — beides waere mit dem Vorlagen-Prompt falsch (er kennt die
    // Fallunterscheidung A-F nicht).
    const hatProtokollPrompt = Boolean(
      artifact.promptsProtokollTemplates[art.trim()] || artifact.promptsProtokoll[art.trim()],
    );

    const doc = mainDocument(rec);
    if (!doc) {
      return NextResponse.json({ error: "Vorlage hat kein Dokument" }, { status: 404 });
    }
    // Markup-Sidecar zuerst: es trägt Fettungen und Durchstreichungen und ist
    // damit die bessere Grundlage, besonders bei Änderungsanträgen. Fehlt es
    // (Bild-Scan, Altbestand vor dem Markup-Backfill), gilt der Klartext —
    // derselbe Rückfall wie in der Pipeline (build_summaries._volltext_fuer),
    // damit "Erneut erstellen" mit demselben Input arbeitet wie der Nachtlauf.
    let volltext =
      (await fetchSidecar(sidecarMarkupUrl(rec, doc), request)) ||
      (await fetchSidecar(sidecarTextUrl(rec, doc), request));
    if (!volltext.trim()) {
      // Deckblatt-Rückfall wie build_summaries._anlagen_text: nur mit
      // OCR-Beleg („blank“), sonst wartet ein Scan auf seine OCR.
      volltext = await anlagenText(rec, request);
    }
    if (!volltext.trim()) {
      // Der Fehlschlag, der sich durch sofortiges Nachklicken nicht bessert:
      // es liegt kein Text-Sidecar vor. Häufigste Ursache ist ein Bild-Scan,
      // den die OCR-Bremse (OCR_MAX_ALTER_TAGE) nie durch die Texterkennung
      // geschickt hat — aber die Meldung BEHAUPTET das nicht, denn es kann
      // auch eine frische Vorlage sein, deren Sidecar der laufende Pass erst
      // noch schreibt, oder ein Scan, dessen OCR noch aussteht. Der `code`
      // sagt der Oberfläche nur, dass sie den Knopf wegnehmen soll, statt
      // weiter Rate-Limit-Slots zu verbrauchen; ein Neuladen bringt ihn
      // zurück. Echte Störungen (403/429/5xx) meldet `fetchSidecar` selbst,
      // dieser Zweig macht sie also nicht stumm.
      return NextResponse.json(
        {
          error:
            "Für diese Vorlage liegt derzeit kein maschinenlesbarer Text vor. Eine Kurzzusammenfassung ist daraus im Moment nicht möglich.",
          code: FEHLER_KEIN_VOLLTEXT,
        },
        { status: 404 },
      );
    }

    const input = buildSummaryInput({
      prompt,
      volltext,
      inputPrefix: artifact.inputPrefix,
      inputSuffix: artifact.inputSuffix,
      // Nur mitgeben, wenn auch der passende Prompt gefunden wurde: der
      // Vorlagen-Prompt kennt die Fallunterscheidung A-F nicht.
      kontext: hatProtokollPrompt ? stand?.kontext : undefined,
      // Kommune und Datum aus dem Index, wie im stuendlichen Lauf
      // (summary_prompt.kopf_fuer): sonst raet das Modell die Verwaltung.
      kopf: vorlagenKopf(rec, artifact.kommunenAmtlich),
      oldSummary,
      feedback,
    });
    let newSummary: string;
    try {
      newSummary = await generateSummary(input, {
        model: artifact.model,
        maxCompletionTokens: artifact.maxCompletionTokens,
        reasoningEffort: artifact.reasoningEffort,
      });
    } catch (err) {
      if (err instanceof OpenAIError) {
        return apiServerError(err, request, {
          route: "regenerate-summary",
          user_message: "KI-Aufruf fehlgeschlagen — bitte erneut versuchen.",
          custom_context: { step: "openai", vorlageId, anlass },
        });
      }
      throw err;
    }
    // Der Input trägt seit dem Markup-Sidecar [fett]/[gestrichen]; ein Modell
    // echot solche Marken gern zurück. Zwilling: pdfmarkup.strip_markup.
    newSummary = stripMarkupTags(newSummary);

    const receivedAt = new Date().toISOString();
    await saveSummary(vorlageId, {
      text: newSummary,
      model: artifact.model,
      generated_at: nowIso(),
      prompt_version: artifact.promptVersion,
      // Den Beratungsstand unverändert durchschreiben — ohne ihn hielte der
      // nächste Pipeline-Lauf diese Regenerierung für veraltet und ersetzte
      // sie samt dem Feedback, das der Nutzer hineingesteckt hat.
      ...(stand && hatProtokollPrompt
        ? { stand: { stufe: stand.stufe, fingerprint: stand.fingerprint } }
        : {}),
    });
    bustSummariesCache();
    // Alle Ansichten, die diese Zusammenfassung rendern — die Liste steht in
    // lib/summaries-invalidierung, damit sie beim nächsten Ausgabeweg auffällt.
    // Vorher stand hier nur "/explorer"; der Archiv-Endpunkt fehlte, also genau
    // der Weg, über den die on demand erzeugten Archiv-Zusammenfassungen laufen.
    for (const pfad of zuInvalidierendePfade(vorlageId)) revalidatePath(pfad);

    // Protokoll im privaten Bucket (sichtbar in /feedback, KEINE Mail). Ein
    // Fehler hier darf das bereits gespeicherte Ergebnis nicht kippen ->
    // melden, aber trotzdem 200.
    try {
      await saveFeedback(
        {
          ...summaryProtokoll({
            vorlageId,
            betreff: rec.betreff,
            oldSummary,
            newSummary,
            feedback,
          }),
          vorlageId,
          name: session.name,
          email: session.email,
          url: request.url,
          timestamp: receivedAt,
          environment: process.env.VERCEL_ENV || process.env.NODE_ENV,
        },
        null,
        { id: newFeedbackId(Date.now(), randomUUID().slice(0, 8)), receivedAt },
      );
    } catch (err) {
      await reportServerError(err, {
        source: "server-manual",
        url: request.url,
        custom_context: { route: "regenerate-summary", step: "protokoll", vorlageId, anlass },
      });
    }

    // Den neuen Text serverseitig annotieren (Mandatstraeger-Namen verlinkt +
    // Fraktions-Zusatz), damit der Client die Segmente direkt rendern kann. Die
    // Annotation darf einen bereits erfolgreichen Regenerate NICHT scheitern
    // lassen: bei Fehler melden, Segmente weglassen (Client faellt auf parseBold).
    let segments: SummarySegment[] | undefined;
    try {
      const lookup = buildPersonLookup(await getPersonIndex());
      const annotated = annotateSummary(newSummary, rec.stadt ?? "", lookup);
      // Nur mitschicken, wenn wirklich verlinkt wurde — sonst rendert der
      // parseBold-Fallback des Clients identisch (gleiche Regel wie
      // buildSummarySegmentsMap).
      if (annotated.some((s) => s.personId)) segments = annotated;
    } catch (err) {
      await reportServerError(err, {
        source: "server-manual",
        url: request.url,
        custom_context: { route: "regenerate-summary", step: "annotate", vorlageId, anlass },
      });
    }

    // `anlass` geht mit, damit der Client das TATSAECHLICHE Ereignis meldet und
    // nicht das vermutete (s. meldeZusammenfassungErzeugt).
    return NextResponse.json({
      summary: newSummary,
      anlass,
      ...(segments ? { segments } : {}),
    });
  } catch (err) {
    return apiServerError(err, request, { route: "regenerate-summary" });
  }
}
