"use client";

import { useEffect, useRef, useState } from "react";
import { Download, Highlighter } from "lucide-react";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { annotierePdf, type SeitenMarkierung } from "@/lib/pdf-annotate";
import { markiertFilename } from "@/lib/pdf-filename";
import { trackFeature } from "@/lib/analytics/tracker";
import {
  downloadLabel,
  downloadStatus,
  type DownloadVariante,
  type DownloadZustand,
} from "@/lib/pdf-download-texte";

/**
 * Button, der ein PDF mit sprechendem Dateinamen herunterlaedt.
 *
 * Warum ueberhaupt JavaScript statt `<a href download>`: das `download`-Attribut
 * wird bei **cross-origin** URLs ignoriert (die PDFs liegen im GCS-Bucket, nicht
 * auf unserer Domain) — der Browser wuerde die Datei stattdessen anzeigen bzw.
 * unter ihrem Objekt-Namen ("00_vorlage.pdf") ablegen. Ueber fetch → Blob →
 * Object-URL ist die Quelle same-origin (`blob:`) und der Wunschname greift.
 * Der Bucket erlaubt genau dafuer GET/HEAD per CORS (`cors.json` im Repo-Root).
 *
 * Mit `markierungen` wird derselbe Knopf zur zweiten Ausfuehrung: er zeichnet
 * die aktuellen Suchtreffer in die Bytes, bevor er speichert, und haengt dem
 * Dateinamen "_markiert" an.
 */
export type PdfDownloadButtonProps = {
  /** Volle URL des PDFs (oeffentliche GCS-URL). */
  src: string;
  /** Gewuenschter Dateiname inkl. ".pdf" (s. `lib/pdf-filename.ts`). */
  filename: string;
  /** "text" = Icon + Beschriftung (Default), "icon" = nur Icon (Toolbar). */
  variant?: DownloadVariante;
  /**
   * Gesetzt => markierte Fassung. Die Rechtecke werden ERST BEIM KLICK geholt,
   * damit das Gespeicherte dem entspricht, was gerade auf dem Schirm steht
   * (die Findbar aendert die Treffer laufend).
   */
  markierungen?: () => SeitenMarkierung[];
};

// Ab wann der Ladehinweis erscheint. Bewusst **zeitbasiert** und nicht ueber
// ein vorgeschaltetes HEAD auf `Content-Length`:
//  - ein HEAD kostet bei JEDEM Download eine zusaetzliche Runde (inkl.
//    CORS-Preflight), also auch bei den 99 % kleinen PDFs, die sofort da sind;
//  - die Dateigroesse sagt nicht, ob der Nutzer wartet — 5 MB im schlechten
//    Mobilnetz dauern laenger als 50 MB im Buero-WLAN.
// Die Wartezeit selbst ist das, was wir eigentlich messen wollen.
const SLOW_MS = 1500;

// Blob-URL erst verzoegert freigeben. Ein `revokeObjectURL` unmittelbar nach
// `a.click()` kann den gerade angestossenen Download abbrechen (Firefox/Safari);
// die Verzoegerung gibt dem Browser Zeit, die Bytes zu uebernehmen. Danach ist
// der Speicher wieder frei (ohne Revoke haelt der Tab das komplette PDF).
const REVOKE_DELAY_MS = 10_000;

