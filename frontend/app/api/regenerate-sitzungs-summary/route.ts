// POST /api/regenerate-sitzungs-summary — die Sitzungsvorschau neu erzeugen.
//
// Das Gegenstück zu /api/regenerate-summary, aber für SITZUNGEN. Eine eigene
// Route und kein Zweig dort, weil sich fast nichts überlappt: andere Id
// (Sitzung statt Vorlage), anderer Index (sitzungen.json statt explorer.json),
// anderes Artefakt (sitzungs-prompt.json), anderer Prompt, anderer Speicherort
// und ein anderer Modell-Input (bis zu drei Einladungen statt eines Volltexts).
//
// EIN Anlass, nicht zwei: es gibt hier nur „neu erstellen". Anders als bei
// einer Archiv-Vorlage lässt sich eine FEHLENDE Vorschau nicht auf Zuruf
// nachholen — der stündliche Pass deckt das Sitzungsfenster ab, und ohne
// bestehenden Eintrag kennt diese Route den `fingerprint` nicht, den der
// nächste Lauf gegenprüft. Sie würde ihn sonst neu ableiten müssen, und eine
// zweite Ableitung derselben Größe läuft still auseinander.
//
// Nur für eingeloggte Google-Nutzer (rm_user-Session; die Allowlist wurde
// bereits beim Login geprüft). Der Client schickt NUR { sitzungId, feedback? };
// Gremium, Termin und die Einladungs-PDFs leitet der Server aus dem
// vertrauenswürdigen Index ab (keine client-kontrollierten URLs, kein SSRF).

import { randomUUID } from "crypto";
import { revalidatePath } from "next/cache";
import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { newFeedbackId, summaryProtokoll } from "@/lib/feedback-record";
import { saveFeedback } from "@/lib/feedback-store";
import { OpenAIError, generateSummary } from "@/lib/openai-summary";
import { consumeRegenerateLimit } from "@/lib/regenerate-rate-limit";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { dokumentName, einladungsDokumente, sitzungPfad } from "@/lib/sitzung-detail";
import { getSitzungsPromptArtifact } from "@/lib/sitzungs-prompt-data";
import { promptFuerSitzung } from "@/lib/sitzungs-prompt-artifact";
import { buildEinladungInput } from "@/lib/sitzungs-summary-input";
import {
  bustSitzungsVorschauenCache,
  getSitzungsVorschauEintraege,
} from "@/lib/sitzungs-summaries-data";
import { saveSitzungsVorschau } from "@/lib/sitzungs-summaries-store";
import { stripMarkupTags } from "@/lib/summary-markup";
import { FEHLER_KEIN_VOLLTEXT } from "@/lib/summary-ui";
import { sitzungsSidecarTextUrl } from "@/lib/text-sidecar";
import { getUserSession } from "@/lib/user-session";

export const dynamic = "force-dynamic";

const MAX_FEEDBACK_LEN = 2000;

/** generated_at im Format der Pipeline (_now_iso: Sekunden, +00:00). */
function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
}

/**
 * Sidecar-Text oder "". Ein 404 ist der Normalfall (Bild-Scan, dessen OCR noch
 * aussteht); alles andere ist eine echte Störung und wird gemeldet, aber nicht
 * geworfen — der Aufrufer fällt auf das nächste Dokument zurück (Regel aus
 * frontend/CLAUDE.md: silent fallback heißt reporten, nicht schlucken).
 */
