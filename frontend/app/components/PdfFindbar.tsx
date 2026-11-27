"use client";
// analytics: reine Eingabe-Hülle, PdfViewer meldet die Suche (pdf_suche)

import { ChevronLeft, ChevronRight, RotateCcw, Search } from "lucide-react";

// Rein präsentative Findbar der /pdf-Großansicht. Hält KEINEN Zustand — der
// liegt im PdfViewer, weil dort auch der Highlight-Layer sitzt und beide
// dieselbe Trefferliste sehen müssen (sonst zeigt der Zähler "3/7", während
// eine andere Menge markiert ist).
//
// Bewusst nicht im Inline-Viewer der Karte: dort ist der Platz zu knapp, und
// wer im PDF suchen will, ist in der Großansicht besser aufgehoben.

const MAX_SEITEN_CHIPS = 12;

export default function PdfFindbar({
  value,
  onChange,
  matchCount,
  activeIndex,
  pages,
  ursprungsbegriff,
  onStep,
  onZuruecksetzen,
  onSeite,
  inputRef,
}: {
  value: string;
  onChange: (next: string) => void;
  matchCount: number;
  /** 0-basiert; für die Anzeige "3/7" wird +1 gerechnet. */
  activeIndex: number;
  /** 1-basierte Seitenzahlen mit Treffern. */
  pages: number[];
  /** Der Begriff aus der Explorer-Suche — nur gesetzt, wenn abgewichen wurde. */
  ursprungsbegriff: string | null;
  onStep: (dir: 1 | -1) => void;
  onZuruecksetzen: () => void;
  onSeite: (seite: number) => void;
  inputRef?: React.Ref<HTMLInputElement>;
}) {
  const leer = !value.trim();
  const sichtbareSeiten = pages.slice(0, MAX_SEITEN_CHIPS);
  const weitere = pages.length - sichtbareSeiten.length;

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      onStep(e.shiftKey ? -1 : 1);
    } else if (e.key === "Escape") {
      e.preventDefault();
      onChange("");
      (e.target as HTMLInputElement).blur();
    }
  }

  return (
    <div className="pdffind">
      <div className="pdffind-row">
        <span className="pdffind-field">
          <Search className="ic" aria-hidden="true" />
          <input
            ref={inputRef}
            type="search"
            className="pdffind-input"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Im PDF suchen"
            aria-label="Im PDF suchen"
            spellCheck={false}
          />
        </span>

        {!leer && (
          <span className="pdffind-count" aria-live="polite">
            {matchCount === 0 ? "Keine Treffer" : `${activeIndex + 1}/${matchCount}`}
          </span>
        )}

        <button
          type="button"
          className="pdffind-btn"
          onClick={() => onStep(-1)}
          disabled={matchCount === 0}
          aria-label="Vorheriger Treffer"
          title="Vorheriger Treffer (Shift+Enter)"
        >
          <ChevronLeft className="ic" aria-hidden="true" />
        </button>
        <button
          type="button"
          className="pdffind-btn"
          onClick={() => onStep(1)}
          disabled={matchCount === 0}
          aria-label="Nächster Treffer"
          title="Nächster Treffer (Enter)"
        >
          <ChevronRight className="ic" aria-hidden="true" />
        </button>

        {/* Erscheint nur bei Abweichung: stellt den Begriff aus der
            Explorer-Suche wieder her, den das Tippen ersetzt hat. */}
        {ursprungsbegriff && (
          <button
            type="button"
            className="pdffind-btn"
            onClick={onZuruecksetzen}
            aria-label={`Suchbegriff „${ursprungsbegriff}" wiederherstellen`}
            title={`Suchbegriff „${ursprungsbegriff}" wiederherstellen`}
          >
            <RotateCcw className="ic" aria-hidden="true" />
          </button>
        )}
      </div>

      {pages.length > 0 && (
        <div className="pdffind-pages">
          <span className="pdffind-pages-label">Seiten:</span>
          {sichtbareSeiten.map((s) => (
            <button
              key={s}
              type="button"
              className="pdffind-page"
              onClick={() => onSeite(s)}
              title={`Zum ersten Treffer auf Seite ${s}`}
            >
              {s}
            </button>
          ))}
          {weitere > 0 && <span className="pdffind-pages-rest">… (+{weitere})</span>}
        </div>
      )}
    </div>
  );
}
