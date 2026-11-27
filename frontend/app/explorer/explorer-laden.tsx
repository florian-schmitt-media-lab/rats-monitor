"use client";

import { useEffect, useRef, useState } from "react";
import Explorer from "./explorer-client";
import Loading from "./loading";
import { aktuellLader } from "@/lib/explorer-aktuell-laden";
import { useAppChrome } from "@/app/components/AppChrome";
import GastGebietHinweis from "@/app/components/GastGebietHinweis";
import { useLinkGebiet } from "@/app/components/useLinkGebiet";
import { zuEigenemGebiet } from "@/lib/link-gebiet";
import { ladeGebiet, leseGespiegelteRegion } from "@/lib/region-spiegel";
import type { GebietKey } from "@/lib/regionen";
import type { AktuellDaten } from "@/lib/explorer-teile";
import { datumInBerlin, isoDatumInBerlin } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { meldeGestoppt, seitDokumentStart, stoppuhr } from "@/lib/analytics/ladezeit";
import { hatVorgeladen } from "@/lib/vorladen";

// Holt den Explorer-Bestand des eigenen Gebiets aus
// `/api/explorer-aktuell/[gebiet]/[teil]` und rendert dann den <Explorer> mit
// genau den Props, die frueher die Seite geliefert hat (Warum:
// lib/explorer-teile.ts).
//
// Welches Gebiet: vor dem Profil das gespiegelte dieses Geraets, danach das
// des Profils (lib/region-spiegel.ladeGebiet). Der Spiegel steuert nur den
// DOWNLOAD: angezeigt wird erst, wenn das Profil feststeht. Weicht es vom
// Spiegel ab, laedt der Explorer das richtige Gebiet nach — ein fremdes
// Gebiet ist nie zu sehen, auch nicht fuer einen Augenblick.
//
// Ein geteilter Link kann ein anderes Gebiet meinen (lib/link-gebiet): dann
// laedt der Explorer DAS und zeigt es als Gastansicht mit Band, das Profil
// bleibt unberuehrt. Gelesen wird die URL einmal je Mount; „Zu meinem Gebiet"
// setzt sie neu, und der Gebietswechsel montiert den Explorer neu (key).
//
// `stand`/`heuteISO` rechnet jetzt der Browser: die Seite rendert den Explorer
// nicht mehr vor, es gibt also keinen eingefrorenen Server-Stand mehr, den
// der Client nachziehen muesste.
export default function ExplorerLaden({ revalidateSeconds }: { revalidateSeconds: number }) {
  const { region, profilGeladen } = useAppChrome();
  // Einmal je Mount gelesen: der Spiegel ist nur die Vorwegnahme bis zum Profil.
  const [gespiegelt] = useState(() => leseGespiegelteRegion());
  // Die URL steht auf dem Server nicht fest; angezeigt wird ohnehin erst mit
  // Profil, der erste Render bleibt also der Platzhalter.
  const [suche, setSuche] = useState(() => (typeof window === "undefined" ? null : window.location.search));
  useEffect(() => {
    setSuche((s) => s ?? window.location.search);
    // Zurück hinter „Zu meinem Gebiet" führt wieder in die Gastansicht.
    const zurueck = () => setSuche(window.location.search);
    window.addEventListener("popstate", zurueck);
    return () => window.removeEventListener("popstate", zurueck);
  }, []);
  const { link, bereit: linkBereit, gast, eigenes } = useLinkGebiet("explorer", suche, { region, profilGeladen, gespiegelt });
  const gebiet: GebietKey | null = linkBereit
    ? (link?.gebiet ?? ladeGebiet({ profilGeladen, region, gespiegelt }))
    : null;
  // Synchroner Blick in den Modul-Cache: ein Zurueck zum Explorer steht sofort
  // da, und die Scroll-Wiederherstellung landet nicht auf dem Platzhalter.
  const [geladen, setGeladen] = useState<{ gebiet: GebietKey; daten: AktuellDaten } | null>(
    () => {
      const d = gebiet ? aktuellLader.sofort(gebiet) : null;
      return gebiet && d ? { gebiet, daten: d } : null;
    },
  );
  // Ladezeit bis zur ersten Trefferliste (lib/analytics/ladezeit.ts). `cache`
  // trennt den Sofort-Fall aus dem Modul-Cache (~0 ms) vom echten Laden, sonst
  // drückte er jedes p75.
  const [messung] = useState(() => ({
    uhr: stoppuhr(),
    cache: geladen ? "sofort" : gebiet && hatVorgeladen(gebiet) ? "vorgeladen" : "netz",
  }));
  const gemessen = useRef(false);
  const [fehler, setFehler] = useState(false);
  const [versuch, setVersuch] = useState(0);

  useEffect(() => {
    if (!gebiet) return;
    let aktiv = true;
    addBreadcrumb("action", "explorer-aktuell-laden", { versuch, gebiet });
    aktuellLader
      .hole(gebiet, revalidateSeconds * 1000)
      .then((d) => {
        if (aktiv) setGeladen({ gebiet, daten: d });
      })
      .catch((err) => {
        if (!aktiv) return;
        setFehler(true);
        reportError(err, { bereich: "explorer-aktuell", versuch, gebiet });
      });
    return () => {
      aktiv = false;
    };
  }, [gebiet, versuch, revalidateSeconds]);

  // Nur der Bestand DIESES Gebiets, und erst mit feststehendem Profil (vorher
  // ist `gebiet` nur der Spiegel). Ein Wechsel zeigt bis zum neuen Stand den
  // Platzhalter. Der Download laeuft dabei schon; warten muss nur die Anzeige.
  const daten = profilGeladen && geladen?.gebiet === gebiet ? geladen.daten : null;
  useEffect(() => {
    if (!daten || gemessen.current) return;
    gemessen.current = true;
    const props: Record<string, string | number> = { cache: messung.cache };
    // Direkt aufgerufen: die echte Wartezeit zählt ab dem Seitenaufruf.
    const abStart = seitDokumentStart();
    if (abStart != null) props.ab_start_ms = Math.round(abStart);
    meldeGestoppt("explorer_liste", messung.uhr, props);
  }, [daten, messung]);
  if (daten && gebiet) {
    return (
      <>
      {gast && link && eigenes && (
        <div className="gast-gebiet-rahmen">
        <GastGebietHinweis
          seite="explorer"
          link={link}
          eigenes={eigenes}
          zuMeinemGebiet={() => {
            const qs = zuEigenemGebiet(new URLSearchParams(window.location.search), "explorer").toString();
            window.history.pushState(null, "", qs ? `?${qs}` : window.location.pathname);
            setSuche(qs ? `?${qs}` : "");
          }}
        />
        </div>
      )}
      <Explorer
        // Neu mounten beim Gebietswechsel: Archiv-Stand, Facetten und
        // Filter-Aufraeumen gehoeren zum alten Gebiet. Die Filter selbst
        // ueberleben ueber die URL.
        key={gebiet}
        datenGebiet={gebiet}
        gast={gast}
        {...daten}
        stand={datumInBerlin(new Date())}
        heuteISO={isoDatumInBerlin(new Date())}
        revalidateSeconds={revalidateSeconds}
      />
      </>
    );
  }
  if (fehler) {
    return (
      <div className="exp-kopf">
        <div className="exp-kopf-titel">
          <h1>Explorer</h1>
        </div>
        <p className="vt-note vt-hint-err" role="alert">
          Die Vorlagen konnten nicht geladen werden.{" "}
          <button
            type="button"
            className="vt-more-btn"
            onClick={() => {
              aktuellLader.verwerfen();
              setFehler(false);
              setVersuch((n) => n + 1);
            }}
          >
            Erneut versuchen
          </button>
        </p>
      </div>
    );
  }
  return <Loading />;
}
