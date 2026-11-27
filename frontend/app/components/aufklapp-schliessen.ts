"use client";

// Schließt ein aufgeklapptes Panel per Escape (Fokus zurück auf den Knopf),
// Klick daneben oder Fokus außerhalb. Derselbe Block steht noch eigenständig
// in `KontoMenue`, `AnsichtMenue` und `DokumentLeiste`; sie können ihn bei
// Gelegenheit hierher übernehmen.

import { useEffect, type RefObject } from "react";

export function useSchliessenBeiAussen({
  offen,
  wurzel,
  knopf,
  schliessen,
}: {
  offen: boolean;
  wurzel: RefObject<HTMLElement | null>;
  knopf: RefObject<HTMLElement | null>;
  schliessen: () => void;
}): void {
  useEffect(() => {
    if (!offen) return;
    const draussen = (e: Event) => {
      if (!wurzel.current?.contains(e.target as Node)) schliessen();
    };
    const taste = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      schliessen();
      knopf.current?.focus();
    };
    document.addEventListener("pointerdown", draussen);
    document.addEventListener("keydown", taste);
    document.addEventListener("focusin", draussen);
    return () => {
      document.removeEventListener("pointerdown", draussen);
      document.removeEventListener("keydown", taste);
      document.removeEventListener("focusin", draussen);
    };
  }, [offen, wurzel, knopf, schliessen]);
}
