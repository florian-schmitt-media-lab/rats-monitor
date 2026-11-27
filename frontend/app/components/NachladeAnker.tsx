"use client";

import { useEffect, useRef } from "react";

// Unsichtbarer Anker am Ende einer Trefferliste. Kommt er in die Nähe des
// Sichtfelds, legt die Liste den nächsten Schwung Karten nach.
//
// Lag bis zur Gruppierung der Trefferliste im explorer-client; seit jede
// Klappgruppe ihr eigenes progressives Nachladen führt (und das
// Personen-Dossier dieselben Gruppen zeigt), gehört er in die gemeinsame
// Komponenten-Ablage.
//
// Drei Punkte, die man dem Code sonst nicht ansieht:
//  1. **`karten` gehört in die Abhängigkeiten.** Ein IntersectionObserver meldet
//     nur WECHSEL. Bleibt der Anker nach dem Nachlegen weiterhin im Sichtfeld,
//     käme nie wieder ein Ereignis und die Liste bliebe hängen. Ein neuer
//     Observer je Schwung meldet dagegen sofort den aktuellen Stand — die Kette
//     läuft weiter, bis der Anker wirklich aus dem Rand herausgescrollt ist.
//  2. **`rootMargin` lädt eine Bildschirmhöhe im Voraus**, damit beim Scrollen
//     keine leere Lücke entsteht.
//  3. **Ohne IntersectionObserver wird sofort alles gerendert.** Eine schwere
//     Seite ist besser als eine Trefferliste, die stumm bei 60 Karten endet.
const ANKER_VORLAUF = "800px";

export function NachladeAnker({ karten, onNah }: { karten: number; onNah: () => void }) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      onNah();
      return;
    }
    const obs = new IntersectionObserver(
      (eintraege) => {
        if (eintraege.some((e) => e.isIntersecting)) onNah();
      },
      { rootMargin: `${ANKER_VORLAUF} 0px` }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [karten, onNah]);
  return <div ref={ref} aria-hidden="true" style={{ height: 1 }} />;
}

export default NachladeAnker;
