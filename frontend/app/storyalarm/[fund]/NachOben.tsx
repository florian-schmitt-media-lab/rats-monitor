"use client";
// analytics: reines Scrollen nach oben, Autocapture reicht (Muster BackToTop im Explorer)

// „Nach oben“ auf der Fundseite: derselbe Knopf wie im Explorer (.backtotop),
// erscheint nach etwas Scrollen (lib/back-to-top).

import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";
import { shouldShowBackToTop } from "@/lib/back-to-top";

export default function NachOben() {
  const [sichtbar, setSichtbar] = useState(false);
  useEffect(() => {
    const pruefe = () => setSichtbar(shouldShowBackToTop(window.scrollY));
    pruefe();
    window.addEventListener("scroll", pruefe, { passive: true });
    return () => window.removeEventListener("scroll", pruefe);
  }, []);
  return (
    <button
      type="button"
      className={`backtotop sa-oben${sichtbar ? " is-visible" : ""}`}
      aria-label="Nach oben springen"
      aria-hidden={!sichtbar}
      tabIndex={sichtbar ? 0 : -1}
      onClick={() => {
        const ruhig = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        window.scrollTo({ top: 0, behavior: ruhig ? "auto" : "smooth" });
        document.querySelector<HTMLElement>(".sa-fund .person-back")?.focus({ preventScroll: true });
      }}
    >
      <ArrowUp className="ic" aria-hidden="true" />
    </button>
  );
}
