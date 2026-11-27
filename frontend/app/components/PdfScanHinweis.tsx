"use client";
// analytics: nur Auf- und Zuklappen der Textfassung, Autocapture reicht

import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Info } from "lucide-react";
import {
  emptyStateFor,
  highlightPlainText,
  plainTextMatches,
  textExcerpt,
  type TextSegment,
} from "@/lib/pdf-empty-state";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

// Ehrlicher Hinweis, wenn ein Suchbegriff anliegt, aber nichts markiert werden
// kann. Zwei klar getrennte Fälle:
//
//   "scan"         Das PDF hat praktisch keinen Textlayer. Markieren ist im
//                  Bild prinzipiell unmöglich — als Notlösung bieten wir die
//                  OCR-Textfassung mit markierter Fundstelle an.
//   "kein-treffer" Textlayer da, Begriff kommt schlicht nicht vor. Kein
//                  Textfassungs-Angebot, das wäre nur eine zweite Sackgasse.
//
// Bewusst KEIN dauerhafter "PDF | Textfassung"-Umschalter: die Textfassung ist
// eine Notlösung, kein gleichwertiger Anzeigemodus.

const SIDECAR_TIMEOUT_MS = 5000;

export default function PdfScanHinweis({
  totalChars,
  matchCount,
  term,
  terms,
  textUrl,
}: {
  totalChars: number;
  matchCount: number;
  term: string;
  terms: string[];
  textUrl?: string;
}) {
  const zustand = emptyStateFor(totalChars, matchCount, term);
  const [offen, setOffen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [ladefehler, setLadefehler] = useState(false);
  const [vollstaendig, setVollstaendig] = useState(false);
  const trefferRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!offen || !textUrl || text !== null) return;
    let abgebrochen = false;
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => ctrl.abort(), SIDECAR_TIMEOUT_MS);
    (async () => {
      try {
        const res = await fetch(textUrl, { signal: ctrl.signal });
        if (!res.ok) throw new Error(`Sidecar ${res.status}`);
        const t = await res.text();
        if (!abgebrochen) setText(t);
      } catch (err) {
        if (abgebrochen) return;
        setLadefehler(true);
        // Ein abgebrochener Timeout ist der eingebaute Fallback, kein Vorfall.
        const abbruch = err instanceof DOMException && err.name === "AbortError";
        if (!abbruch && !isTransientNetworkError(err)) {
          reportError(err, { action: "pdf-textfassung", textUrl });
        }
      } finally {
        window.clearTimeout(timer);
      }
    })();
    return () => {
      abgebrochen = true;
      ctrl.abort();
    };
  }, [offen, textUrl, text]);

  // Auf die erste Fundstelle scrollen, sobald die Textfassung steht.
  useEffect(() => {
    if (text) trefferRef.current?.scrollIntoView({ block: "center" });
  }, [text]);

  if (!zustand) return null;

  if (zustand === "kein-treffer") {
    return (
      <p className="pdf-hinweis">
        <Info className="ic" aria-hidden="true" />
        <span>
          „{term}" kommt im PDF-Text nicht vor.
        </span>
      </p>
    );
  }

  const treffer = text ? plainTextMatches(text, terms) : [];
  const auszug = text
    ? vollstaendig
      ? { segments: highlightPlainText(text, terms), gekuerzt: false }
      : textExcerpt(text, treffer)
    : null;

  return (
    <div className="pdf-hinweis pdf-hinweis-scan">
      <Info className="ic" aria-hidden="true" />
      <div className="pdf-hinweis-body">
        <p>
          Gescanntes Dokument — der Text stammt aus automatischer Texterkennung,
          deshalb kann die Fundstelle im Bild nicht markiert werden.
        </p>
        {textUrl && (
          <>
            <button
              type="button"
              className="pdf-hinweis-toggle"
              aria-expanded={offen}
              onClick={() => {
                if (!offen) addBreadcrumb("action", "pdf-textfassung", { textUrl });
                setOffen((o) => !o);
              }}
            >
              {offen ? (
                <ChevronDown className="ic" aria-hidden="true" />
              ) : (
                <ChevronRight className="ic" aria-hidden="true" />
              )}
              <span>Textfassung zeigen</span>
            </button>
            {offen && (
              <div className="pdf-textfassung">
                {ladefehler && <p className="pdf-textfassung-err">Textfassung nicht verfügbar.</p>}
                {!ladefehler && text === null && <p>Textfassung wird geladen …</p>}
                {auszug && (
                  <>
                    <p className="pdf-textfassung-text">
                      {auszug.segments.map((s: TextSegment, i: number) =>
                        s.hit ? (
                          <mark key={i} ref={i === firstHitIndex(auszug.segments) ? trefferRef : undefined}>
                            {s.text}
                          </mark>
                        ) : (
                          <span key={i}>{s.text}</span>
                        )
                      )}
                    </p>
                    {auszug.gekuerzt && !vollstaendig && (
                      <button
                        type="button"
                        className="pdf-hinweis-toggle"
                        onClick={() => setVollstaendig(true)}
                      >
                        gesamten Text zeigen
                      </button>
                    )}
                  </>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function firstHitIndex(segments: TextSegment[]): number {
  return segments.findIndex((s) => s.hit);
}
