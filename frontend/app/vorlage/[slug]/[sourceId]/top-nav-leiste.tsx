"use client";
// analytics: reine Navigation zwischen Vorlagen, der Seitenaufruf zählt

// „TOP x · Vorlage n von m · Sitzung …" mit voriger/nächster Vorlage.
//
// Die Seite ist ISR-gecacht und kennt ihre Herkunft nicht; der Kontext kommt
// aus der URL (`?aus=<sitzung-id>`) und dem Tab-Speicher, den die
// Sitzungsseite füllt (lib/top-navigation). Gelesen wird deshalb erst nach dem
// Mount, über `window.location.search` statt `useSearchParams`: Letzteres
// schickte die Seite bis zur nächsten Suspense-Grenze in den Client-Render
// (Next-Doku use-search-params, „Prerendering"). Ohne Kontext rendert die
// Leiste nichts.

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ChevronLeft, ChevronRight, ListOrdered } from "lucide-react";
import {
  pfeilRichtung,
  topNavFuerVorlage,
  topNavTexte,
  type TopNavPosition,
} from "@/lib/top-navigation";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";

// Wo die Pfeiltasten schon eine Bedeutung haben: Eingabefelder (Cursor),
// Radios im Menü „Ansicht", Reiter- und Auswahllisten. Dort bleibt die Taste,
// wem sie gehört.
const EIGENE_PFEILE =
  'input, textarea, select, [role="tablist"], [role="menu"], [role="radiogroup"], [role="listbox"], [role="slider"]';

function tipptGerade(ziel: EventTarget | null): boolean {
  if (!(ziel instanceof HTMLElement)) return false;
  if (ziel.isContentEditable) return true;
  return Boolean(ziel.closest(EIGENE_PFEILE));
}

export default function TopNavLeiste({ vorlageId }: { vorlageId: string }) {
  const [pos, setPos] = useState<TopNavPosition | null>(null);
  const router = useRouter();
  // Hängt am Pfad, nicht nur am Mount: beim Blättern zur nächsten Vorlage
  // kann die Komponente stehen bleiben.
  const pfad = usePathname();

  useEffect(() => {
    let naechste: TopNavPosition | null = null;
    try {
      naechste = topNavFuerVorlage(window.sessionStorage, window.location.search, vorlageId);
    } catch (err) {
      // Gesperrter Speicher oder kaputter Eintrag: die Leiste fehlt dann
      // einfach, die Seite funktioniert weiter. Gemeldet wird trotzdem.
      void reportError(err, { action: "top-nav-lesen", vorlage: vorlageId });
    }
    setPos(naechste);
  }, [vorlageId, pfad]);

  useEffect(() => {
    if (!pos) return;
    const onKey = (e: KeyboardEvent) => {
      const richtung = pfeilRichtung({
        key: e.key,
        altKey: e.altKey,
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        shiftKey: e.shiftKey,
        defaultPrevented: e.defaultPrevented,
        zielTippt: tipptGerade(e.target),
        dialogOffen: Boolean(document.querySelector('[role="dialog"], dialog[open]')),
      });
      const ziel = richtung === "voriger" ? pos.voriger : richtung ? pos.naechster : null;
      if (!ziel) return;
      e.preventDefault();
      addBreadcrumb("action", "top-nav", { richtung, weg: "taste", von: vorlageId });
      router.push(ziel.href);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [pos, router, vorlageId]);

  if (!pos) return null;
  const t = topNavTexte(pos);

  return (
    <nav className="top-nav" aria-label="Vorlagen dieser Sitzung">
      <div className="top-nav-kopf">
        <span className="top-nav-stelle">{t.position}</span>
        <Link
          className="top-nav-sitzung"
          href={pos.sitzungHref}
          onClick={() => addBreadcrumb("action", "top-nav-sitzung", { von: vorlageId })}
        >
          <ListOrdered className="ic" aria-hidden="true" />
          <span>Sitzung {t.sitzung}</span>
        </Link>
      </div>
      <div className="top-nav-wege">
        {pos.voriger ? (
          <Link
            className="top-nav-weg"
            href={pos.voriger.href}
            title={t.voriger ?? undefined}
            onClick={() =>
              addBreadcrumb("action", "top-nav", { richtung: "voriger", weg: "klick", von: vorlageId })
            }
          >
            <ChevronLeft className="ic" aria-hidden="true" />
            <span className="top-nav-weg-text">
              <span className="top-nav-weg-was">voriger TOP</span>
              <span className="top-nav-weg-titel">{t.voriger}</span>
            </span>
          </Link>
        ) : (
          <span className="top-nav-weg top-nav-weg-leer">erste Vorlage der Sitzung</span>
        )}
        {pos.naechster ? (
          <Link
            className="top-nav-weg top-nav-weg-vor"
            href={pos.naechster.href}
            title={t.naechster ?? undefined}
            onClick={() =>
              addBreadcrumb("action", "top-nav", { richtung: "naechster", weg: "klick", von: vorlageId })
            }
          >
            <span className="top-nav-weg-text">
              <span className="top-nav-weg-was">nächster TOP</span>
              <span className="top-nav-weg-titel">{t.naechster}</span>
            </span>
            <ChevronRight className="ic" aria-hidden="true" />
          </Link>
        ) : (
          <span className="top-nav-weg top-nav-weg-vor top-nav-weg-leer">letzte Vorlage der Sitzung</span>
        )}
      </div>
    </nav>
  );
}
