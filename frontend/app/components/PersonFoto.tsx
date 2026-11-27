"use client";
// analytics: nur Foto vergrößern, Autocapture reicht

import { useState } from "react";
import Popover from "./Popover";

// Klickbarer Profil-Avatar mit Lightbox: der 64px-Kreis-Avatar beschneidet das
// 3:4-Portrait zwangslaeufig — ein Klick zeigt das Foto unbeschnitten in
// Originalgroesse im geteilten Popover (funktioniert auch verschachtelt im
// Intercepting-Personen-Modal, s. Popover-Scroll-Lock-Zaehler/Escape-Stack).
// Ohne Foto: reine Initialen-Kachel, nicht klickbar.
export function PersonFoto({ src, name, fallback, groesse }: {
  src: string | null;
  name: string;
  fallback: string;
  /**
   * Kantenlaenge in Pixeln. Der Dossier-Avatar ist 64 px gross und bleibt die
   * Vorgabe; die Seitenspalte der Heute-Ansicht braucht 32, eine Vorschau-Reihe
   * 26. Bewusst eine feste Auswahl statt einer freien Zahl: die drei Groessen
   * stehen als Klassen im CSS, damit Schriftgroesse und Ausschnitt mitwandern.
   */
  groesse?: 26 | 32 | 64;
}) {
  const [open, setOpen] = useState(false);
  const klasse = `person-avatar${groesse && groesse !== 64 ? ` person-avatar--${groesse}` : ""}`;
  if (!src) {
    return (
      <div className={klasse} aria-hidden>
        <span>{fallback}</span>
      </div>
    );
  }
  return (
    <>
      <button
        type="button"
        className={`${klasse} person-avatar--btn`}
        onClick={() => setOpen(true)}
        aria-label={`Foto von ${name} in Originalgröße anzeigen`}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt={`Foto von ${name}`} />
      </button>
      {open && (
        <Popover className="person-foto-popover" ariaLabel={`Foto von ${name}`} onClose={() => setOpen(false)}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={src} alt={`Foto von ${name}`} className="person-foto-full" />
          <p className="person-foto-caption">{name}</p>
        </Popover>
      )}
    </>
  );
}
