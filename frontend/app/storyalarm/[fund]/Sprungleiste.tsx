"use client";
// analytics: Springen innerhalb der Seite, Autocapture reicht; das Öffnen des Funds meldet FundAktionen

// Klebende Sprungleiste der Fundseite (Variante 6, Bildschirm 3): klebt unter
// der Kopfleiste (`top: var(--kopf-hoehe)`), markiert den Abschnitt im Blick
// (Scroll-Spy) und rollt die Markierung auf schmalen Bildschirmen seitlich ins
// Bild. Ein Klick springt so, dass die Überschrift unter der Leiste frei bleibt.

import { useEffect, useRef, useState, type MouseEvent } from "react";
import type { AbschnittId } from "@/lib/storyalarm";

export default function Sprungleiste({ abschnitte }: { abschnitte: { id: AbschnittId; label: string }[] }) {
  const nav = useRef<HTMLElement>(null);
  const innen = useRef<HTMLDivElement>(null);
  const marke = useRef<HTMLSpanElement>(null);
  const [aktiv, setAktiv] = useState<AbschnittId | null>(null);
  const [klebt, setKlebt] = useState(false);
  const gesperrt = useRef<AbschnittId | null>(null);

  useEffect(() => {
    let rahmen = 0;
    const pruefe = () => {
      rahmen = 0;
      const n = nav.current;
      if (!n) return;
      const r = n.getBoundingClientRect();
      document.documentElement.style.setProperty("--sa-sprung-h", `${n.offsetHeight}px`);
      const kopfLeiste = document.querySelector<HTMLElement>(".app-head");
      if (kopfLeiste) document.documentElement.style.setProperty("--sa-kopf", `${kopfLeiste.offsetHeight}px`);
      // Klebt, sobald die Marke vor der Leiste unter der Kopfleiste verschwunden ist.
      const kopf = document.querySelector(".app-head")?.getBoundingClientRect().bottom ?? 0;
      setKlebt((marke.current?.getBoundingClientRect().top ?? kopf) < kopf);
      if (gesperrt.current) {
        setAktiv(gesperrt.current);
        return;
      }
      const kante = r.bottom + 24;
      let akt: AbschnittId | null = null;
      for (const a of abschnitte) {
        const el = document.getElementById(a.id);
        if (el && el.getBoundingClientRect().top <= kante) akt = a.id;
      }
      const amEnde = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
      if (amEnde && akt) akt = abschnitte[abschnitte.length - 1].id;
      setAktiv(akt);
    };
    const anstossen = () => {
      if (!rahmen) rahmen = requestAnimationFrame(pruefe);
    };
    // Nach einem Sprung bleibt die Markierung beim gewählten Abschnitt, bis der
    // Mensch selbst scrollt oder tippt. Sonst spränge sie am Seitenende auf den
    // letzten Abschnitt, weil ein kurzer Abschnitt dort nie oben ankommt.
    const freigeben = () => {
      if (!gesperrt.current) return;
      gesperrt.current = null;
      anstossen();
    };
    const NUTZER = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
    pruefe();
    window.addEventListener("scroll", anstossen, { passive: true });
    window.addEventListener("resize", anstossen);
    for (const t of NUTZER) window.addEventListener(t, freigeben, { passive: true });
    return () => {
      window.removeEventListener("scroll", anstossen);
      window.removeEventListener("resize", anstossen);
      for (const t of NUTZER) window.removeEventListener(t, freigeben);
      if (rahmen) cancelAnimationFrame(rahmen);
    };
  }, [abschnitte]);

  // Die Markierung seitlich ins Bild rollen (schmale Bildschirme), nur seitlich.
  useEffect(() => {
    const box = innen.current;
    const a = box?.querySelector<HTMLElement>('a[aria-current="true"]');
    if (!box || !a) return;
    const l = a.offsetLeft - box.offsetLeft;
    const r = l + a.offsetWidth;
    if (l < box.scrollLeft || r > box.scrollLeft + box.clientWidth) {
      const ruhig = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      box.scrollTo({ left: Math.max(0, l - 24), behavior: ruhig ? "auto" : "smooth" });
    }
  }, [aktiv]);

  const springe = (e: MouseEvent<HTMLAnchorElement>, id: AbschnittId) => {
    const ziel = document.getElementById(id);
    const n = nav.current;
    if (!ziel || !n) return;
    e.preventDefault();
    const ruhig = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Sofort quittieren, nicht durch die Zwischenabschnitte wandern.
    gesperrt.current = id;
    setAktiv(id);
    // Nach dem Sprung klebt die Leiste unter der Kopfleiste: dort endet sie.
    const kopf = document.querySelector(".app-head")?.getBoundingClientRect().bottom ?? 0;
    const versatz = Math.max(kopf, 0) + n.getBoundingClientRect().height + 12;
    const y = window.scrollY + ziel.getBoundingClientRect().top - versatz;
    window.scrollTo({ top: Math.max(0, y), behavior: ruhig ? "auto" : "smooth" });
    ziel.setAttribute("tabindex", "-1");
    ziel.focus({ preventScroll: true });
    window.history.replaceState(null, "", `#${id}`);
  };

  return (
    <>
      <span ref={marke} className="sa-sprung-marke" aria-hidden="true" />
      <nav ref={nav} className={`sa-sprung${klebt ? " is-klebt" : ""}`} aria-label="Abschnitte des Funds">
        <div className="sa-sprung-in" ref={innen}>
          {abschnitte.map((a) => (
            <a
              key={a.id}
              href={`#${a.id}`}
              aria-current={aktiv === a.id ? "true" : undefined}
              onClick={(e) => springe(e, a.id)}
            >
              {a.label}
            </a>
          ))}
        </div>
      </nav>
    </>
  );
}
