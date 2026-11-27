// Liest das von build_summaries.py publizierte Prompt-/Modell-Artefakt
// (data/summary-prompt.json) aus dem öffentlichen Bucket. Damit generiert die
// Regenerierung ("Erneut erstellen") mit EXAKT dem Prompt + Modell der
// Pipeline — kein TS-Port des Prompt-Texts, keine Drift; eine Prompt-Änderung
// braucht keinen Frontend-Deploy (nur den nächsten Pipeline-Lauf bzw.
// build_summaries.py --publish-prompt). Fetch + Modul-TTL-Cache wie
// summaries-data.ts; der reine Parser liegt getestet in
// lib/summary-prompt-artifact.ts.

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { PUBLIC_BASE, REVALIDATE } from "@/lib/explorer-data";
import {
  parseSummaryPromptArtifact,
  type SummaryPromptArtifact,
} from "@/lib/summary-prompt-artifact";

const ARTIFACT_URL = `${PUBLIC_BASE}/data/summary-prompt.json`;

async function fetchArtifact(): Promise<SummaryPromptArtifact | null> {
  try {
    const res = await fetch(ARTIFACT_URL, { cache: "no-store" });
    if (!res.ok) return null;
    return parseSummaryPromptArtifact(await res.json());
  } catch (err) {
    // Fehlt/fällt die Datei aus, liefert die Regenerierungs-Route einen
    // sauberen Fehler an den Nutzer — aber nie still (frontend/CLAUDE.md).
    await reportServerError(err, {
      source: "server-manual",
      url: ARTIFACT_URL,
      custom_context: { loader: "summary-prompt-data", file: "data/summary-prompt.json" },
    });
    return null;
  }
}

// Modul-lokaler In-Memory-Cache mit TTL + In-Flight-Dedup (Muster
// summaries-data.ts). fetchArtifact wirft nie (fällt auf null); null wird
// bewusst NICHT gecacht, damit ein frisch publiziertes Artefakt sofort greift.
type CacheState = { data: SummaryPromptArtifact; expires: number };
let cache: CacheState | null = null;
let inflight: Promise<SummaryPromptArtifact | null> | null = null;

export async function getSummaryPromptArtifact(): Promise<SummaryPromptArtifact | null> {
  const now = Date.now();
  if (cache && now < cache.expires) return cache.data;
  if (!inflight) {
    inflight = fetchArtifact()
      .then((data) => {
        if (data) cache = { data, expires: Date.now() + REVALIDATE * 1000 };
        return data;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}
