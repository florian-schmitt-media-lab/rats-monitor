// Liest das von build_sitzungs_summaries.py publizierte Prompt-/Modell-Artefakt
// (data/sitzungs-prompt.json) aus dem öffentlichen Bucket. Damit erzeugt das
// "Neu erstellen" der Sitzungsvorschau mit EXAKT dem Prompt, Modell und
// Input-Rahmen des stündlichen Passes — kein TS-Port des Prompt-Texts, keine
// Drift; eine Prompt-Änderung braucht keinen Frontend-Deploy.
//
// Muster 1:1 von summary-prompt-data.ts; der reine Parser liegt getestet in
// lib/sitzungs-prompt-artifact.ts.

import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { PUBLIC_BASE, REVALIDATE } from "@/lib/explorer-data";
import {
  parseSitzungsPromptArtifact,
  type SitzungsPromptArtifact,
} from "@/lib/sitzungs-prompt-artifact";

const ARTIFACT_URL = `${PUBLIC_BASE}/data/sitzungs-prompt.json`;

async function fetchArtifact(): Promise<SitzungsPromptArtifact | null> {
  try {
    const res = await fetch(ARTIFACT_URL, { cache: "no-store" });
    if (!res.ok) return null;
    return parseSitzungsPromptArtifact(await res.json());
  } catch (err) {
    // Fehlt/fällt die Datei aus, liefert die Route einen sauberen Fehler an den
    // Nutzer — aber nie still (frontend/CLAUDE.md).
    await reportServerError(err, {
      source: "server-manual",
      url: ARTIFACT_URL,
      custom_context: {
        loader: "sitzungs-prompt-data",
        file: "data/sitzungs-prompt.json",
      },
    });
    return null;
  }
}

// Modul-lokaler TTL-Cache mit In-Flight-Dedup; `null` wird bewusst NICHT
// gecacht, damit ein frisch publiziertes Artefakt sofort greift.
type CacheState = { data: SitzungsPromptArtifact; expires: number };
let cache: CacheState | null = null;
let inflight: Promise<SitzungsPromptArtifact | null> | null = null;

export async function getSitzungsPromptArtifact(): Promise<SitzungsPromptArtifact | null> {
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
