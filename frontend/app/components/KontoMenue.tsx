"use client";
// analytics: Menü öffnen und Abmelden, Autocapture reicht

// Konto in der Kopfleiste: nur der Avatar mit den Initialen, Name und Mail
// stehen erst im Panel (seit 2026-10-14, der Name kostete die Navigation
// rund 120 px, und den eigenen Namen kennt man). Dahinter „Abmelden". Bis
// 2026-09-29 stand „Abmelden" als eigener Knopf neben dem Avatar und drängte
// die Leiste zusammen; man meldet sich selten ab, also darf es eine Ebene
// tiefer liegen (mockups/heute-luft-varianten.html, Variante A).
//
// Dasselbe Bedienmuster wie das Menü „Ansicht": Aufklapp-Knopf mit
// `aria-expanded`, am Knopf verankertes Panel, schließen per Escape (Fokus
// zurück auf den Knopf), Klick daneben oder Fokus außerhalb.

import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, LogOut } from "lucide-react";
import type { Session } from "@/app/components/AppChrome";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { initialen } from "@/lib/initialen";
import { PRIVAT } from "@/lib/analytics/posthog-config";

export default function KontoMenue({
  session,
  onAbmelden,
}: {
  session: Session;
  onAbmelden: () => void;
}) {
  const [offen, setOffen] = useState(false);
  const wurzel = useRef<HTMLDivElement | null>(null);
  const knopf = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();

  useEffect(() => {
    if (!offen) return;
    const draussen = (e: PointerEvent) => {
      if (!wurzel.current?.contains(e.target as Node)) setOffen(false);
    };
    const taste = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOffen(false);
      knopf.current?.focus();
    };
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
    addBreadcrumb("action", offen ? "konto-menue-zu" : "konto-menue-auf", {});
    setOffen(!offen);
  }

  return (
    <div className="konto" ref={wurzel}>
      <button
        ref={knopf}
        type="button"
        className={`konto-knopf ${PRIVAT}`}
        aria-label={`Konto: ${session.name}`}
        aria-expanded={offen}
        aria-controls={panelId}
        onClick={umschalten}
      >
        <span className={`avatar ${PRIVAT}`} aria-hidden="true">
          {initialen(session.name)}
        </span>
        <ChevronDown className="ic konto-chev" aria-hidden="true" />
      </button>
      {offen && (
        <div id={panelId} className="konto-panel">
          <div className={`konto-wer ${PRIVAT}`}>
            <b>{session.name}</b>
            <span>{session.email}</span>
          </div>
          <button type="button" className="konto-abmelden" onClick={onAbmelden}>
            <LogOut className="ic" aria-hidden="true" />
            Abmelden
          </button>
        </div>
      )}
    </div>
  );
}
