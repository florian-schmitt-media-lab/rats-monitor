"use client";

// „In Google Kalender eintragen" — ein Link, kein Knopf mit Zustand: Google
// öffnet den vorausgefüllten Termin in einem neuen Tab, gespeichert wird dort.
// Titel, Dauer und Beschreibung baut lib/kalender-eintrag (eine Regel für
// Sitzungsseite, Vorlagenseite und Startseite).
//
// Gerendert wird erst nach dem Mount, aus drei Gründen, die alle im Browser
// liegen: die Adresse des Ratsmonitors für den Rück-Link (`location.origin`,
// stimmt auch auf Preview-Deploys), das angemeldete Konto (`authuser`) und
// „heute" (die Seiten sind ISR-gecacht; ein Server-„heute" friert ein und
// böte sonst gestern noch einen Termin an, der vorbei ist).
//
// Und erst, wenn die Anmeldung geprüft ist (`profilGeladen`): vorher ist
// `session` noch null, und ein früher Klick öffnete den Termin ohne
// `authuser` im Standardkonto des Browsers, womöglich dem privaten.

import { useEffect, useMemo, useState } from "react";
import { CalendarPlus } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { baueKalenderEintrag, istAnstehend, type KalenderEingabe } from "@/lib/kalender-eintrag";
import { isoDatumInBerlin, formatDatum } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeKalenderEintrag, type KalenderQuelle } from "@/lib/analytics/call-sites";
import { PRIVAT } from "@/lib/analytics/posthog-config";

export default function KalenderEintragLink({
  eingabe,
  variant = "text",
  quelle,
  platzhalter = false,
}: {
  eingabe: KalenderEingabe;
  /** "text" = Symbol und Beschriftung (Sitzungskopf), "icon" = nur Symbol (Listen). */
  variant?: "text" | "icon";
  quelle: KalenderQuelle;
  /**
   * Bis zum Mount einen unsichtbaren Zwilling gleicher Größe zeigen, wo das
   * Symbol mitten in einer Zeile steht (Beratungsfolge der Karte): sonst
   * rückt der Rest der Zeile beim Erscheinen nach rechts.
   */
  platzhalter?: boolean;
}) {
  const { session, profilGeladen } = useAppChrome();
  const [browser, setBrowser] = useState<{ origin: string; heute: string } | null>(null);
  useEffect(() => {
    setBrowser({ origin: window.location.origin, heute: isoDatumInBerlin(new Date()) });
  }, []);

  const eintrag = useMemo(
    () =>
      browser
        ? baueKalenderEintrag(eingabe, { basisUrl: browser.origin, authuser: session?.email })
        : null,
    [browser, eingabe, session?.email]
  );
  if (platzhalter && (!profilGeladen || !browser)) {
    return (
      <span className={`kal-link kal-link-${variant} btn btn-sm btn-ghost platz-halter`} aria-hidden="true">
        <CalendarPlus className="ic" aria-hidden="true" />
      </span>
    );
  }
  if (!profilGeladen || !browser || !eintrag || !istAnstehend(eingabe.datum, browser.heute)) {
    return null;
  }

  // In Listen steht das Symbol mehrmals untereinander; der Screenreader-Name
  // sagt deshalb, WELCHER Termin es ist.
  const label = `In Google Kalender eintragen: ${eintrag.titel}, ${formatDatum(eingabe.datum)}`;
  return (
    <a
      // PRIVAT: der href trägt die Mailadresse (`authuser`), und Autocapture
      // nimmt href-Attribute mit.
      className={`kal-link kal-link-${variant} btn btn-sm${variant === "icon" ? " btn-ghost" : ""} ${PRIVAT}`}
      href={eintrag.url}
      target="_blank"
      rel="noopener noreferrer"
      title={label}
      aria-label={variant === "icon" ? label : undefined}
      onClick={() => {
        addBreadcrumb("action", "kalender-eintrag", { sitzung: eingabe.sitzungId, quelle });
        meldeKalenderEintrag(quelle, eingabe.sitzungId);
      }}
    >
      <CalendarPlus className="ic" aria-hidden="true" />
      {variant === "text" && <span>In Google Kalender eintragen</span>}
    </a>
  );
}
