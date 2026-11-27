// Übersetzt den (teilbaren) Filterzustand des Explorers in kurze, menschen-
// lesbare Zeilen für die Feedback-Debug-Mail ("Stadt: Melle, Bramsche",
// "Zeitraum: ab Jan 2025"). Bewusst OHNE React/DOM-Bezug, damit die Logik
// isoliert mit Vitest testbar ist — Schwester-Modul zu url-state.ts (das
// denselben Zustand in die URL serialisiert).

import { type FilterState } from "./url-state";
import { SORT_DEFAULT, sortLabel } from "./sortierung";
import { DOKTYP_LABEL } from "./sitzungen";
import { ERGEBNIS_LABEL, MEHRHEIT_LABEL, type ErgebnisFacette } from "./beschluss-status";

const MONTHS_DE = [
  "Jan", "Feb", "Mär", "Apr", "Mai", "Jun",
  "Jul", "Aug", "Sep", "Okt", "Nov", "Dez",
];

// Eine Zeitraum-Grenze lesbar: monatsgenau "YYYY-MM" → "Mär 2025" (aus den
// Dropdowns), tagesgenau "YYYY-MM-DD" → "20.03.2025" (aus dem Kalender-
// Datepicker) — beide Granularitäten landen im selben mfrom/mto-State.
// Unbekanntes Format wird unverändert durchgereicht, statt zu werfen.
function fmtBoundary(v: string): string {
  const [y, mo, d] = v.split("-");
  const idx = Number(mo) - 1;
  if (!y || idx < 0 || idx > 11) return v;
  if (d) return `${d}.${mo}.${y}`;
  return `${MONTHS_DE[idx]} ${y}`;
}

// Nur non-Default-Filter erzeugen eine Zeile → leere Liste heißt "keine Filter".
export function describeFilters(
  state: FilterState,
  opts: { gremiumLabel?: string } = {}
): string[] {
  const lines: string[] = [];

  // Vereinheitlichte Suche (Titel/Nummer/Stadt + PDF-Volltext) — eine Zeile.
  const q = state.q.trim();
  if (q) lines.push(`Suche: „${q}“`);

  if (state.staedte.length) lines.push(`Städte: ${state.staedte.join(", ")}`);
  if (state.gemeinden.length) lines.push(`Gemeinden: ${state.gemeinden.join(", ")}`);
  if (state.arten.length) lines.push(`Vorlagenarten: ${state.arten.join(", ")}`);
  // Doktyp-Buckets lesbar labeln (protokoll -> Protokoll); unbekannte Werte
  // unverändert durchreichen, statt zu werfen.
  if (state.sdok.length) {
    lines.push(
      `Sitzungsdokumente: ${state.sdok.map((b) => DOKTYP_LABEL[b] ?? b).join(", ")}`
    );
  }
  // Enum-Werte lesbar labeln (geplant -> "noch nicht beraten"); unbekannte
  // Werte unverändert durchreichen, statt zu werfen.
  if (state.status.length) {
    lines.push(
      `Beschluss-Status: ${state.status
        .map((v) => ERGEBNIS_LABEL[v as ErgebnisFacette] ?? v)
        .join(", ")}`
    );
  }
  if (state.mehrheit.length) {
    lines.push(
      `Abstimmung: ${state.mehrheit.map((v) => MEHRHEIT_LABEL[v] ?? v).join(", ")}`
    );
  }
  if (state.dst) lines.push(`Dienststelle: ${state.dst}`);
  if (state.gremiumId) {
    lines.push(`Gremium: ${opts.gremiumLabel || state.gremiumId}`);
  }

  if (state.mfrom && state.mto) {
    lines.push(`Zeitraum: ${fmtBoundary(state.mfrom)} – ${fmtBoundary(state.mto)}`);
  } else if (state.mfrom) {
    lines.push(`Zeitraum: ab ${fmtBoundary(state.mfrom)}`);
  } else if (state.mto) {
    lines.push(`Zeitraum: bis ${fmtBoundary(state.mto)}`);
  }

  if (state.sort !== SORT_DEFAULT) lines.push(`Sortierung: ${sortLabel(state.sort)}`);
  if (state.ocr) lines.push("Nur per OCR durchsuchbare Dokumente");

  return lines;
}
