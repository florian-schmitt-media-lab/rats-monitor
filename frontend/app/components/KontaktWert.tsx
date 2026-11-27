"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Clipboard, ZoomIn } from "lucide-react";
import Popover from "./Popover";
import { formatTelBlocks, telHref } from "@/lib/format-tel";
import { reportError } from "@/lib/error-reporting/reporter";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeKontakt } from "@/lib/analytics/oberflaeche-meldung";

// Kontaktzeile im Personenprofil mit Aktions-Icon:
// - tel:   Nummer als tel:-Link (waehlt in der Telefon-App der Redaktion, z.B.
//          Softphone; nur Text, wenn die Vorwahl nicht rekonstruierbar ist),
//          daneben Lupe -> Nummer gross und in Bloecken im Popover (leicht abtippbar)
// - email: Adresse als mailto:-Link (oeffnet das Standard-Mailprogramm),
//          daneben Clipboard-Icon -> in die Zwischenablage kopieren (kurzes ✓-Feedback)
// Beide Aktionen laufen ueber das geteilte Popover bzw. die Clipboard-API;
// ein Kopier-Fehler wird still reported (kein UI-Bruch, s. frontend/CLAUDE.md).

export function KontaktWert({ art, wert }: { art: "tel" | "email" | "text"; wert: string }) {
  const [zoom, setZoom] = useState(false);
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  if (art === "tel") {
    const href = telHref(wert);
    return (
      <span className="kontakt-wert">
        {href ? (
          <a
            className="person-link"
            href={href}
            title="Anrufen (öffnet die Telefon-App)"
            onClick={() => {
              addBreadcrumb("action", "tel-Link geklickt", { href });
              meldeKontakt("anruf");
            }}
          >
            {wert}
          </a>
        ) : (
          wert
        )}
        <button
          type="button"
          className="kontakt-action"
          aria-label={`Nummer ${wert} groß anzeigen`}
          title="Nummer groß anzeigen"
          onClick={() => {
            setZoom(true);
            meldeKontakt("nummer_gross");
          }}
        >
          <ZoomIn className="ic" aria-hidden="true" />
        </button>
        {zoom && (
          <Popover className="tel-popover" ariaLabel={`Nummer ${wert}`} onClose={() => setZoom(false)}>
            <p className="tel-gross">{formatTelBlocks(wert)}</p>
            <p className="tel-original">{wert}</p>
          </Popover>
        )}
      </span>
    );
  }

  if (art === "email") {
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(wert);
        meldeKontakt("email_kopiert");
        setCopied(true);
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(() => setCopied(false), 1600);
      } catch (err) {
        reportError(err, { context: "KontaktWert:clipboard" });
      }
    };
    return (
      <span className="kontakt-wert">
        <a className="person-link" href={`mailto:${wert}`} onClick={() => meldeKontakt("email_geoeffnet")}>
          {wert}
        </a>
        <button
          type="button"
          className={`kontakt-action${copied ? " kontakt-action--ok" : ""}`}
          aria-label={copied ? "Kopiert" : `${wert} in die Zwischenablage kopieren`}
          title={copied ? "Kopiert" : "In die Zwischenablage kopieren"}
          onClick={copy}
        >
          {copied ? (
            <Check className="ic" aria-hidden="true" />
          ) : (
            <Clipboard className="ic" aria-hidden="true" />
          )}
        </button>
      </span>
    );
  }

  return <>{wert}</>;
}
