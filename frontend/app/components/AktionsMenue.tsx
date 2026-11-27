"use client";
// analytics: generische Menühülle, die Aufrufer melden ihre Aktion (Heute-Spalte, Mandatsträger-Kacheln, Themen-Karte)

// Menü „…" für seltenere Aktionen an einem Eintrag (zuerst: Themen-Karte auf
// „Meine Themen"). Anders als Konto- und Ansicht-Menü ist es ein echtes
// role="menu": Pfeiltasten, Pos1 und Ende führen durch die Punkte
// (`lib/menue-tastatur.ts`), Tab verlässt das Menü, Escape schließt es.
//
// Kontrolliert (`offen`/`onOffenChange`), weil der Eintrag das Menü nach einer
// Aktion schließen muss. `fuss` liegt UNTER der Liste und außerhalb von
// role="menu": eine Rückfrage mit „Löschen"/„Abbrechen" besteht aus Knöpfen,
// nicht aus Menüpunkten.

import { useCallback, useEffect, useId, useRef, type ReactNode } from "react";
import { Ellipsis, type LucideIcon } from "lucide-react";
import { naechsterMenuePunkt } from "@/lib/menue-tastatur";
import { useSchliessenBeiAussen } from "./aufklapp-schliessen";

const PUNKT = '[role^="menuitem"]:not(:disabled)';

export function AktionsMenue({
  label,
  offen,
  onOffenChange,
  knopfClassName = "",
  fuss,
  children,
}: {
  label: string;
  offen: boolean;
  onOffenChange: (offen: boolean) => void;
  knopfClassName?: string;
  fuss?: ReactNode;
  children: ReactNode;
}) {
  const wurzel = useRef<HTMLDivElement | null>(null);
  const knopf = useRef<HTMLButtonElement | null>(null);
  const liste = useRef<HTMLDivElement | null>(null);
  const panelId = useId();
  const schliessen = useCallback(() => onOffenChange(false), [onOffenChange]);
  useSchliessenBeiAussen({ offen, wurzel, knopf, schliessen });

  // Beim Öffnen steht der Fokus auf dem ersten Punkt, beim Schließen kehrt er
  // zum Knopf zurück, sofern er noch im Panel lag (sonst nähme das Schließen
  // per Klick daneben dem angeklickten Element den Fokus weg).
  const warOffen = useRef(false);
  useEffect(() => {
    if (offen) {
      warOffen.current = true;
      liste.current?.querySelector<HTMLElement>(PUNKT)?.focus();
      return;
    }
    // Nur beim Übergang offen → zu, sonst holte sich beim ersten Rendern
    // jeder Menü-Knopf der Liste den Fokus.
    if (!warOffen.current) return;
    warOffen.current = false;
    const aktiv = document.activeElement;
    if (aktiv === document.body || (aktiv && wurzel.current?.contains(aktiv))) {
      knopf.current?.focus();
    }
  }, [offen]);

  function taste(e: React.KeyboardEvent) {
    const punkte = Array.from(liste.current?.querySelectorAll<HTMLElement>(PUNKT) ?? []);
    const ziel = naechsterMenuePunkt(e.key, punkte.indexOf(document.activeElement as HTMLElement), punkte.length);
    if (ziel === null) return;
    e.preventDefault();
    punkte[ziel]?.focus();
  }

  return (
    <div className="aktionsmenue" ref={wurzel}>
      <button
        ref={knopf}
        type="button"
        className={knopfClassName}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={offen}
        aria-controls={panelId}
        onClick={() => onOffenChange(!offen)}
      >
        <Ellipsis className="ic" aria-hidden="true" />
      </button>
      {offen && (
        <div id={panelId} className="aktionsmenue-panel">
          <div role="menu" aria-label={label} ref={liste} onKeyDown={taste}>
            {children}
          </div>
          {fuss}
        </div>
      )}
    </div>
  );
}

export function MenuePunkt({
  icon: Icon,
  text,
  hinweis,
  gefaehrlich = false,
  disabled = false,
  onClick,
}: {
  icon: LucideIcon;
  text: string;
  hinweis?: string;
  gefaehrlich?: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      tabIndex={-1}
      className={`aktionsmenue-punkt${gefaehrlich ? " is-gefaehrlich" : ""}`}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon className="ic" aria-hidden="true" />
      <span className="aktionsmenue-text">
        <b>{text}</b>
        {hinweis && <small className="aktionsmenue-hinweis">{hinweis}</small>}
      </span>
    </button>
  );
}

export function MenueSchalter({
  icon: Icon,
  text,
  hinweis,
  an,
  disabled = false,
  onClick,
}: {
  icon: LucideIcon;
  text: string;
  hinweis?: string;
  an: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="menuitemcheckbox"
      aria-checked={an}
      tabIndex={-1}
      className="aktionsmenue-punkt"
      disabled={disabled}
      onClick={onClick}
    >
      <Icon className="ic" aria-hidden="true" />
      <span className="aktionsmenue-text">
        <b>{text}</b>
        {hinweis && <small className="aktionsmenue-hinweis">{hinweis}</small>}
      </span>
      <span className={`aktionsmenue-schalter${an ? " is-an" : ""}`} aria-hidden="true" />
    </button>
  );
}

export function MenueTrenner() {
  return <span role="separator" className="aktionsmenue-trenner" />;
}
