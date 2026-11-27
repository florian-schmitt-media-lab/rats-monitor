"use client";

// Band über einer Seite, die ein fremdes Gebiet zeigt, weil ein geteilter Link
// dorthin führt (lib/link-gebiet). Das Profil bleibt unberührt; „Zu meinem
// Gebiet" führt auf dieselbe Seite ohne die gebietsgebundenen Filter.

import { useEffect, useRef } from "react";
import { MapPin } from "lucide-react";
import { meldeGastGebiet } from "@/lib/analytics/oberflaeche-meldung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import type { LinkGebiet, LinkSeite } from "@/lib/link-gebiet";
import { GEBIETS_LABEL, type GebietKey } from "@/lib/regionen";

export default function GastGebietHinweis({
  seite,
  link,
  eigenes,
  zuMeinemGebiet,
}: {
  seite: LinkSeite;
  link: LinkGebiet;
  eigenes: GebietKey;
  zuMeinemGebiet: () => void;
}) {
  const { gebiet, quelle } = link;
  // Einmal je Gebiet: `quelle` wechselt von „abgeleitet" auf „parameter",
  // sobald die Seite die URL nachzieht, und StrictMode montiert doppelt.
  const gemeldet = useRef<string | null>(null);
  useEffect(() => {
    if (gemeldet.current === gebiet) return;
    gemeldet.current = gebiet;
    meldeGastGebiet("angezeigt", { seite, gebiet, quelle });
  }, [seite, gebiet, quelle]);

  return (
    <div className="gast-gebiet" role="status">
      <MapPin size={16} aria-hidden className="gast-gebiet-icon" />
      <span>
        Dieser Link zeigt <b>{GEBIETS_LABEL[gebiet]}</b>. Dein Gebiet ist {GEBIETS_LABEL[eigenes]}.
      </span>
      <button
        type="button"
        className="gast-gebiet-btn"
        onClick={() => {
          addBreadcrumb("action", "gast-gebiet-verlassen", { seite, gebiet });
          meldeGastGebiet("zu_meinem_gebiet", { seite, gebiet, quelle });
          zuMeinemGebiet();
        }}
      >
        Zu meinem Gebiet
      </button>
    </div>
  );
}
