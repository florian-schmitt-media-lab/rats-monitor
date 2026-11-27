"use client";
// analytics: die Auswahl meldet AppChrome.setzeAnsicht (ansicht_geaendert)

// Menü „Ansicht" in der Kopfleiste: Textgröße (Barrierefreiheit) und
// Farbschema. Ersetzt den früheren Farbschema-Umschalter, der als drittes
// Segment-Control in der ohnehin vollen Leiste stand und auf schmalen Fenstern
// als Erstes verschwand.
//
// Der Zustand liegt in <AppChrome> (Konto + Geräte-Spiegel, lib/darstellung);
// hier steht nur, wie das Menü aussieht und sich bedienen lässt:
// - Aufklapp-Knopf (`aria-expanded`) mit einem am Knopf verankerten Panel,
//   KEIN Popover mit Backdrop: man soll beim Durchprobieren sehen, wie die
//   Seite dahinter wächst. Eine Auswahl lässt das Panel deshalb offen.
// - Zwei native Radio-Gruppen (fieldset/legend): Pfeiltasten, Screenreader-
//   Ansage und Fokus gibt es damit ohne eigenen Tastatur-Code.
// - Schließen per Escape (Fokus zurück auf den Knopf), Klick daneben oder
//   Tab aus dem Menü heraus.

import { useEffect, useId, useRef, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { THEME_OPTIONS } from "@/lib/theme";
import { TEXTGROESSE_OPTIONS } from "@/lib/textgroesse";
import type { Achse, Darstellung } from "@/lib/darstellung";

const GRUPPEN: {
  achse: Achse;
  legend: string;
  options: readonly { value: string; label: string }[];
}[] = [
  { achse: "textgroesse", legend: "Textgröße", options: TEXTGROESSE_OPTIONS },
  { achse: "theme", legend: "Farbschema", options: THEME_OPTIONS },
];

export default function AnsichtMenue() {
  const { ansicht, setzeAnsicht } = useAppChrome();
  const [offen, setOffen] = useState(false);
  const wurzel = useRef<HTMLDivElement | null>(null);
  const knopf = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();

  useEffect(() => {
    if (!offen) return;
    // Fokus auf die gewählte Textgröße: wer das Menü per Tastatur öffnet, kann
    // sofort mit den Pfeiltasten umschalten.
    wurzel.current?.querySelector<HTMLInputElement>("input:checked")?.focus();

    const draussen = (e: PointerEvent) => {
      if (!wurzel.current?.contains(e.target as Node)) setOffen(false);
    };
    const taste = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOffen(false);
      knopf.current?.focus();
    };
    // Tab aus dem Menü heraus: erst schließen, wenn der Fokus WIRKLICH außerhalb
    // ankommt. Ein `blur` am Menü taugt dafür nicht: der Mausklick auf eine
    // Beschriftung zieht den Fokus beim Drücken vom Radio ab (relatedTarget
    // null), das Menü schlösse sich und der Klick liefe ins Leere — genau so
    // war es live, bis 2026-09-23.
    const fokusDraussen = (e: FocusEvent) => {
      if (!wurzel.current?.contains(e.target as Node)) setOffen(false);
    };
    document.addEventListener("pointerdown", draussen);
    document.addEventListener("keydown", taste);
    document.addEventListener("focusin", fokusDraussen);
    return () => {
      document.removeEventListener("pointerdown", draussen);
      document.removeEventListener("keydown", taste);
      document.removeEventListener("focusin", fokusDraussen);
    };
  }, [offen]);

  function umschalten() {
    addBreadcrumb("action", offen ? "ansicht-menue-zu" : "ansicht-menue-auf", {});
    setOffen(!offen);
  }

  return (
    <div className="ansicht" ref={wurzel}>
      <button
        ref={knopf}
        type="button"
        className="head-btn head-btn-text ansicht-knopf"
        aria-expanded={offen}
        aria-controls={panelId}
        aria-label="Ansicht: Textgröße und Farbschema"
        title="Textgröße und Farbschema"
        onClick={umschalten}
      >
        <SlidersHorizontal className="ic" aria-hidden="true" />
        <span className="head-btn-label">Ansicht</span>
      </button>

      {offen && (
        <div id={panelId} className="ansicht-panel" role="group" aria-label="Ansicht">
          {GRUPPEN.map((g) => (
            <fieldset key={g.achse} className="ansicht-gruppe">
              <legend>{g.legend}</legend>
              <div className="ansicht-wahl">
                {g.options.map((o) => (
                  <label key={o.value}>
                    <input
                      type="radio"
                      name={`ansicht-${g.achse}`}
                      value={o.value}
                      checked={ansicht[g.achse] === o.value}
                      onChange={() =>
                        setzeAnsicht(g.achse, o.value as Darstellung[typeof g.achse])
                      }
                    />
                    <span>{o.label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
        </div>
      )}
    </div>
  );
}
