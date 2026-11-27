"use client";

// Unsichtbarer Mount-Punkt der Ladezeit-Messung (lib/analytics/ladezeit.ts):
// installiert Klick-Listener und Seitenaufruf-Messung einmalig und meldet jeden
// Pfadwechsel, der eine Klick-Messung abschließt. Der Effekt läuft nach dem
// Commit der neuen Seite, also wenn die Redakteurin sie sieht.
import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { initLadezeit, meldePfadwechsel } from "@/lib/analytics/ladezeit";

export default function LadezeitTracker() {
  useEffect(() => initLadezeit(), []);

  const pathname = usePathname();
  useEffect(() => {
    meldePfadwechsel(pathname);
  }, [pathname]);

  return null;
}