export default function PdfDownloadButton({
  src,
  filename,
  variant = "text",
  markierungen,
}: PdfDownloadButtonProps) {
  const [state, setState] = useState<DownloadZustand>("idle");
  const [slow, setSlow] = useState(false);
  const alive = useRef(true);
  const slowTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const modus = markierungen ? "markiert" : "original";

  useEffect(() => {
    alive.current = true;
    return () => {
      // Unmount mitten im Download: laufenden fetch abbrechen und den
      // Ladehinweis-Timer abraeumen, sonst setzt er State auf einer nicht mehr
      // gemounteten Komponente.
      alive.current = false;
      if (slowTimer.current) clearTimeout(slowTimer.current);
      abortRef.current?.abort();
    };
  }, []);

  // Die Bytes ausliefern: Blob -> Object-URL -> synthetischer Klick. Gibt die
  // Object-URL zurueck, damit der Aufrufer sie spaeter freigeben kann.
  function speichere(blob: Blob, name: string): string {
    const objectUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objectUrl;
    a.download = name;
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
    return objectUrl;
  }

  async function handleClick() {
    if (state === "loading") return;
    addBreadcrumb("action", markierungen ? "pdf-download-markiert" : "pdf-download", {
      src,
    });
    setState("loading");
    setSlow(false);
    slowTimer.current = setTimeout(() => {
      if (alive.current) setSlow(true);
    }, SLOW_MS);

    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let objectUrl: string | null = null;
    try {
      const res = await fetch(src, { signal: ctrl.signal });
      if (!res.ok) throw new Error(`PDF-Download HTTP ${res.status}`);
      if (!markierungen) {
        objectUrl = speichere(await res.blob(), filename);
        if (alive.current) setState("idle");
        return;
      }

      const roh = await res.arrayBuffer();
      let ergebnis: { blob: Blob; name: string; zustand: DownloadZustand };
      try {
        const bytes = await annotierePdf(roh, markierungen());
        ergebnis = {
          blob: new Blob([bytes as BlobPart], { type: "application/pdf" }),
          name: markiertFilename(filename),
          zustand: "idle",
        };
        trackFeature("pdf_markiert_gespeichert");
      } catch (err) {
        // Verschluesselte oder anderweitig nicht schreibbare PDFs: lieber das
        // Original ausliefern und das ehrlich sagen, als mit leeren Haenden
        // dastehen. Gemeldet wird es trotzdem — wir wollen wissen, wie oft das
        // im Bestand vorkommt. Nur ein abgerissener Nachschlag des pdf-lib-Chunks
        // ist Umgebung und keine Meldung wert.
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "pdf-download-markiert", src });
        }
        ergebnis = {
          blob: new Blob([roh], { type: "application/pdf" }),
          name: filename,
          zustand: "ersatz",
        };
      }
      objectUrl = speichere(ergebnis.blob, ergebnis.name);
      if (alive.current) setState(ergebnis.zustand);
    } catch (err) {
      // Abbruch beim Unmount und echte Netzabbrueche sind Umgebung, kein Bug —
      // ein HTTP-Status des Buckets (403/404/5xx) dagegen schon: dann stimmt
      // etwas mit der URL oder den Objekt-Rechten nicht und der Betreiber soll es
      // erfahren.
      if (!isTransientNetworkError(err)) {
        reportError(err, { action: "pdf-download", src });
      }
      if (alive.current) setState("error");
    } finally {
      if (slowTimer.current) {
        clearTimeout(slowTimer.current);
        slowTimer.current = null;
      }
      if (alive.current) setSlow(false);
      abortRef.current = null;
      if (objectUrl) {
        const url = objectUrl;
        setTimeout(() => URL.revokeObjectURL(url), REVOKE_DELAY_MS);
      }
    }
  }

  const isIcon = variant === "icon";
  const label = downloadLabel(modus, state, slow);
  const grundLabel = downloadLabel(modus, "idle", false);
  const status = downloadStatus(state, slow, variant, modus);
  const Icon = markierungen ? Highlighter : Download;

  return (
    <>
      <button
        type="button"
        className={isIcon ? "pdf-dl pdf-dl-icon" : "pdf-dl"}
        onClick={handleClick}
        disabled={state === "loading"}
        data-state={state}
        // Icon-only nie ohne Tooltip UND ohne zugaengliche Beschriftung.
        aria-label={isIcon ? grundLabel : undefined}
        title={grundLabel}
      >
        <Icon className="ic" aria-hidden="true" />
        {!isIcon && <span>{label}</span>}
      </button>
      {/* Die Live-Region muss schon vor dem Fehler im DOM stehen, sonst
          kuendigen Screenreader den spaeteren Text nicht an -> bewusst immer
          gerendert (leer = unsichtbar, s. `.pdf-dl-err:empty`). */}
      <span
        className={state === "ersatz" ? "pdf-dl-err pdf-dl-hinweis" : "pdf-dl-err"}
        role="status"
        aria-live="polite"
      >
        {status}
      </span>
    </>
  );
}
