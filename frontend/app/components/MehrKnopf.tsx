"use client";
// analytics: nur Auf- und Zuklappen, Autocapture reicht

import { ChevronDown } from "lucide-react";

/**
 * Der Aufklapp-Knopf unter einer gedeckelten Liste.
 *
 * Er sagt, WIE VIELE noch kommen — „Mehr anzeigen" allein verschweigt, ob
 * einer oder dreißig dahinterstehen. Bei nichts Verstecktem rendert er gar
 * nichts, damit unter einer kurzen Liste keine leere Zeile steht.
 *
 * Liegt hier und nicht in `heute-client`, weil ihn drei Stellen brauchen: die
 * Karten der Seitenspalte auf der Heute-Ansicht und die Mitgliederliste in der
 * Seitenspalte der Sitzungsseite, die sonst hinter einem unsichtbaren
 * Innen-Scroll abbricht.
 */
export default function MehrKnopf({
  versteckt,
  offen,
  einzahl,
  mehrzahl,
  onClick,
}: {
  versteckt: number;
  offen: boolean;
  /** Einzahl MIT Artikelform, z.B. „weiteres Thema" — das Geschlecht wechselt. */
  einzahl: string;
  /** Mehrzahl, z.B. „weitere Themen". */
  mehrzahl: string;
  onClick: () => void;
}) {
  if (versteckt <= 0) return null;
  return (
    <button type="button" className="mehr-knopf" aria-expanded={offen} onClick={onClick}>
      <ChevronDown className="ic" aria-hidden="true" />
      {offen
        ? "Weniger anzeigen"
        : `${versteckt} ${versteckt === 1 ? einzahl : mehrzahl} anzeigen`}
    </button>
  );
}
