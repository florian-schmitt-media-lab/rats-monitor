"use client";

import { useLinkStatus } from "next/link";

// Kleiner Dreh-Kreis hinter einem Link-Text, solange die Navigation läuft.
//
// Warum: Links in langen Listen tragen `prefetch={false}` (frontend/CLAUDE.md),
// und dann blockiert Next die Navigation, bis der Server geantwortet hat. Auf
// einer kalten Instanz waren das bis zu 8 s ohne jede Rückmeldung; der Klick
// sah aus, als sei nichts passiert, und provozierte Mehrfachklicks (gemeldet
// am 24.09.2026). `useLinkStatus` meldet genau diesen Schwebezustand.
//
// Muss INNERHALB eines `<Link>` stehen. Das Element ist immer gerendert und
// nimmt keinen Platz ein (s. `.link-laedt` in globals.css), damit beim
// Umschalten nichts springt; sichtbar wird es erst nach kurzer Verzögerung,
// eine schnelle Navigation blitzt also nicht.
export default function LinkLaedt() {
  const { pending } = useLinkStatus();
  return <span aria-hidden="true" className={pending ? "link-laedt is-pending" : "link-laedt"} />;
}
