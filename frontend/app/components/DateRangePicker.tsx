"use client";
// analytics: reine Datumswahl, der Aufrufer meldet den Filter (explorer-client, filter_used zeitraum)

// Tagesgenauer Von/Bis-Kalender als zusaetzliche Zeitraum-Option neben den
// Preset-Pillen und den Monats-Dropdowns. Ein Trigger-Button oeffnet ein
// Popover mit einem Monatsraster; Doppelpfeile springen ein ganzes Jahr, einfache
// Pfeile einen Monat (schnelles Zurueckspringen ins Archiv). Die Auswahl schreibt tagesgenaue
// "YYYY-MM-DD"-Werte in denselben mfrom/mto-State wie die Dropdowns/Pillen.
//
// Das Overlay kommt aus dem geteilten <Popover> (Backdrop, Scroll-Lock, Escape,
// Portal an <body>) — Variante `popover-cal`. Reine Kalender-Logik liegt in
// lib/calendar.ts.

import { useState } from "react";
import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
} from "lucide-react";
import Popover from "@/app/components/Popover";
import {
  type CalendarView,
  shiftMonth,
  monthMatrix,
  applyRangeClick,
  rangeMark,
  monthTitle,
  formatRangeLabel,
  initialView,
} from "@/lib/calendar";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

const WEEKDAYS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

export default function DateRangePicker({
  mfrom,
  mto,
  onChange,
}: {
  mfrom: string;
  mto: string;
  // Setzt beide Grenzen zugleich (tagesgenau bzw. leer).
  onChange: (mfrom: string, mto: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<CalendarView>(() =>
    initialView(mfrom, mto, new Date())
  );

  // Beim Oeffnen auf den aktuell gewaehlten Zeitraum (bzw. heute) springen.
  function openPicker() {
    setView(initialView(mfrom, mto, new Date()));
    setOpen(true);
  }

  function pick(iso: string) {
    const next = applyRangeClick(iso, mfrom, mto);
    addBreadcrumb("action", "datepicker", { von: next.mfrom, bis: next.mto });
    onChange(next.mfrom, next.mto);
  }

  const weeks = monthMatrix(view.year, view.month);
  const hasRange = Boolean(mfrom || mto);

  return (
    <>
      <button
        type="button"
        className={`date-trigger${hasRange ? " is-active" : ""}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={openPicker}
      >
        <Calendar className="ic date-trigger-ic" aria-hidden="true" />
        <span className="date-trigger-lbl">{formatRangeLabel(mfrom, mto)}</span>
      </button>

      {open && (
        <Popover
          onClose={() => setOpen(false)}
          className="popover-cal"
          ariaLabel="Zeitraum wählen"
        >
          <div className="popover-body">
          <div className="cal">
            <div className="cal-head">
              <div className="cal-nav">
                <button
                  type="button"
                  className="cal-arrow"
                  aria-label="Ein Jahr zurück"
                  title="Ein Jahr zurück"
                  onClick={() => setView((v) => shiftMonth(v, -12))}
                >
                  <ChevronsLeft className="ic" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="cal-arrow"
                  aria-label="Einen Monat zurück"
                  title="Einen Monat zurück"
                  onClick={() => setView((v) => shiftMonth(v, -1))}
                >
                  <ChevronLeft className="ic" aria-hidden="true" />
                </button>
              </div>
              <div className="cal-title" aria-live="polite">
                {monthTitle(view)}
              </div>
              <div className="cal-nav">
                <button
                  type="button"
                  className="cal-arrow"
                  aria-label="Einen Monat vor"
                  title="Einen Monat vor"
                  onClick={() => setView((v) => shiftMonth(v, 1))}
                >
                  <ChevronRight className="ic" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="cal-arrow"
                  aria-label="Ein Jahr vor"
                  title="Ein Jahr vor"
                  onClick={() => setView((v) => shiftMonth(v, 12))}
                >
                  <ChevronsRight className="ic" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="cal-grid cal-weekdays" aria-hidden="true">
              {WEEKDAYS_DE.map((d) => (
                <div key={d} className="cal-wd">
                  {d}
                </div>
              ))}
            </div>

            <div className="cal-grid">
              {weeks.flat().map((cell) => {
                const mark = rangeMark(cell.iso, mfrom, mto);
                const cls = [
                  "cal-day",
                  cell.inMonth ? "" : "is-out",
                  mark ? `is-${mark}` : "",
                ]
                  .filter(Boolean)
                  .join(" ");
                return (
                  <button
                    key={cell.iso}
                    type="button"
                    className={cls}
                    aria-pressed={mark === "start" || mark === "end"}
                    onClick={() => pick(cell.iso)}
                  >
                    {cell.day}
                  </button>
                );
              })}
            </div>

            <div className="cal-foot">
              <span className="cal-hint">{formatRangeLabel(mfrom, mto)}</span>
              <span className="cal-foot-actions">
                <button
                  type="button"
                  className="cal-clear"
                  disabled={!hasRange}
                  onClick={() => {
                    addBreadcrumb("action", "datepicker", { von: "", bis: "" });
                    onChange("", "");
                  }}
                >
                  Zurücksetzen
                </button>
                <button
                  type="button"
                  className="cal-done"
                  onClick={() => setOpen(false)}
                >
                  Fertig
                </button>
              </span>
            </div>
          </div>
          </div>
        </Popover>
      )}
    </>
  );
}
