// Voreingestellte Zeitraum-"Pillen" fuer den Explorer-Filter ("letzte 30 Tage"
// usw.). Rein & DOM-frei, damit die Datumsrechnung isoliert mit Vitest testbar
// ist (Schwester-Modul zu url-state.ts / filter-sort.ts). Der Client verdrahtet
// die Presets in app/explorer-client.tsx an die Zeitraum-Sektion.

// Ein Preset ist ein relativer Offset ab "heute". Genau eines von days/months/
// years ist gesetzt.
export type RangePreset = {
  key: string;
  label: string;
  days?: number;
  months?: number;
  years?: number;
};

// Die im UI gezeigten Pillen (Reihenfolge = Anzeigereihenfolge). „letzte“ steht
// im Namen, weil „3 Jahre“ allein nicht sagt, dass es bis heute reicht — der
// Name erscheint auch als Wert auf dem Zeitraum-Knopf.
export const RANGE_PRESETS: readonly RangePreset[] = [
  { key: "30d", label: "letzte 30 Tage", days: 30 },
  { key: "3m", label: "letzte 3 Monate", months: 3 },
  { key: "12m", label: "letzte 12 Monate", months: 12 },
  { key: "3y", label: "letzte 3 Jahre", years: 3 },
];

function iso(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const da = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${da}`;
}

// Untere Zeitraum-Grenze eines Presets als "YYYY-MM-DD" (tagesgenau): heute
// minus dem Offset des Presets. `today` wird injiziert, damit die Rechnung
// deterministisch testbar ist (Aufrufer reicht `new Date()` durch).
export function presetFrom(preset: RangePreset, today: Date): string {
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  if (preset.days) d.setDate(d.getDate() - preset.days);
  if (preset.months) d.setMonth(d.getMonth() - preset.months);
  if (preset.years) d.setFullYear(d.getFullYear() - preset.years);
  return iso(d);
}

// Liegt ein Freigabedatum im gewaehlten Zeitraum? Untere Grenze `mfrom` ist
// tagesgenau ("YYYY-MM-DD" aus einer Pille) ODER monatsweise ("YYYY-MM" aus dem
// Dropdown) — ein reiner Monat sortiert per String-Vergleich exakt auf seinen
// Monatsanfang, daher deckt derselbe `<`-Vergleich beide Faelle ab. Die obere
// Grenze `mto` vergleicht granularitaetsgerecht: bei einer Monatsgrenze gegen
// den Monatsteil (schliesst den ganzen Monat ein, altes Dropdown-Verhalten), bei
// einer Tagesgrenze gegen das volle Datum (tagesgenaues Bis aus dem Kalender-
// Datepicker). Leere Grenzen = offen; ein fehlendes Freigabedatum faellt bei
// gesetzter Untergrenze raus (wie bisher).
export function inDateRange(
  freigabedatum: string | null,
  mfrom: string,
  mto: string
): boolean {
  const full = freigabedatum || "";
  const month = full.slice(0, 7);
  if (mfrom && full < mfrom) return false;
  if (mto) {
    const boundary = mto.length > 7 ? full : month;
    if (boundary > mto) return false;
  }
  return true;
}

// Welche Zeitraum-Pille spiegelt den aktuellen Filter? "all" bei offenem
// Zeitraum (kein von/bis), sonst der `key` des passenden Presets, sonst `null`
// (manuell im Dropdown gewaehlter Monat). Alle Presets lassen die Obergrenze
// offen, daher deaktiviert ein gesetztes `mto` jede Pille. Zentralisiert die
// aria-pressed-Logik der Pillen (rein testbar statt inline im Client).
export function activePreset(
  mfrom: string,
  mto: string,
  today: Date
): string | null {
  if (mto) return null;
  if (!mfrom) return "all";
  for (const p of RANGE_PRESETS) {
    if (presetFrom(p, today) === mfrom) return p.key;
  }
  return null;
}

// Ist ein Monat ("YYYY-MM") im Von- bzw. Bis-Dropdown zu sperren, weil er den
// Zeitraum umdrehen würde (Beginn nach Ende)? Verglichen wird auf Monatsebene,
// auch wenn die Gegengrenze tagesgenau aus Pille oder Kalender stammt: Ein Bis-
// Monat schließt den ganzen Monat ein, ein Von-Monat beginnt am Monatsersten,
// derselbe Monat auf beiden Seiten bleibt also immer ein gültiger Zeitraum.
export function monatGesperrt(
  monat: string,
  seite: "von" | "bis",
  mfrom: string,
  mto: string
): boolean {
  if (seite === "von") return Boolean(mto) && monat > mto.slice(0, 7);
  return Boolean(mfrom) && monat < mfrom.slice(0, 7);
}

// Monate ("YYYY-MM") für die Von/Bis-Felder: die mit Vorlagen, dazu der Monat
// jeder gesetzten Grenze. Eine Pille wie „letzte 3 Jahre“ reicht oft weiter
// zurück als der geladene Bestand; fehlte ihr Monat, zeigte das Von-Feld
// „ab Beginn“, obwohl eine Grenze gilt.
export function monateZurAuswahl(
  monate: readonly string[],
  mfrom: string,
  mto: string
): string[] {
  const grenzen = [mfrom, mto].filter(Boolean).map((g) => g.slice(0, 7));
  return [...new Set([...monate, ...grenzen])].sort();
}
