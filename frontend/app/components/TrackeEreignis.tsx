"use client";

// Ein Feature-Ereignis aus einer SERVER-Komponente melden.
//
// **Wozu.** Manche Ereignisse kennt nur der Server: `/pdf` weiss aus seinen
// `searchParams`, welches Dokument geöffnet wurde, der Tracker im Browser sieht
// die Query bewusst nie. Diese winzige Client-Komponente ist die Brücke — die
// Server-Seite rendert sie mit den fertigen, unbedenklichen Detail-Werten.
//
// **Feuert genau einmal je Mount.** Die Abhängigkeitsliste ist absichtlich
// leer: ein erneutes Feuern bei jedem Re-Render zählte einen einzigen
// Seitenaufruf mehrfach.

import { useEffect, useRef } from "react";
import { trackFeature } from "@/lib/analytics/tracker";
import { erstmals } from "@/lib/analytics/erstmals";

export default function TrackeEreignis({
  name,
  detail,
  einmalJe,
}: {
  name: string;
  detail?: Record<string, string | number | boolean>;
  /** Dasselbe Ziel nach einem Remount nicht erneut zählen (lib/analytics/erstmals). */
  einmalJe?: string;
}) {
  const gefeuert = useRef(false);
  useEffect(() => {
    if (gefeuert.current) return;
    gefeuert.current = true;
    if (einmalJe && !erstmals(name, einmalJe)) return;
    trackFeature(name, detail);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return null;
}
