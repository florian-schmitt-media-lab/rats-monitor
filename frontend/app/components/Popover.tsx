"use client";
// analytics: generische Hülle (Schließen), die Aufrufer melden ihre Aktion

// Geteiltes seitenfuellendes Popover: Backdrop + Scroll-Lock + Escape + Close-
// Button, per createPortal an <body> gehaengt. Genutzt von KommunenVisibility,
// DateRangePicker (popover-cal), GremiumPopover, PersonModal und der Foto-
// Lightbox — vorher war dieses Muster dreimal Wort fuer Wort dupliziert.
//
// Der Portal ist entscheidend, nicht bloss Kosmetik: das position:fixed-Backdrop
// (z-index:50) darf NICHT im Baum unter einem eigenen Stacking-Context haengen
// (z.B. die sticky <aside> oder die klebende Knopfleiste `.is-expanded > .card-leiste`),
// sonst wird sein z-index nur INNERHALB dieses Kontexts gewertet und Sidebar-/
// Karten-Inhalt legt sich darueber. Am <body> gilt der z-index gegen den Wurzel-
// Stacking-Context → deckt zuverlaessig alles ab.
//
// Popovers sind VERSCHACHTELBAR (Foto-Lightbox im Personen-Modal). Dafuer:
// - Scroll-Lock mit Modul-Zaehler: nur das ERSTE Popover friert den Scroll ein
//   (merkt sich scrollY), nur das LETZTE gibt ihn wieder frei. Ein naiver Lock
//   je Instanz wuerde beim zweiten Popover window.scrollY=0 messen (body ist
//   schon position:fixed) und beim Schliessen nach oben springen.
// - Escape-Stack: Escape schliesst nur das OBERSTE Popover, nicht alle auf einmal.
//
// Varianten steuern nur `className` (popover-narrow / popover-cal / …) und das
// optionale `ariaLabel`; die innere Struktur (Head, Body, Footer) liefert jeder
// Aufrufer selbst als children.
//
// `backdropClassName`, `ariaLabelledBy` und `fokus` sind spaeter fuer das
// Vollbild-Modal „Mein Gebiet" dazugekommen. Alle drei sind OPTIONAL und aendern
// ohne Angabe nichts: die fuenf aelteren Aufrufer verhalten sich unveraendert.
// Insbesondere bleibt die Fokus-Verwaltung bewusst abschaltbar — sie in allen
// Popovers zu erzwingen waere eine Verhaltensaenderung an fuenf Stellen, die
// diese Aufgabe nicht verlangt.

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { aktuellerZoom } from "@/lib/darstellung";

let scrollLocks = 0;
let savedScrollY = 0;
const escapeStack: symbol[] = [];

function lockScroll() {
  if (scrollLocks++ > 0) return;
  savedScrollY = window.scrollY;
  document.documentElement.style.overflow = "hidden";
  document.body.style.overflow = "hidden";
  document.body.style.position = "fixed";
  // `scrollY` zählt in Fenster-Pixeln, `top` am <body> aber in Layout-Pixeln,
  // die der Seiten-Zoom (Textgröße, lib/darstellung) noch einmal vergrößert.
  // Ohne das Teilen rutschte der Inhalt hinter dem Backdrop um (Zoom − 1) ×
  // Scrollweg weg — bei „Sehr groß" fast die Hälfte.
  document.body.style.top = `-${savedScrollY / aktuellerZoom()}px`;
  document.body.style.width = "100%";
}

function unlockScroll() {
  if (--scrollLocks > 0) return;
  document.documentElement.style.overflow = "";
  document.body.style.overflow = "";
  document.body.style.position = "";
  document.body.style.top = "";
  document.body.style.width = "";
  window.scrollTo(0, savedScrollY);
}

export default function Popover({
  children,
  onClose,
  className,
  backdropClassName,
  ariaLabel,
  ariaLabelledBy,
  fokus = false,
}: {
  children: React.ReactNode;
  onClose: () => void;
  className?: string;
  /** Zusatzklasse fuer das Backdrop — nur das Vollbild braucht sie (kein Rand). */
  backdropClassName?: string;
  ariaLabel?: string;
  /** Id der Ueberschrift im Dialog. Schlaegt `ariaLabel`, wenn beide gesetzt sind. */
  ariaLabelledBy?: string;
  /**
   * Fokus beim Oeffnen in den Dialog legen und beim Schliessen auf das
   * ausloesende Element zurueckgeben. Ohne das landet die Tastatur nach dem
   * Klick weiter hinter dem Overlay.
   */
  fokus?: boolean;
}) {
  const id = useRef<symbol | null>(null);
  if (id.current === null) id.current = Symbol("popover");
  const dialog = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    lockScroll();
    return unlockScroll;
  }, []);

  // Das auslösende Element wird beim ersten Rendern gemerkt, nicht im Effekt:
  // ein `autoFocus` im Inhalt greift schon beim Einhängen, und der Effekt sähe
  // dann das Eingabefeld statt des Auslösers (der Fokus landete nach Esc im Nichts).
  const ausloeser = useRef<Element | null | undefined>(undefined);
  if (ausloeser.current === undefined && typeof document !== "undefined") {
    ausloeser.current = document.activeElement;
  }

  useEffect(() => {
    if (!fokus) return;
    const vorher = ausloeser.current;
    const el = dialog.current;
    // Hat der Inhalt per `autoFocus` schon ein Feld gewählt, bleibt der Fokus dort.
    if (!el?.contains(document.activeElement)) el?.focus();
    return () => {
      // Hängt der Dialog noch (StrictMode probt das Aushängen), bleibt der Fokus drin.
      if (el?.isConnected) return;
      // Auch eine SVG-Fläche kann der Auslöser sein, nicht nur ein HTML-Element.
      if ((vorher instanceof HTMLElement || vorher instanceof SVGElement) && vorher.isConnected) vorher.focus();
    };
  }, [fokus]);

  useEffect(() => {
    const me = id.current!;
    escapeStack.push(me);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && escapeStack[escapeStack.length - 1] === me) onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      escapeStack.splice(escapeStack.indexOf(me), 1);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  // Nur clientseitig: das Popover wird ohnehin erst nach einem Klick gerendert,
  // aber der Guard haelt createPortal von jedem SSR-Pfad fern.
  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      className={`popover-backdrop${backdropClassName ? ` ${backdropClassName}` : ""}`}
      onClick={onClose}
    >
      <div
        ref={dialog}
        tabIndex={-1}
        className={`popover${className ? ` ${className}` : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabelledBy ? undefined : ariaLabel}
        aria-labelledby={ariaLabelledBy}
        onClick={(e) => e.stopPropagation()}
      >
        <button
          className="popover-close"
          aria-label="Schließen"
          title="Schließen"
          onClick={onClose}
        >
          <X className="ic" aria-hidden="true" />
        </button>
        {children}
      </div>
    </div>,
    document.body,
  );
}