async function fetchSidecar(url: string, request: NextRequest): Promise<string> {
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) {
      if (res.status !== 404) {
        void reportServerError(new Error(`Sidecar ${res.status}: ${url}`), {
          source: "server-api",
          url: request.url,
          custom_context: {
            route: "regenerate-sitzungs-summary",
            step: "sidecar-fetch",
            sidecar: url,
            status: res.status,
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
      custom_context: {
        route: "regenerate-sitzungs-summary",
        step: "sidecar-fetch",
        sidecar: url,
      },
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
    const { sitzungId: rawId, feedback: rawFeedback } = (body ?? {}) as {
      sitzungId?: unknown;
      feedback?: unknown;
    };
    const sitzungId = typeof rawId === "string" ? rawId.trim() : "";
    if (!sitzungId) {
      return NextResponse.json({ error: "sitzungId fehlt" }, { status: 400 });
    }
    const feedback =
      typeof rawFeedback === "string"
        ? rawFeedback
            // Steuerzeichen raus, Newline und Tab bleiben (Textarea-Eingabe).
            .replace(/[^\P{Cc}\n\t]/gu, "")
            .trim()
            .slice(0, MAX_FEEDBACK_LEN)
        : "";

    // Dasselbe Kontingent wie die Vorlagen-Route: beide rufen dasselbe Modell
    // auf Kosten desselben Schlüssels, ein zweiter Topf verdoppelte die Grenze
    // still.
    const limit = consumeRegenerateLimit(session.email);
    if (!limit.allowed) {
      return NextResponse.json(
        {
          error: `Limit erreicht — bitte in ${Math.ceil(limit.retryAfterSec / 60)} Min. erneut versuchen.`,
        },
        { status: 429, headers: { "Retry-After": String(limit.retryAfterSec) } },
      );
    }

    const [sitzungen, artifact, eintraege] = await Promise.all([
      getSitzungenData(),
      getSitzungsPromptArtifact(),
      getSitzungsVorschauEintraege(),
    ]);
    const sitzung = sitzungen.find((s) => s.id === sitzungId);
    if (!sitzung) {
      return NextResponse.json({ error: "Sitzung nicht gefunden" }, { status: 404 });
    }
    if (!artifact) {
      return apiServerError(new Error("sitzungs-prompt.json fehlt/unlesbar"), request, {
        route: "regenerate-sitzungs-summary",
        user_message: "Prompt-Konfiguration nicht verfügbar",
        custom_context: { step: "prompt-artifact", sitzungId },
      });
    }

    const einladungen = einladungsDokumente(sitzung.dokumente);
    if (einladungen.length === 0) {
      return NextResponse.json(
        {
          error:
            "Zu dieser Sitzung liegt keine Einladung vor. Die Vorschau entsteht aus der Einladung.",
          code: FEHLER_KEIN_VOLLTEXT,
        },
        { status: 404 },
      );
    }

    // Die Texte in Quell-Reihenfolge, gedeckelt wie in der Pipeline. Ein
    // Dokument ohne Sidecar (Scan ohne OCR) fällt still weg — die übrigen
    // reichen; erst wenn KEINES Text trägt, ist es ein Fall für den Nutzer.
    const texte: { label: string | null; text: string }[] = [];
    for (const d of einladungen.slice(0, artifact.maxEinladungen)) {
      const url = sitzungsSidecarTextUrl(sitzung.slug ?? "", d.url ?? "");
      if (!url) continue;
      const text = await fetchSidecar(url, request);
      if (text.trim()) texte.push({ label: dokumentName(d), text });
    }
    if (texte.length === 0) {
      return NextResponse.json(
        {
          error:
            "Für die Einladung dieser Sitzung liegt derzeit kein maschinenlesbarer Text vor. Eine Vorschau ist daraus im Moment nicht möglich.",
          code: FEHLER_KEIN_VOLLTEXT,
        },
        { status: 404 },
      );
    }

    const bestand = eintraege[sitzungId];
    const alt = (bestand?.text ?? "").trim();
    // Der EINE Anlass, hier auch erzwungen und nicht nur zugesagt: ohne
    // bestehende Vorschau gibt es nichts neu zu erstellen. Die Oberflaeche
    // bietet den Knopf dann gar nicht erst an (summaryAnsicht -> "nichts");
    // ein direkter POST kaeme sonst durch, kostete einen Modellaufruf aus dem
    // gemeinsamen Kontingent und legte einen Eintrag OHNE `fingerprint` an,
    // den der naechste Pipeline-Lauf ohnehin wieder erzeugt.
    if (!alt) {
      return NextResponse.json(
        {
          error:
            "Für diese Sitzung gibt es noch keine Vorschau. Sie entsteht im stündlichen Lauf, sobald die Einladung erfasst ist.",
        },
        { status: 409 },
      );
    }
    const input = buildEinladungInput({
      prompt: promptFuerSitzung(artifact, sitzung.slug ?? null),
      inputPrefix: artifact.inputPrefix,
      inputSuffix: artifact.inputSuffix,
      maxEinladungen: artifact.maxEinladungen,
      texte,
      kommune: sitzung.kommune ?? sitzung.stadt ?? null,
      gremium: sitzung.gremium ?? null,
      sitzungsdatum: (sitzung.sitzungsdatum ?? "").slice(0, 10) || null,
      // Vorgängerfassung und Nutzer-Wunsch hängen hinten an, damit das Modell
      // weiß, was es anders machen soll. Die Pipeline kennt beides nicht (sie
      // erzeugt erstmals), deshalb steht der Zusatz hier und nicht im Artefakt.
    });
    const mitFeedback =
      alt || feedback
        ? input +
          (alt ? `\n\n--- BISHERIGE VORSCHAU ---\n${alt}` : "") +
          (feedback ? `\n\n--- RÜCKMELDUNG DER REDAKTION ---\n${feedback}` : "") +
          "\n\nErzeuge die Vorschau neu. Gib ausschliesslich den neuen Text aus."
        : input;

    let neu: string;
    try {
      neu = await generateSummary(mitFeedback, {
        model: artifact.model,
        maxCompletionTokens: artifact.maxCompletionTokens,
        reasoningEffort: artifact.reasoningEffort,
      });
    } catch (err) {
      if (err instanceof OpenAIError) {
        return apiServerError(err, request, {
          route: "regenerate-sitzungs-summary",
          user_message: "KI-Aufruf fehlgeschlagen — bitte erneut versuchen.",
          custom_context: { step: "openai", sitzungId },
        });
      }
      throw err;
    }
    neu = stripMarkupTags(neu);

    const receivedAt = new Date().toISOString();
    await saveSitzungsVorschau(sitzungId, {
      text: neu,
      model: artifact.model,
      generated_at: nowIso(),
      prompt_version: artifact.promptVersion,
      // Den `fingerprint` des letzten PIPELINE-Laufs unverändert
      // durchschreiben. Er wird ausdrücklich NICHT neu berechnet: seine Regel
      // (Termin + Menge der Einladungen) steht in
      // `build_sitzungs_summaries.fingerprint`, und eine zweite Ableitung
      // derselben Größe im Frontend liefe still auseinander — mit der Folge,
      // dass der nächste Lauf diese Fassung für veraltet hielte und samt der
      // Rückmeldung überschriebe. Fehlt er im Bestand, bleibt das Feld weg:
      // ein leerer Fingerprint behauptete einen Stand, den es nicht gibt.
      ...(bestand?.fingerprint ? { fingerprint: bestand.fingerprint } : {}),
      sitzungsdatum: (sitzung.sitzungsdatum ?? "").slice(0, 10) || null,
      quellen: einladungen.map((d) => ({ url: d.url ?? "", label: dokumentName(d) })),
    });
    bustSitzungsVorschauenCache();
    // Beide Ausgabewege der Vorschau: Sitzungsseite und Heute-Feed.
    const pfad = sitzungPfad(sitzungId);
    if (pfad) revalidatePath(pfad);
    revalidatePath("/");

    // Protokoll im privaten Bucket (sichtbar in /feedback, KEINE Mail). Ein
    // Fehler hier darf das bereits gespeicherte Ergebnis nicht kippen.
    try {
      await saveFeedback(
        {
          ...summaryProtokoll({
            vorlageId: sitzungId,
            betreff: sitzung.gremium ?? null,
            oldSummary: alt,
            newSummary: neu,
            feedback,
          }),
          vorlageId: sitzungId,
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
        custom_context: { route: "regenerate-sitzungs-summary", step: "protokoll", sitzungId },
      });
    }

    return NextResponse.json({ summary: neu, anlass: "neuerstellung" });
  } catch (err) {
    return apiServerError(err, request, { route: "regenerate-sitzungs-summary" });
  }
}
