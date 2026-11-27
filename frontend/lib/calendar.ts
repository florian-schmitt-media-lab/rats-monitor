// Reine, DOM-freie Kalender-Logik fuer den Zeitraum-Datepicker im Explorer
// (Monatsraster, Navigation, Range-Auswahl, Formatierung). Schwester-Modul zu
// date-presets.ts / url-state.ts — isoliert mit Vitest testbar, damit die
// React-Komponente (app/components/DateRangePicker.tsx) "dumm" bleibt.
//
// Konvention: `month` ist ueberall 0-basiert (0 = Januar), wie JS Date und
// date-presets.ts. Datums-Grenzen sind "YYYY-MM-DD"-Strings (tagesgenau, vom
// Kalender) oder "YYYY-MM" (monatsgenau, aus den Dropdowns) — dieselbe
// Doppel-Semantik wie mfrom/mto im Client.

export type CalendarView = { year: number; month: number };

// Eine Zelle im Monatsraster. `inMonth=false` sind die aus- bzw. einlaufenden
// Tage der Nachbarmonate, die die Wochen auf 7 auffuellen.
export type Cell = { iso: string; day: number; inMonth: boolean };

// "YYYY-MM-DD" aus 0-basiertem Monat, mit fuehrenden Nullen (wie iso() in
// date-presets.ts).
function isoOf(year: number, month: number, day: number): string {
  const m = String(month + 1).padStart(2, "0");
  const d = String(day).padStart(2, "0");
  return `${year}-${m}-${d}`;
}

// Ein Monat verschoben um `deltaMonths` (kann Jahres-/Mehrjahresspruenge sein:
// ‹ › = ±1 Monat, « » = ±12 Monate). Normalisiert Monatsueberlaeufe sauber ueber
// die Jahresgrenze.
export function shiftMonth(view: CalendarView, deltaMonths: number): CalendarView {
  const total = view.year * 12 + view.month + deltaMonths;
  return { year: Math.floor(total / 12), month: ((total % 12) + 12) % 12 };
}

// Monatsraster als Wochen (Montag-erst), jede Woche 7 Zellen. Die Wochen sind
// vorn/hinten mit Tagen der Nachbarmonate aufgefuellt (inMonth=false), damit das
// Gitter rechteckig ist. Nur Jahr/Monat/Tag der lokalen Date-Objekte werden
// gelesen -> kein Zeitzonen-/DST-Drift.
export function monthMatrix(year: number, month: number): Cell[][] {
  const firstDow = new Date(year, month, 1).getDay(); // 0=So..6=Sa
  const lead = (firstDow + 6) % 7; // Tage vor dem 1. bis zurueck zum Montag
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const totalCells = Math.ceil((lead + daysInMonth) / 7) * 7;

  const cells: Cell[] = [];
  for (let i = 0; i < totalCells; i++) {
    const d = new Date(year, month, 1 - lead + i);
    cells.push({
      iso: isoOf(d.getFullYear(), d.getMonth(), d.getDate()),
      day: d.getDate(),
      inMonth: d.getMonth() === month && d.getFullYear() === year,
    });
  }

  const weeks: Cell[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

// Zustandsmaschine der Range-Auswahl auf einen Tages-Klick ("YYYY-MM-DD"):
// - kein Start oder bereits vollstaendiger Bereich (Bis gesetzt) -> neuen Bereich
//   beginnen (nur Von, Bis offen).
// - Start gesetzt, Bis offen, Klick vor dem Start -> Start nach vorn ziehen.
// - Start gesetzt, Bis offen, Klick am/nach dem Start -> Bereich abschliessen.
// String-Vergleich reicht, da beide Grenzen kalenderseitig tagesgenau sind.
export function applyRangeClick(
  clicked: string,
  mfrom: string,
  mto: string
): { mfrom: string; mto: string } {
  if (!mfrom || mto) return { mfrom: clicked, mto: "" };
  if (clicked < mfrom) return { mfrom: clicked, mto: "" };
  return { mfrom, mto: clicked };
}

const MONTHS_DE_LONG = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

// Wie eine Rasterzelle (tagesgenaues `iso`) im aktuellen Bereich markiert ist,
// fuers Highlighting: "start" | "end" | "mid" | "". Bei offenem Ende nur der
// exakte Von-Tag als "start". Ist ein geschlossener Bereich gesetzt, schattiert
// der String-Vergleich (iso > mfrom && iso < mto) auch bei monatsgenauen Grenzen
// aus den Dropdowns die Innentage korrekt; eine monatsgenaue Grenze selbst wird
// dabei nicht als start/end hervorgehoben (der Kalender schreibt ohnehin
// tagesgenau, sobald man darin klickt).
export function rangeMark(
  iso: string,
  mfrom: string,
  mto: string
): "start" | "end" | "mid" | "" {
  if (mfrom && mto) {
    if (iso === mfrom) return "start";
    if (iso === mto) return "end";
    if (iso > mfrom && iso < mto) return "mid";
    return "";
  }
  if (mfrom && !mto) return iso === mfrom ? "start" : "";
  return "";
}

// Eine Grenze menschenlesbar: tagesgenau ("2021-06-20" -> "20.06.2021"),
// monatsgenau ("2014-03" -> "März 2014"), leer -> "".
export function formatBoundary(value: string): string {
  if (!value) return "";
  const [y, m, d] = value.split("-");
  if (d) return `${d}.${m}.${y}`;
  return `${MONTHS_DE_LONG[+m - 1]} ${y}`;
}

// Beschriftung des Trigger-Buttons. Bewusst kein Em-Dash (—) im Bereich; der
// typografisch korrekte Bis-Strich ist der En-Dash (–).
export function formatRangeLabel(mfrom: string, mto: string): string {
  if (!mfrom && !mto) return "Zeitraum wählen";
  if (mfrom && !mto) return `ab ${formatBoundary(mfrom)}`;
  if (!mfrom && mto) return `bis ${formatBoundary(mto)}`;
  return `${formatBoundary(mfrom)} – ${formatBoundary(mto)}`;
}

// Kopfzeile des Kalenders, z.B. "März 2014".
export function monthTitle(view: CalendarView): string {
  return `${MONTHS_DE_LONG[view.month]} ${view.year}`;
}

// Grenze ("YYYY-MM" oder "YYYY-MM-DD") in Jahr/0-basierten Monat zerlegen.
function boundaryToView(value: string): CalendarView | null {
  if (!value) return null;
  const [y, m] = value.split("-");
  return { year: +y, month: +m - 1 };
}

// Auf welchem Monat der Kalender beim Oeffnen steht: bevorzugt der Von-Monat,
// sonst der Bis-Monat, sonst der heutige Monat.
export function initialView(mfrom: string, mto: string, today: Date): CalendarView {
  return (
    boundaryToView(mfrom) ??
    boundaryToView(mto) ?? { year: today.getFullYear(), month: today.getMonth() }
  );
}
